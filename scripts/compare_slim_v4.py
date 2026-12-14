"""大规模对比：用 review 的日期信息，实时抓 HKJC 排位表来重评分。"""
from __future__ import annotations
import json, sys, io, time
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.scrapers.racecard import fetch_racecard
from src.hkjc_agent.scoring import analyze_horse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

REVIEWS_DIR = Path("data/reviews")

def load_unique_reviews() -> list[dict]:
    seen = set()
    unique = []
    for fp in sorted(REVIEWS_DIR.glob("*.json"), reverse=True):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not data.get("results"):
            continue
        race = data.get("race", {})
        vmap = {"沙田": "ST", "跑马地": "HV"}
        key = (race.get("race_date", ""), vmap.get(race.get("venue", "")), race.get("race_no", 0))
        if key in seen:
            continue
        seen.add(key)
        data["_key"] = key
        data["_course_code"] = vmap.get(race.get("venue", ""))
        unique.append(data)
    return unique


def main():
    reviews = load_unique_reviews()
    print(f"去重后 {len(reviews)} 场 review", file=sys.stderr)

    full_stats = defaultdict(int)
    slim_stats = defaultdict(int)
    total = 0
    skipped_old = 0
    failed = 0

    for i, rev in enumerate(reviews):
        key = rev["_key"]
        date, course, race_no = key
        results_map = {r["horse_no"]: r["placing"] for r in rev["results"]}

        # Try cache first, then live
        race = None
        try:
            race = fetch_racecard(date, course, race_no, refresh=False)
        except Exception:
            try:
                time.sleep(1)
                race = fetch_racecard(date, course, race_no, refresh=True)
            except Exception:
                skipped_old += 1
                if skipped_old <= 3:
                    print(f"  [{i+1}/{len(reviews)}] {date} {course}R{race_no} 排位表失败", file=sys.stderr)
                continue

        if not race or not race.entries:
            failed += 1
            continue

        total += 1

        for slim, stats in [(False, full_stats), (True, slim_stats)]:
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

            stats["races"] += 1
            if first_actual == 1:
                stats["first_won"] += 1
            if first_no in actual_top3:
                stats["first_top3"] += 1
            if first_no in actual_top4:
                stats["first_top4"] += 1
            stats["top3_hits"] += len(top3_nos & actual_top3)
            stats["top4_hits"] += len(top4_nos & actual_top4)
            if len(top3_nos & actual_top3) > 0:
                stats["any_top3"] += 1
            if course == "ST":
                stats["st_races"] += 1
                if first_actual == 1:
                    stats["st_won"] += 1
            elif course == "HV":
                stats["hv_races"] += 1
                if first_actual == 1:
                    stats["hv_won"] += 1

        if total % 20 == 0:
            print(f"  已跑 {total} 场...", file=sys.stderr)

    # Report
    print()
    print(f"={'>'*20}  Slim vs Full  对比结果  {'<'*20}=")
    print(f"有效: {total} 场 | 排位表失败: {skipped_old} | 解析失败: {failed}")
    print()
    print("| 指标 | Full | Slim | 差距 |")
    print("|------|------|------|------|")

    def pct(s, k, base="races"):
        return round(s[k] / s[base] * 100, 1) if s[base] > 0 else 0.0

    for label, key in [
        ("首选夺冠%", "first_won"),
        ("首选入三甲%", "first_top3"),
        ("首选入前四%", "first_top4"),
        ("前三至少中1匹%", "any_top3"),
    ]:
        fv = pct(full_stats, key)
        sv = pct(slim_stats, key)
        diff = round(sv - fv, 1)
        sign = "+" if diff > 0 else ""
        print(f"| {label} | {fv}% | {sv}% | {sign}{diff}% |")

    f3 = round(full_stats["top3_hits"] / total, 2)
    s3 = round(slim_stats["top3_hits"] / total, 2)
    print(f"| 场均前三命中 | {f3} | {s3} | {'+' if s3>f3 else ''}{round(s3-f3,2)} |")

    f4 = round(full_stats["top4_hits"] / total, 2)
    s4 = round(slim_stats["top4_hits"] / total, 2)
    print(f"| 场均前四命中 | {f4} | {s4} | {'+' if s4>f4 else ''}{round(s4-f4,2)} |")

    fst = pct(full_stats, "st_won", "st_races")
    sst = pct(slim_stats, "st_won", "st_races")
    print(f"| 沙田首选夺冠% | {fst}% | {sst}% | {'+' if sst>fst else ''}{round(sst-fst,1)}% |")

    fhv = pct(full_stats, "hv_won", "hv_races")
    shv = pct(slim_stats, "hv_won", "hv_races")
    print(f"| 跑马地首选夺冠% | {fhv}% | {shv}% | {'+' if shv>fhv else ''}{round(shv-fhv,1)}% |")


if __name__ == "__main__":
    main()