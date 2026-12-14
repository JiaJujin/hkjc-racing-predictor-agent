"""Compare slim vs full using ALL working cached racecards matched with reviews."""
from __future__ import annotations
import json, sys, io
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.scrapers.racecard import parse_racecard_html
from src.hkjc_agent.scoring import analyze_horse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

CACHE_DIR = Path("data/cache/racecards")
REVIEWS_DIR = Path("data/reviews")


def load_reviews_map() -> dict[tuple, dict]:
    """Build lookup: (date, course, race_no) -> review results."""
    rmap = {}
    seen = set()
    for fp in sorted(REVIEWS_DIR.glob("*.json")):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        race = data.get("race", {})
        results = data.get("results", [])
        if not results:
            continue
        date = race.get("race_date", "")
        venue = race.get("venue", "")
        venue_map = {"沙田": "ST", "跑马地": "HV"}
        course = venue_map.get(venue, venue)
        race_no = race.get("race_no", 0)
        key = (date, course, race_no)
        if key in seen:
            continue
        seen.add(key)
        rmap[key] = {r["horse_no"]: r["placing"] for r in results}
    return rmap


def main():
    reviews_map = load_reviews_map()
    print(f"Loaded {len(reviews_map)} unique reviews with results")

    full_stats = defaultdict(int)
    slim_stats = defaultdict(int)
    total = 0
    failed = 0

    for cache_path in sorted(CACHE_DIR.glob("*.html")):
        # Extract from filename: YYYY-MM-DD_COURSE_RN.html
        stem = cache_path.stem
        parts = stem.split("_")
        if len(parts) < 3:
            continue
        date = parts[0]
        course = parts[1]  # ST or HV
        try:
            race_no = int(parts[2].lstrip("R"))
        except ValueError:
            continue

        key = (date, course, race_no)
        if key not in reviews_map:
            continue  # no review for this race

        html = cache_path.read_text(encoding="utf-8")
        if 'f_tac f_fs13' not in html:
            failed += 1
            continue  # old format, skip

        try:
            race = parse_racecard_html(html)
        except Exception:
            failed += 1
            continue

        if not race.entries:
            failed += 1
            continue

        results_map = reviews_map[key]
        total += 1

        # Score with both models
        for slim, label in [(False, "full"), (True, "slim")]:
            scored = []
            for h in race.entries:
                a = analyze_horse(race, h, all_entries=race.entries, slim=slim)
                actual = results_map.get(h.horse_no, 99)
                scored.append((h.horse_no, a.win_score, actual))

            scored.sort(key=lambda s: -s[1])
            first_no, first_score, first_actual = scored[0]
            top3_nos = {s[0] for s in scored[:3]}
            top4_nos = {s[0] for s in scored[:4]}
            actual_top3 = {s[0] for s in scored if s[2] <= 3}
            actual_top4 = {s[0] for s in scored if s[2] <= 4}

            stats = slim_stats if slim else full_stats
            stats["races"] += 1
            if first_actual == 1:
                stats["first_won"] += 1
            if first_no in actual_top3:
                stats["first_top3"] += 1
            if first_no in actual_top4:
                stats["first_top4"] += 1
            hit3 = len(top3_nos & actual_top3)
            hit4 = len(top4_nos & actual_top4)
            stats["top3_total"] += hit3
            stats["top4_total"] += hit4
            if hit3 > 0:
                stats["any_top3"] += 1
            if course == "ST":
                stats["st_races"] += 1
                if first_actual == 1:
                    stats["st_first_won"] += 1
            elif course == "HV":
                stats["hv_races"] += 1
                if first_actual == 1:
                    stats["hv_first_won"] += 1

    if total == 0:
        print(f"No valid races. {failed} skipped.")
        return

    print(f"Valid races: {total}, skipped (old format/parse fail): {failed}")
    print()
    print("=" * 60)
    print(f" Slim vs Full 对比 — {total} 场")
    print("=" * 60)
    print()
    print("| 指标 | Full | Slim | 差距 |")
    print("|------|------|------|------|")

    def pct(stats, key, total_key="races"):
        if stats[total_key] == 0:
            return 0.0
        return round(stats[key] / stats[total_key] * 100, 1)

    rows = [
        ("首选夺冠%", "first_won"),
        ("首选入三甲%", "first_top3"),
        ("首选入前四%", "first_top4"),
        ("前三至少中1匹%", "any_top3"),
    ]
    for label, key in rows:
        fv = pct(full_stats, key)
        sv = pct(slim_stats, key)
        diff = round(sv - fv, 1)
        sign = "+" if diff > 0 else ""
        print(f"| {label} | {fv}% | {sv}% | {sign}{diff}% |")

    avg_f3 = round(full_stats["top3_total"] / total, 2)
    avg_s3 = round(slim_stats["top3_total"] / total, 2)
    diff3 = round(avg_s3 - avg_f3, 2)
    print(f"| 场均前三命中数 | {avg_f3} | {avg_s3} | {'+' if diff3>0 else ''}{diff3} |")

    avg_f4 = round(full_stats["top4_total"] / total, 2)
    avg_s4 = round(slim_stats["top4_total"] / total, 2)
    diff4 = round(avg_s4 - avg_f4, 2)
    print(f"| 场均前四命中数 | {avg_f4} | {avg_s4} | {'+' if diff4>0 else ''}{diff4} |")

    # Per-venue
    for vlabel, vkey in [("沙田首选夺冠%", "st_first_won"), ("跑马地首选夺冠%", "hv_first_won")]:
        fv = pct(full_stats, vkey, "st_races" if "st" in vkey else "hv_races")
        sv = pct(slim_stats, vkey, "st_races" if "st" in vkey else "hv_races")
        diff = round(sv - fv, 1)
        print(f"| {vlabel} | {fv}% | {sv}% | {'+' if diff>0 else ''}{diff}% |")


if __name__ == "__main__":
    main()