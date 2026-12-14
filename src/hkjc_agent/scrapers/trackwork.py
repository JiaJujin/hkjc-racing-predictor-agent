"""HKJC Trackwork parser — working version."""
import re, json
from html import unescape
from urllib.request import Request
from collections import defaultdict

from ..http_retry import http_get_text

BASE_URL = "https://racing.hkjc.com/en-us/local/information/localtrackwork"

def _parse_time(t: str) -> float:
    """Convert '1.10.40' to seconds (70.40)."""
    parts = t.split('.')
    if len(parts) == 3:
        return int(parts[0]) * 60 + int(parts[1]) + int(parts[2]) / 100.0
    return float(t)


def fetch_trackwork(race_date, course, race_no):
    url = f"{BASE_URL}?racedate={race_date.replace('-', '/')}&Racecourse={course}&RaceNo={race_no}"
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'})
    html = http_get_text(req, timeout=30, retries=2, label="HKJC Trackwork")
    return _parse(html)

def _parse(html):
    result = defaultdict(lambda: {"barrier_trials": [], "trackwork_score": 0, "has_recent_trial": False})

    # Find all btresult links
    bt_links = list(re.finditer(r'<a[^>]*btresult\?Date=[^"]*"[^>]*>(.*?)</a>', html, re.S))
    
    for m in bt_links:
        link_text = re.sub(r'<[^>]+>', ' ', m.group(1)).strip()
        link_text = unescape(re.sub(r'\s+', ' ', link_text))

        # Find horse number by looking backwards for <td>N</td> pattern
        before = html[:m.start()]
        # Find all <td>N</td> patterns, take the last one before this link
        td_nums = list(re.finditer(r'<td[^>]*>\s*(\d{1,2})\s*</td>', before, re.S))
        if not td_nums:
            continue
        horse_no = int(td_nums[-1].group(1))
        if horse_no < 1 or horse_no > 14:
            continue

        # Parse trial data
        m2 = re.match(
            r'(\d{2}/\d{2}):\s*\**(?:Group\s+\d+)?\**\s*(\d{3,4})\s+'
            r'(SHA TIN|HAPPY VALLEY|CONGHUA)\s+(AWT|TURF|AWTG)?\s*'
            r'(\d+)/(\d+)\s*\(([^)]+)\)\s*'
            r'([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\(([\d.]+)\)',
            link_text, re.I
        )
        if not m2:
            continue

        trial = {
            "date": m2.group(1),
            "distance": int(m2.group(2)),
            "venue": m2.group(3),
            "surface": m2.group(4) or "",
            "position": int(m2.group(5)),
            "field_size": int(m2.group(6)),
            "jockey": m2.group(7).strip(),
            "total_time": _parse_time(m2.group(11)),
        }
        result[horse_no]["barrier_trials"].append(trial)

    # Score
    for horse_no, info in result.items():
        trials = info["barrier_trials"]
        if trials:
            info["has_recent_trial"] = True
            positions = [t["position"] for t in trials]
            if any(p == 1 for p in positions):
                info["trackwork_score"] = 8
            elif any(p <= 3 for p in positions):
                info["trackwork_score"] = 5
            elif all(p <= 5 for p in positions):
                info["trackwork_score"] = 3

    return dict(result)


def extract_trial_summary(data, horse_no):
    info = data.get(horse_no, {})
    trials = info.get("barrier_trials", [])
    if not trials: return None
    parts = []
    for t in trials[-2:]:
        p = t['position']
        parts.append(f"{t['date']} {t['venue']}{t['distance']}m P{p}/{t['field_size']} ({t['jockey']})")
    return "; ".join(parts)


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    data = fetch_trackwork("2026-09-27", "ST", 5)
    print(f"Parsed {len(data)} horses\n")
    for no, info in sorted(data.items()):
        trials = info["barrier_trials"]
        score = info["trackwork_score"]
        tag = "TRIAL WIN" if score >= 8 else "TRIAL PLACE" if score >= 5 else "TRIAL OK" if score >= 3 else "NO TRIAL"
        print(f"  #{no:2d}: {tag} (score={score})  trials={len(trials)}")
        for t in trials[:2]:
            print(f"       {t['date']} P{t['position']}/{t['field_size']} {t['venue']}{t['distance']}m ({t['jockey']}) {t['total_time']}s")