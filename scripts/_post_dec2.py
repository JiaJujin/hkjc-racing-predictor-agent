"""Build minimal Race objects from results HTML and run post-race pipeline for 2026-12-02 HV."""
import json, re, sys
from pathlib import Path
from datetime import datetime
from html import unescape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hkjc_agent.models import Race, HorseEntry
from hkjc_agent.analyzer import analyze_race
from hkjc_agent.review import review_prediction
from hkjc_agent.scrapers.results import parse_results_html
from hkjc_agent.scrapers.racecard import parse_racecard_html

DATE = "2026-12-02"
COURSE = "HV"
RESULTS_DIR = ROOT / "data" / "cache" / "results"
REVIEW_DIR = ROOT / "data" / "reviews"


def parse_race_info_from_results(html: str) -> dict:
    """Extract race metadata from results page."""
    info = {}
    # Class - Distance: "Class 5 - 1000M - (40-0)"
    m = re.search(r'Class\s+(\d+)\s*-\s*(\d+)M', html)
    if m:
        info["class_level"] = m.group(1)
        info["distance"] = int(m.group(2))
    
    # Going
    m = re.search(r'Going\s*:</td>\s*<td[^>]*>([A-Z ]+)</td>', html)
    if m:
        info["going"] = m.group(1).strip()
    
    # Race name
    m = re.search(r'<tr>\s*<td>([A-Z][A-Z ]+HANDICAP)</td>', html)
    if m:
        info["race_name"] = m.group(1).strip()
    
    # Surface & rail: TURF - "A" Course
    m = re.search(r'Course\s*:</td>\s*<td[^>]*>(TURF|AWT)\s*-?\s*"?([^"]*)"?\s*(?:Course)?</td>', html)
    if m:
        info["surface"] = m.group(1).strip()
        info["rail_position"] = m.group(2).strip() if m.group(2) else ""
    
    return info


def parse_entries_from_results(html: str) -> list[dict]:
    """Parse horse entries from results performance table."""
    # Find the performance table
    table_match = re.search(r'<div class="performance">\s*<table.*?</table>', html, flags=re.S | re.I)
    if not table_match:
        return []
    
    table = table_match.group(0)
    rows = re.findall(r'<tr(?:\s[^>]*)?>\s*(.*?)\s*</tr>', table, flags=re.S | re.I)
    
    entries = []
    for row in rows:
        cells_raw = re.findall(r'<td\b[^>]*>(.*?)</td>', row, flags=re.S | re.I)
        if len(cells_raw) < 12:
            continue
        
        cells = []
        for c in cells_raw:
            # Remove HTML tags
            text = re.sub(r'<[^>]+>', ' ', c)
            text = unescape(text)
            text = re.sub(r'\s+', ' ', text).strip()
            cells.append(text)
        
        if len(cells) < 12:
            continue
        
        placing = cells[0].strip()
        if not placing.isdigit():
            continue
        
        horse_no = cells[1].strip()
        if not horse_no.isdigit():
            continue
        
        # Horse name: extract from "MAPOGO (L175)" format
        horse_name = cells[2].strip()
        horse_code = None
        m = re.search(r'\(([A-Z]\d+)\)', horse_name)
        if m:
            horse_code = m.group(1)
            horse_name = re.sub(r'\s*\([A-Z]\d+\)', '', horse_name).strip()
        
        jockey = cells[3].strip() if len(cells) > 3 else None
        trainer = cells[4].strip() if len(cells) > 4 else None
        weight = int(cells[5]) if len(cells) > 5 and cells[5].isdigit() else None
        body_weight = int(cells[6]) if len(cells) > 6 and cells[6].isdigit() else None
        draw = int(cells[7]) if len(cells) > 7 and cells[7].isdigit() else None
        finish_time = cells[10].strip() if len(cells) > 10 else None
        
        # Win odds
        win_odds = None
        if len(cells) > 11:
            try:
                win_odds = float(cells[11])
            except (ValueError, TypeError):
                pass
        
        entries.append({
            "horse_no": int(horse_no),
            "horse_name": horse_name,
            "horse_code": horse_code,
            "jockey": jockey,
            "trainer": trainer,
            "weight": weight,
            "body_weight": body_weight,
            "draw": draw,
            "win_odds": win_odds,
        })
    
    return entries


# Main
print(f"赛后复盘 — {DATE} {COURSE}\n")

race_infos = {}
all_entries = {}
all_results = {}

for rn in range(1, 12):
    cache_path = RESULTS_DIR / f"{DATE}_{COURSE}_R{rn}.html"
    if not cache_path.exists():
        continue
    
    html = cache_path.read_text("utf-8", errors="ignore")
    
    # Parse race info
    info = parse_race_info_from_results(html)
    if not info or "distance" not in info:
        print(f"R{rn}: 无法解析赛事信息，跳过")
        continue
    race_infos[rn] = info
    
    # Parse entries
    entries = parse_entries_from_results(html)
    all_entries[rn] = entries
    
    # Parse actual results
    results = parse_results_html(html)
    all_results[rn] = results
    
    print(f"R{rn}: {info.get('class_level', '?')}班 {info.get('distance')}m {info.get('going', '?')} | {len(entries)}匹马 | 冠军 {results[0].get('horse_name', '?') if results else '?'}")

print(f"\n共 {len(race_infos)} 场赛事\n")
print("=" * 50)

# Run analysis and review for each race
combined_reviews = []
metrics = {
    "first_won": 0, "first_placed": 0, "champ_in_top4": 0,
    "top3_covered": 0, "top3_total": 0, "top4_hit_avg": 0,
}

for rn in sorted(race_infos.keys()):
    info = race_infos[rn]
    entries_data = all_entries[rn]
    results = all_results[rn]
    
    print(f"\nR{rn} 分析中...")
    
    # Build Race object
    horse_entries = []
    for e in entries_data:
        he = HorseEntry(
            horse_no=e["horse_no"],
            horse_name=e["horse_name"],
            horse_code=e.get("horse_code"),
            jockey=e.get("jockey"),
            trainer=e.get("trainer"),
            weight=e.get("weight"),
            body_weight=e.get("body_weight"),
            draw=e.get("draw"),
            win_odds=e.get("win_odds"),
        )
        horse_entries.append(he)
    
    race = Race(
        race_date=DATE,
        race_no=rn,
        venue=COURSE,
        surface=info.get("surface", "TURF"),
        rail_position=info.get("rail_position", ""),
        distance=info.get("distance", 1000),
        class_level=info.get("class_level", "?"),
        going=info.get("going", "GOOD"),
        race_name=info.get("race_name", ""),
        entries=horse_entries,
    )
    
    # Analyze
    try:
        analysis = analyze_race(race)
    except Exception as e:
        print(f"  R{rn} 分析失败: {e}")
        continue
    
    # Review
    scores_for_review = [
        {"horse_no": h.horse_no, "horse_name": h.horse_name, "win_score": h.win_score}
        for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
    ]
    review = review_prediction(scores_for_review, results)
    
    # Save per-race review
    analysis_dict = {
        "scores": [
            {
                "horse_no": h.horse_no, "horse_name": h.horse_name,
                "win_score": h.win_score, "place_score": h.place_score,
                "value_score": h.value_score, "risk_score": h.risk_score,
                "positive_tags": h.positive_tags, "risk_tags": h.risk_tags,
                "short_reason": h.short_reason,
            }
            for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
        ],
        "missing_fields": analysis.missing_fields,
    }
    
    race_dict = {
        "race_date": DATE, "race_no": rn,
        "venue": race.venue, "surface": race.surface,
        "distance": race.distance, "class_level": race.class_level,
        "going": race.going, "race_name": race.race_name or "",
    }
    
    tuner_record = {
        "race": race_dict,
        "analysis": analysis_dict,
        "results": results,
        "review": review,
    }
    out_path = REVIEW_DIR / f"{DATE}_{COURSE}_R{rn}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(tuner_record, ensure_ascii=False, indent=2), encoding="utf-8")
    
    # Build combined entry
    sorted_scores = sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
    pred_top4 = [h.horse_no for h in sorted_scores[:4]]
    pred_top3 = pred_top4[:3]
    pred_first = pred_top4[0]
    
    combined_entry = {
        "predicted_first": pred_first,
        "predicted_top3": pred_top3,
        "predicted_top4": pred_top4,
        "actual_winner": review["actual_winner"],
        "actual_top3": review["actual_top3"],
        "actual_top4": review["actual_top4"],
        "first_won": pred_first == review["actual_winner"],
        "first_placed": pred_first in review["actual_top3"],
        "first_top4": pred_first in review["actual_top4"],
        "top3_hit_count": len([h for h in pred_top3 if h in review["actual_top3"]]),
        "top3_hits": [h for h in pred_top3 if h in review["actual_top3"]],
        "top4_hit_count": len([h for h in pred_top4 if h in review["actual_top4"]]),
        "top4_hits": [h for h in pred_top4 if h in review["actual_top4"]],
        "summary": "",
        "race_no": rn,
        "race_name": race.race_name or "",
        "distance": race.distance,
        "surface": race.surface,
        "class_level": race.class_level,
        "going": race.going,
        "predicted_scores": [
            {"horse_no": h.horse_no, "horse_name": h.horse_name}
            for h in sorted_scores
        ],
        "results": results,
    }
    combined_reviews.append(combined_entry)
    
    # Update metrics
    if combined_entry["first_won"]:
        metrics["first_won"] += 1
    if combined_entry["first_placed"]:
        metrics["first_placed"] += 1
    if review["actual_winner"] in pred_top4:
        metrics["champ_in_top4"] += 1
    metrics["top3_covered"] += combined_entry["top3_hit_count"]
    metrics["top3_total"] += 3
    metrics["top4_hit_avg"] += combined_entry["top4_hit_count"]
    
    wn = results[0]["horse_name"] if results else "?"
    tag = "WIN" if combined_entry["first_won"] else ("PLACE" if combined_entry["first_placed"] else "LOSS")
    print(f"  Top4: {pred_top4} | 冠军 {wn}(#{review['actual_winner']}) | {tag}")
    print(f"  前三命中: {combined_entry['top3_hits']} ({combined_entry['top3_hit_count']}/3)")
    if analysis.missing_fields:
        print(f"  缺数据: {', '.join(analysis.missing_fields[:5])}")


# Save combined review
n = len(combined_reviews)
metrics["first_won_rate"] = round(metrics["first_won"] / n, 3) if n else 0
metrics["first_placed_rate"] = round(metrics["first_placed"] / n, 3) if n else 0
metrics["champ_in_top4_rate"] = round(metrics["champ_in_top4"] / n, 3) if n else 0
metrics["top3_coverage_rate"] = round(metrics["top3_covered"] / metrics["top3_total"], 3) if metrics["top3_total"] else 0
metrics["top4_hit_avg"] = round(metrics["top4_hit_avg"] / n, 2) if n else 0

combined = {
    "race_date": DATE, "course": COURSE,
    "total_races": n, "metrics": metrics,
    "reviews": combined_reviews,
}
combined_path = REVIEW_DIR / f"{DATE}_review.json"
combined_path.write_text(json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n合并复盘已保存: {combined_path}")

# Print metrics summary
print(f"\n{'='*50}")
print(f"预测指标汇总 ({DATE} {COURSE}):")
print(f"  首选胜出: {metrics['first_won']}/{n} ({metrics['first_won_rate']:.0%})")
print(f"  首选入前三: {metrics['first_placed']}/{n} ({metrics['first_placed_rate']:.0%})")
print(f"  冠军在Top4: {metrics['champ_in_top4']}/{n} ({metrics['champ_in_top4_rate']:.0%})")
print(f"  前三覆盖: {metrics['top3_covered']}/{metrics['top3_total']} ({metrics['top3_coverage_rate']:.0%})")
print(f"  前四平均命中: {metrics['top4_hit_avg']}")

# Run tuner
print(f"\n运行权重调优...")
from hkjc_agent.scoring_tuner import tune
result = tune()
if result.get("status") == "no_reviews":
    print(result["message"])
else:
    print(f"读取 {result['review_count']} 条复盘记录")
    updated_count = 0
    for sc in result.get("scenarios") or []:
        for e in sc["entries"]:
            if e["tuned_weight"] != e["base_weight"]:
                updated_count += 1
    print(f"权重已更新: {updated_count} 项调整")

print("\nDone. 注意：本次分析使用赛果页面数据，缺少 rating/recent_runs/gear 等深度字段，预测质量会低于正常水平。")