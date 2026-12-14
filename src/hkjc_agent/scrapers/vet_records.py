from __future__ import annotations

"""HKJC Veterinary Records scraper."""

import re
from html import unescape
from urllib.request import Request

from ..http_retry import http_get_text, http_get

BASE_URL = "https://racing.hkjc.com/en-us/local/information/veterinaryrecord"

HIGH_RISK = [
    "lame", "injury", "fracture", "broken", "tendon", "ligament",
    "bleeding", "blood in trachea", "heart irregularity",
    "tieback", "hobday", "roarer", "throat surgery",
    "epiglottic", "withdrawn",
]
MEDIUM_RISK = [
    "disappointing performance", "poor performance",
    "unacceptable performance", "fever",
    "unraced for 12 months", "castration",
]


def fetch_vet_records(race_date: str, course: str, race_no: int) -> dict[int, dict]:
    url = f"{BASE_URL}?racedate={race_date.replace('-', '/')}&Racecourse={course}&RaceNo={race_no}"
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Connection": "close",
    })
    try:
        html = http_get_text(req, timeout=15, retries=2, label="HKJC Vet Records")
    except Exception:
        return {}
    return _parse(html)


def _parse(html: str) -> dict[int, dict]:
    result: dict[int, dict] = {}
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.S | re.I)
    current_horse = None

    for row in rows:
        cells_raw = re.findall(r'<td[^>]*>(.*?)</td>', row, re.S | re.I)
        cells = []
        for c in cells_raw:
            txt = re.sub(r'<[^>]+>', ' ', c).strip()
            txt = unescape(txt)
            txt = re.sub(r'\s+', ' ', txt)
            cells.append(txt)

        if not cells: continue

        # Find horse number: first non-empty cell that's a digit 1-14
        hn = None
        for c in cells:
            if c.isdigit() and 1 <= int(c) <= 14:
                hn = int(c)
                break

        if hn:
            current_horse = hn
            if current_horse not in result:
                result[current_horse] = {"issues": [], "risk_level": "none", "issue_count": 0}

        if not current_horse: continue

        # Find date and detail in this row
        date = None
        detail = None
        for c in cells:
            if re.match(r'\d{2}/\d{2}/\d{4}', c):
                date = c
            elif len(c) > 5 and c not in ('Horse No.', 'Horse Name', 'Date', 'Details', 'Passed On', 'Stand-by Starter'):
                # Check it's not a horse name (ALL CAPS)
                if not re.match(r'^[A-Z][A-Z ]{3,40}$', c):
                    detail = c
                if 'Stand-by' in c: return result

        if date and detail:
            dl = detail.lower()
            risk = "high" if any(kw in dl for kw in HIGH_RISK) else \
                   "medium" if any(kw in dl for kw in MEDIUM_RISK) else "none"
            result[current_horse]["issues"].append({"date": date, "detail": detail, "risk": risk})

    # Finalize
    for info in result.values():
        info["issue_count"] = len(info["issues"])
        has_high = any(i["risk"] == "high" for i in info["issues"])
        has_medium = any(i["risk"] == "medium" for i in info["issues"])
        info["risk_level"] = "high" if has_high else "medium" if has_medium else "none"

    return result


def vet_risk_score(horse_no: int, vet_data: dict[int, dict]) -> int:
    entry = vet_data.get(horse_no, {})
    if not entry: return 0
    risk = entry.get("risk_level", "none")
    count = entry.get("issue_count", 0)
    if risk == "high": return min(15, 8 + count)
    if risk == "medium": return min(8, 3 + count)
    return 0


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    data = fetch_vet_records("2026-09-27", "ST", 11)
    print(f"Found: {len(data)} horses\n")
    for no, info in sorted(data.items()):
        print(f"  #{no}: risk={info['risk_level']} issues={info['issue_count']}")
        for iss in info["issues"][:2]:
            print(f"    {iss['date']}: {iss['detail'][:80]} ({iss['risk']})")