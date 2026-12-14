"""赛后复盘脚本 — 2026-11-29 沙田 11场"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# 确保项目根在 sys.path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hkjc_agent.scrapers.results import fetch_results
from hkjc_agent.review import review_prediction


def main():
    race_date = "2026-11-29"
    course = "ST"
    pred_dir = ROOT / "data" / "predictions"

    # Load predictions
    predictions = {}
    for race_no in range(1, 12):
        pattern = f"{race_date}_R{race_no}_20261129_1826*.json"
        matches = sorted(pred_dir.glob(pattern))
        if not matches:
            print(f"R{race_no}: ❌ 预测文件未找到")
            continue
        with open(matches[0], encoding="utf-8") as f:
            data = json.load(f)
        predictions[race_no] = data

    print(f"加载 {len(predictions)} 场预测\n")

    # Fetch results and review
    all_reviews = []
    for race_no in range(1, 12):
        pred = predictions.get(race_no)
        if not pred:
            all_reviews.append({"race_no": race_no, "status": "no_prediction"})
            continue

        scores = pred["analysis"]["scores"]
        race_info = pred["race"]

        # Fetch results
        try:
            results, src_status = fetch_results(race_date, course, race_no, refresh=True)
        except Exception as e:
            print(f"R{race_no}: ❌ 赛果获取失败 — {e}")
            all_reviews.append({
                "race_no": race_no,
                "status": "no_result",
                "error": str(e),
                "race_name": race_info.get("race_name", ""),
                "predicted_top4": [
                    {"horse_no": s["horse_no"], "horse_name": s["horse_name"], "win_score": s["win_score"]}
                    for s in sorted(scores, key=lambda x: -x["win_score"])[:4]
                ],
            })
            continue

        # Review
        review = review_prediction(scores, results)
        review["race_no"] = race_no
        review["race_name"] = race_info.get("race_name", "")
        review["distance"] = race_info.get("distance", 0)
        review["surface"] = race_info.get("surface", "")
        review["class_level"] = race_info.get("class_level", "")
        review["results"] = results
        review["results_source"] = src_status
        review["predicted_scores"] = [
            {"horse_no": s["horse_no"], "horse_name": s["horse_name"], "win_score": s["win_score"]}
            for s in sorted(scores, key=lambda x: -x["win_score"])[:4]
        ]

        # Map results to horse names
        result_by_no = {r["horse_no"]: r for r in results}
        review["actual_top4_detail"] = [
            {
                "horse_no": r["horse_no"],
                "horse_name": r["horse_name"],
                "placing": r["placing"],
                "win_odds": r.get("win_odds"),
            }
            for r in results[:4]
        ]

        all_reviews.append(review)

        # Print per-race
        winner = results[0] if results else None
        wn = winner["horse_name"] if winner else "?"
        wno = winner["horse_no"] if winner else "?"
        status = "✅ 赢" if review["first_won"] else ("🟡 入位" if review["first_placed"] else ("🔵 前四" if review["first_top4"] else "❌ 不入"))
        print(f"R{race_no}: 首选 {review['predicted_first']}号 → 实际冠军 {wno}号{wn} | {status} | 前四命中 {review['top4_hit_count']}/4")

    # Overall metrics
    done = [r for r in all_reviews if "first_won" in r]
    total = len(done)
    if total == 0:
        print("\n无有效复盘数据。")
        return

    first_won = sum(1 for r in done if r["first_won"])
    first_placed = sum(1 for r in done if r["first_placed"])
    champ_in_top4 = sum(1 for r in done if r.get("actual_winner") in r.get("predicted_top4", []))
    top3_covered = 0
    top3_total = 0
    top4_hit_total = 0

    for r in done:
        top3_hits = sum(1 for h in r.get("actual_top3", []) if h in r["predicted_top4"])
        top3_covered += top3_hits
        top3_total += min(3, len(r.get("actual_top3", [])))
        top4_hit_total += r["top4_hit_count"]

    print("\n" + "=" * 60)
    print("                   2026-11-29 沙田 赛后复盘")
    print("=" * 60)
    print(f"总场次: {total}")
    print(f"首选命中冠军: {first_won}/{total} ({first_won/total:.0%})")
    print(f"首选入前三: {first_placed}/{total} ({first_placed/total:.0%})")
    print(f"冠军在预测前四: {champ_in_top4}/{total} ({champ_in_top4/total:.0%})")
    print(f"前三被前四覆盖: {top3_covered}/{top3_total} ({top3_covered/top3_total:.0%})")
    print(f"前四平均命中: {top4_hit_total/total:.1f}/4")

    # Per-race detail table
    print("\n" + "-" * 60)
    print("逐场明细")
    print("-" * 60)
    for r in done:
        scores = r.get("predicted_scores", [])
        pred_str = " > ".join(f"{s['horse_no']}号 {s['horse_name']} ({s['win_score']:.0f})" for s in scores)

        actual = r.get("actual_top4_detail", [])
        act_str = " → ".join(f"{a['placing']}.{a['horse_no']}号{a['horse_name']}" for a in actual)

        print(f"\nR{r['race_no']} {r.get('race_name','')} ({r.get('distance','')}m {r.get('surface','')} {r.get('class_level','')})")
        print(f"  预测: {pred_str}")
        print(f"  实际: {act_str}")
        print(f"  结果: 首选{'✅赢' if r['first_won'] else ('入位' if r['first_placed'] else ('前四' if r['first_top4'] else '❌不入前四'))} | 前四命中 {r['top4_hit_count']}/4")

    # Missing
    missing = [r for r in all_reviews if "first_won" not in r]
    if missing:
        missing_nums = [str(r["race_no"]) for r in missing]
        print(f"\n缺失: {len(missing)} 场 — R{', R'.join(missing_nums)}")

    # Save full review
    out_path = ROOT / "data" / "reviews" / f"{race_date}_review.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "race_date": race_date,
            "course": "ST",
            "total_races": total,
            "metrics": {
                "first_won": first_won,
                "first_placed": first_placed,
                "champ_in_top4": champ_in_top4,
                "top3_covered": top3_covered,
                "top3_total": top3_total,
                "top4_hit_avg": round(top4_hit_total / total, 2),
                "first_won_rate": round(first_won / total, 3),
                "first_placed_rate": round(first_placed / total, 3),
                "champ_in_top4_rate": round(champ_in_top4 / total, 3),
                "top3_coverage_rate": round(top3_covered / top3_total, 3),
            },
            "reviews": all_reviews,
        }, f, ensure_ascii=False, indent=2, default=str)

    print(f"\n复盘数据已保存: {out_path}")


if __name__ == "__main__":
    main()