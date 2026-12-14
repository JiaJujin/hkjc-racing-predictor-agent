"""Build reviews with tags from cached racecards, then tune weights."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hkjc_agent.scrapers.racecard import parse_racecard_html
from hkjc_agent.analyzer import analyze_race
from hkjc_agent.review import review_prediction
from hkjc_agent.scrapers.results import fetch_results

DATE = "2026-11-29"
COURSE = "ST"

for race_no in range(1, 12):
    cache_path = ROOT / "data" / "cache" / "racecards" / f"{DATE}_ST_R{race_no}.html"
    if not cache_path.exists():
        print(f"R{race_no}: 缺失缓存排位表")
        continue

    print(f"R{race_no}...", end=" ", flush=True)
    html = cache_path.read_text("utf-8", errors="ignore")
    
    try:
        race = parse_racecard_html(html)
    except Exception as e:
        print(f"解析排位表失败: {e}")
        continue

    if not race or not race.entries:
        print("无马匹数据")
        continue

    # Run analysis
    analysis = analyze_race(race)

    # Fetch results
    try:
        results, _ = fetch_results(DATE, COURSE, race_no, refresh=False)
    except Exception as e:
        print(f"赛果失败: {e}")
        continue

    # Build scores for review
    scores_for_review = [
        {"horse_no": h.horse_no, "horse_name": h.horse_name, "win_score": h.win_score}
        for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
    ]
    review = review_prediction(scores_for_review, results)

    # Build analysis dict with tags
    analysis_dict = {
        "scores": [
            {
                "horse_no": h.horse_no, "horse_name": h.horse_name,
                "win_score": h.win_score, "place_score": h.place_score,
                "value_score": h.value_score, "risk_score": h.risk_score,
                "positive_tags": h.positive_tags,
                "risk_tags": h.risk_tags,
                "short_reason": h.short_reason,
            }
            for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
        ],
        "missing_fields": analysis.missing_fields,
    }

    race_dict = {
        "race_date": DATE, "race_no": race_no,
        "venue": race.venue, "surface": race.surface,
        "distance": race.distance, "class_level": race.class_level,
        "going": race.going, "race_name": race.race_name or "",
    }

    review_record = {
        "race": race_dict,
        "analysis": analysis_dict,
        "results": results,
        "review": review,
    }

    out_path = ROOT / "data" / "reviews" / f"{DATE}_ST_R{race_no}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(review_record, ensure_ascii=False, indent=2), encoding="utf-8")

    wn = results[0]["horse_name"] if results else "?"
    tag = "WIN" if review["first_won"] else ("PLACE" if review["first_placed"] else "LOSS")
    tagged = sum(1 for s in analysis_dict['scores'] if s['positive_tags'])
    print(f"{len(race.entries)} horses | winner {wn} | {tag} | tags: {tagged}")

print("\nDone. Running tuner...\n")

# Run the tuner
from hkjc_agent.scoring_tuner import tune
result = tune()
if result.get("status") == "no_reviews":
    print(result["message"])
else:
    print(f"读取 {result['review_count']} 条复盘记录\n")
    for sc in result.get("scenarios") or []:
        print(f"【{sc['scenario']}】")
        for e in sc["entries"]:
            arrow = "UP" if e["tuned_weight"] > e["base_weight"] else "DOWN" if e["tuned_weight"] < e["base_weight"] else "--"
            print(
                f"  {arrow} {e['tag']:12s}  命中 {e['hit_rate']:.0%} ({e['top4']}/{e['tagged']})  "
                f"{e['base_weight']} -> {e['tuned_weight']}"
            )
    print(f"\n权重已保存到 {result['weights_path']}")