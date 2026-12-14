"""对比 slim vs full 模型：跑最近 N 场有赛果的赛事，比较预测准确率。"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

# 项目根目录
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.scrapers.racecard import fetch_racecard
from src.hkjc_agent.scrapers.results import fetch_results
from src.hkjc_agent.scoring import analyze_horse


REVIEWS_DIR = Path("data/reviews")
N_RACES = 50


def load_recent_reviews(n: int) -> list[dict]:
    files = sorted(REVIEWS_DIR.glob("*.json"), reverse=True)
    reviews = []
    for fp in files:
        if len(reviews) >= n:
            break
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("results") and data.get("race", {}).get("entries"):
            reviews.append(data)
    return reviews


def compute_scores(race, full: bool, results_map: dict) -> list[dict]:
    """Run scoring on each horse and return sorted list."""
    entries = race.entries
    scored = []
    for horse in entries:
        analysis = analyze_horse(race, horse, all_entries=entries, slim=not full)
        actual_placing = results_map.get(horse.horse_no, 99)
        scored.append({
            "horse_no": horse.horse_no,
            "horse_name": horse.horse_name,
            "win_score": analysis.win_score,
            "actual_placing": actual_placing,
        })
    scored.sort(key=lambda s: -s["win_score"])
    return scored


def eval_top_n(scored: list[dict], n: int) -> dict:
    """Evaluate top-N prediction against actual results."""
    top_horses = scored[:n]
    first = top_horses[0]
    actual_top3 = {s["horse_no"] for s in scored if s["actual_placing"] <= 3}
    actual_top4 = {s["horse_no"] for s in scored if s["actual_placing"] <= 4}

    return {
        "first_won": first["actual_placing"] == 1,
        "first_in_top3": first["horse_no"] in actual_top3,
        "first_in_top4": first["horse_no"] in actual_top4,
        "top3_hit_count": len({h["horse_no"] for h in top_horses[:3]} & actual_top3),
        "top4_hit_count": len({h["horse_no"] for h in top_horses[:4]} & actual_top4),
    }


def main():
    print(f"加载最近 {N_RACES} 场 review...", file=sys.stderr)
    reviews = load_recent_reviews(N_RACES)
    print(f"找到 {len(reviews)} 场", file=sys.stderr)

    full_metrics: list[dict] = []
    slim_metrics: list[dict] = []
    skipped = 0

    for i, review in enumerate(reviews):
        race_info = review["race"]
        date = race_info["race_date"]
        course_raw = race_info["venue"]
        # venue from review is Chinese, need to map back
        venue_map = {"沙田": "ST", "跑马地": "HV"}
        course = venue_map.get(course_raw, course_raw)
        race_no = race_info["race_no"]

        # Build results lookup from review
        results_map = {r["horse_no"]: r.get("placing", 99) for r in review["results"]}

        print(f"  [{i+1}/{len(reviews)}] {date} {course} R{race_no} ...", file=sys.stderr)

        # Fetch racecard
        try:
            race = fetch_racecard(date, course, race_no, refresh=False)
        except Exception as e:
            print(f"    ⚠ 排位表失败: {e}, 跳过", file=sys.stderr)
            skipped += 1
            continue

        if not race.entries:
            print(f"    ⚠ 无参赛马匹, 跳过", file=sys.stderr)
            skipped += 1
            continue

        # Score with both models
        full_scored = compute_scores(race, full=True, results_map=results_map)
        slim_scored = compute_scores(race, full=False, results_map=results_map)

        full_metrics.append(eval_top_n(full_scored, 4))
        slim_metrics.append(eval_top_n(slim_scored, 4))

    total = len(full_metrics)
    if total == 0:
        print("没有有效赛事可比较。", file=sys.stderr)
        return

    # ── Summary ──
    def pct(metrics, key):
        return round(sum(1 for m in metrics if m[key]) / len(metrics) * 100, 1)

    print()
    print("=" * 60)
    print(f" Slim vs Full 模型对比 — {total} 场")
    print("=" * 60)
    print()
    print("| 指标 | Full | Slim | 差距 |")
    print("|------|------|------|------|")

    rows = [
        ("首选夺冠%", "first_won"),
        ("首选入三甲%", "first_in_top3"),
        ("首选入前四%", "first_in_top4"),
        ("前三至少中1匹%", lambda m: sum(1 for r in m if r["top3_hit_count"] > 0) / len(m) * 100),
    ]

    for label, key in rows:
        if callable(key):
            fv = round(key(full_metrics), 1)
            sv = round(key(slim_metrics), 1)
        else:
            fv = pct(full_metrics, key)
            sv = pct(slim_metrics, key)
        diff = round(sv - fv, 1)
        sign = "+" if diff > 0 else ""
        print(f"| {label} | {fv}% | {sv}% | {sign}{diff}% |")

    avg_full_top3 = round(sum(m["top3_hit_count"] for m in full_metrics) / total, 2)
    avg_slim_top3 = round(sum(m["top3_hit_count"] for m in slim_metrics) / total, 2)
    diff3 = round(avg_slim_top3 - avg_full_top3, 2)
    sign3 = "+" if diff3 > 0 else ""
    print(f"| 场均前三命中数 | {avg_full_top3} | {avg_slim_top3} | {sign3}{diff3} |")

    avg_full_top4 = round(sum(m["top4_hit_count"] for m in full_metrics) / total, 2)
    avg_slim_top4 = round(sum(m["top4_hit_count"] for m in slim_metrics) / total, 2)
    diff4 = round(avg_slim_top4 - avg_full_top4, 2)
    sign4 = "+" if diff4 > 0 else ""
    print(f"| 场均前四命中数 | {avg_full_top4} | {avg_slim_top4} | {sign4}{diff4} |")

    print()
    if skipped:
        print(f"⚠ {skipped} 场因排位表获取失败跳过。")
    print(f"Slim 模型因子数: 8 (档位+负磅+骑师强配+骑练组合+骑师擅程+骑师当旺+马房当旺)")
    print(f"Full 模型因子数: 20+ (上述因子+近绩+路程+班次+配备+试闸+兽医+评分+年龄+体重+名家+赔率)")


if __name__ == "__main__":
    main()