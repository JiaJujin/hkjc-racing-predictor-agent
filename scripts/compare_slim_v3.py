"""大规模 slim vs full 对比：遍历所有有效缓存 + 实时抓赛果。"""
from __future__ import annotations
import json, sys, io, time
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.scrapers.racecard import parse_racecard_html
from src.hkjc_agent.scrapers.results import fetch_results
from src.hkjc_agent.scoring import analyze_horse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

CACHE_DIR = Path("data/cache/racecards")
REVIEWS_DIR = Path("data/reviews")


def load_reviews_map() -> dict[tuple, dict]:
    rmap = {}
    seen = set()
    for fp in sorted(REVIEWS_DIR.glob("*.json")):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        results = data.get("results", [])
        if not results:
            continue
        race = data.get("race", {})
        vmap = {"沙田": "ST", "跑马地": "HV"}
        key = (race.get("race_date", ""), vmap.get(race.get("venue", ""), ""), race.get("race_no", 0))
        if key in seen:
            continue
        seen.add(key)
        rmap[key] = {r["horse_no"]: r["placing"] for r in results}
    return rmap


def wait_for_rate_limit():
    time.sleep(1.5)


def main():
    reviews_map = load_reviews_map()
    print(f"已加载 {len(reviews_map)} 场 review 赛果", file=sys.stderr)

    # Collect all valid cache files
    cache_files = []
    for fp in sorted(CACHE_DIR.glob("*.html")):
        stem = fp.stem
        parts = stem.split("_")
        if len(parts) < 3:
            continue
        # Skip simulcast (S2, S3, S4)
        if parts[1].startswith("S"):
            continue

        html = fp.read_text(encoding="utf-8")
        if "f_tac f_fs13" not in html:
            continue  # bad cache

        cache_files.append((fp, parts[0], parts[1], parts[2]))

    print(f"有效缓存: {len(cache_files)} 场", file=sys.stderr)

    full_stats = defaultdict(int)
    slim_stats = defaultdict(int)
    total = 0
    cached_results = 0
    live_results = 0
    failed_results = 0
    parse_failed = 0

    for i, (fp, date, course, race_no_str) in enumerate(cache_files):
        try:
            race_no = int(race_no_str.lstrip("R"))
        except ValueError:
            continue

        key = (date, course, race_no)

        # Get results: cached review first, then live
        if key in reviews_map:
            results_map = reviews_map[key]
            cached_results += 1
        else:
            try:
                wait_for_rate_limit()
                results_list, _ = fetch_results(date, course, race_no, refresh=False)
            except Exception as e:
                print(f"  [{i+1}/{len(cache_files)}] {date} {course}R{race_no} 赛果失败: {e}", file=sys.stderr)
                failed_results += 1
                continue

            if not results_list:
                print(f"  [{i+1}/{len(cache_files)}] {date} {course}R{race_no} 无赛果数据", file=sys.stderr)
                failed_results += 1
                continue

            results_map = {r["horse_no"]: r["placing"] for r in results_list}
            live_results += 1

        # Parse racecard
        html = fp.read_text(encoding="utf-8")
        try:
            race = parse_racecard_html(html)
        except Exception:
            parse_failed += 1
            continue

        if not race.entries:
            parse_failed += 1
            continue

        total += 1

        # Score with both models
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
            hit3 = len(top3_nos & actual_top3)
            hit4 = len(top4_nos & actual_top4)
            stats["top3_hits"] += hit3
            stats["top4_hits"] += hit4
            if hit3 > 0:
                stats["any_top3"] += 1
            # Venue breakdown
            if course == "ST":
                stats["st_races"] += 1
                if first_actual == 1:
                    stats["st_won"] += 1
            elif course == "HV":
                stats["hv_races"] += 1
                if first_actual == 1:
                    stats["hv_won"] += 1

        if total % 10 == 0:
            print(f"  已跑 {total} 场...", file=sys.stderr)

    # ── Report ──
    print()
    print(f"总有效赛事: {total} 场 (缓存赛果 {cached_results} + 实时抓取 {live_results}, 失败 {failed_results}, 解析失败 {parse_failed})")
    print()
    print("=" * 60)
    print(f" Slim vs Full 模型对比")
    print("=" * 60)
    print()
    print("| 指标 | Full | Slim | 差距 | 结论 |")
    print("|------|------|------|------|------|")

    def pct(s, k, base="races"):
        return round(s[k] / s[base] * 100, 1) if s[base] > 0 else 0.0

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
        if diff > 2:
            verdict = "Slim 胜" if diff > 0 else "Full 胜"
        elif diff < -2:
            verdict = "Full 胜"
        else:
            verdict = "持平"
        print(f"| {label} | {fv}% | {sv}% | {sign}{diff}% | {verdict} |")

    f3 = round(full_stats["top3_hits"] / total, 2)
    s3 = round(slim_stats["top3_hits"] / total, 2)
    d3 = round(s3 - f3, 2)
    print(f"| 场均前三命中 | {f3} | {s3} | {'+' if d3>0 else ''}{d3} | {'Slim 胜' if d3>0 else 'Full 胜'} |")

    f4 = round(full_stats["top4_hits"] / total, 2)
    s4 = round(slim_stats["top4_hits"] / total, 2)
    d4 = round(s4 - f4, 2)
    print(f"| 场均前四命中 | {f4} | {s4} | {'+' if d4>0 else ''}{d4} | {'Slim 胜' if d4>0 else 'Full 胜'} |")

    fst = pct(full_stats, "st_won", "st_races")
    sst = pct(slim_stats, "st_won", "st_races")
    dst = round(sst - fst, 1)
    print(f"| 沙田首选夺冠% | {fst}% | {sst}% | {'+' if dst>0 else ''}{dst}% | |")

    fhv = pct(full_stats, "hv_won", "hv_races")
    shv = pct(slim_stats, "hv_won", "hv_races")
    dhv = round(shv - fhv, 1)
    print(f"| 跑马地首选夺冠% | {fhv}% | {shv}% | {'+' if dhv>0 else ''}{dhv}% | |")

    print()
    print(f"ST: {full_stats['st_races']} 场, HV: {full_stats['hv_races']} 场")


if __name__ == "__main__":
    main()