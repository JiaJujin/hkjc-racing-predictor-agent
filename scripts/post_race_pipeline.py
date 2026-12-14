"""Post-race pipeline: review -> tune -> ROI report.

Usage: python scripts/post_race_pipeline.py [DATE] [COURSE]
  DATE   defaults to today (YYYY-MM-DD)
  COURSE defaults to ST
"""

import itertools
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hkjc_agent.scrapers.racecard import parse_racecard_html
from hkjc_agent.analyzer import analyze_race
from hkjc_agent.review import review_prediction
from hkjc_agent.scrapers.results import fetch_results

# ── 参数解析: 支持 --course HV 和 today ──
_date_arg = None
_course_arg = None
for a in sys.argv[1:]:
    if a == "--course":
        continue  # 下一个循环取到值
    if _course_arg is None and a in ("ST", "HV"):
        _course_arg = a
    elif a in ("today", "TODAY"):
        _date_arg = datetime.now().strftime("%Y-%m-%d")
    elif _date_arg is None and not a.startswith("--"):
        _date_arg = a

DATE = _date_arg or datetime.now().strftime("%Y-%m-%d")
COURSE = _course_arg or "ST"
CACHE_DIR = ROOT / "data" / "cache" / "results"
REVIEW_DIR = ROOT / "data" / "reviews"


# ---- Step 1: find available races ----
def find_races(date: str, course: str) -> list[int]:
    race_nos = []
    for r in range(1, 12):
        cache = ROOT / "data" / "cache" / "racecards" / f"{date}_{course}_R{r}.html"
        if cache.exists():
            race_nos.append(r)
    return race_nos


race_numbers = find_races(DATE, COURSE)
if not race_numbers:
    print(f"没有找到 {DATE} {COURSE} 的排位表缓存，中止。")
    sys.exit(1)

print(f"赛后复盘流水线 — {DATE} {COURSE} — {len(race_numbers)} 场赛事\n")


# ---- Step 2: process each race ----
combined_reviews = []
metrics = {
    "first_won": 0, "first_placed": 0, "champ_in_top4": 0,
    "top3_covered": 0, "top3_total": 0, "top4_hit_avg": 0,
}

for race_no in race_numbers:
    print(f"R{race_no}...", end=" ", flush=True)

    # Parse racecard
    cache_path = ROOT / "data" / "cache" / "racecards" / f"{DATE}_{COURSE}_R{race_no}.html"
    if not cache_path.exists():
        print("缺排位表")
        continue

    html = cache_path.read_text("utf-8", errors="ignore")
    try:
        race = parse_racecard_html(html)
    except Exception as e:
        print(f"解析失败: {e}")
        continue

    if not race or not race.entries:
        print("无马匹数据")
        continue

    # Analyze
    analysis = analyze_race(race)

    # Fetch results
    try:
        results, _ = fetch_results(DATE, COURSE, race_no, refresh=False)
    except Exception as e:
        print(f"赛果失败: {e}")
        continue

    if not results:
        print("无赛果数据")
        continue

    # Build scores for review_prediction (needs {horse_no, horse_name, win_score})
    scores_for_review = [
        {"horse_no": h.horse_no, "horse_name": h.horse_name, "win_score": h.win_score}
        for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
    ]
    review = review_prediction(scores_for_review, results)

    # ── 跑法补充（从DB查找）──
    from hkjc_agent.running_style import lookup_style as _lookup_rs
    entry_styles = {}
    for e in race.entries:
        if not e.running_style and e.horse_name:
            s = _lookup_rs(e.horse_name, horse_code=e.horse_code)
            if s:
                entry_styles[e.horse_no] = s
                e.running_style = s
        if e.running_style:
            entry_styles[e.horse_no] = e.running_style

    # Build analysis dict (for tuner)
    analysis_dict = {
        "scores": [
            {
                "horse_no": h.horse_no, "horse_name": h.horse_name,
                "win_score": h.win_score, "place_score": h.place_score,
                "value_score": h.value_score, "risk_score": h.risk_score,
                "positive_tags": h.positive_tags,
                "risk_tags": h.risk_tags,
                "short_reason": h.short_reason,
                "running_style": entry_styles.get(h.horse_no),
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

    # Save per-race review (tuner format)
    tuner_record = {
        "race": race_dict,
        "analysis": analysis_dict,
        "results": results,
        "review": review,
    }
    out_path = REVIEW_DIR / f"{DATE}_{COURSE}_R{race_no}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(tuner_record, ensure_ascii=False, indent=2), encoding="utf-8")

    # Load original pre-race prediction for ROI (use the actual prediction, not re-analysis)
    pred_files = sorted(
        ROOT.glob(f"data/predictions/{DATE}_R{race_no}_*.json"),
        key=lambda p: p.name  # timestamp in filename sorts chronologically
    )
    if pred_files:
        pred_data = json.loads(pred_files[-1].read_text("utf-8"))
        pred_scores = pred_data.get("analysis", {}).get("scores", [])
        # Sort by win_score to get original top 4
        orig_sorted = sorted(pred_scores, key=lambda s: s.get("win_score", 0), reverse=True)
        orig_top4 = [s["horse_no"] for s in orig_sorted[:4]]
        orig_top3 = orig_top4[:3]
        orig_first = orig_top4[0]
        # Build predicted_scores list for ROI (name lookup)
        predicted_scores = [
            {"horse_no": s["horse_no"], "horse_name": s.get("horse_name", "?")}
            for s in orig_sorted
        ]
        # Recalculate review against original prediction
        orig_review = {
            "predicted_first": orig_first,
            "predicted_top3": orig_top3,
            "predicted_top4": orig_top4,
            "actual_winner": review["actual_winner"],
            "actual_top3": review["actual_top3"],
            "actual_top4": review["actual_top4"],
            "first_won": orig_first == review["actual_winner"],
            "first_placed": orig_first in review["actual_top3"],
            "first_top4": orig_first in review["actual_top4"],
            "top3_hit_count": len([h for h in orig_top3 if h in review["actual_top3"]]),
            "top3_hits": [h for h in orig_top3 if h in review["actual_top3"]],
            "top4_hit_count": len([h for h in orig_top4 if h in review["actual_top4"]]),
            "top4_hits": [h for h in orig_top4 if h in review["actual_top4"]],
        }
    else:
        # Fallback: re-run predict_race (含赔率/贴士/成对因子) 以保持排名一致
        try:
            from hkjc_agent.analyzer import predict_race
            fallback_race, fallback_analysis, _, _ = predict_race(
                race_date=DATE, course=COURSE, race_no=race_no,
                odds_source="stheadline", refresh_racecard=False, fetch_tips=False,
                save=False, verbose=False,
            )
            predicted_scores = [
                {"horse_no": h.horse_no, "horse_name": h.horse_name}
                for h in sorted(fallback_analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
            ]
            fallback_top4 = [s["horse_no"] for s in predicted_scores[:4]]
            fallback_top3 = fallback_top4[:3]
            fallback_first = fallback_top4[0]
        except Exception:
            # 如果 predict_race 也失败，才用 analyze_race 的旧结果
            predicted_scores = [
                {"horse_no": h.horse_no, "horse_name": h.horse_name}
                for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
            ]
            fallback_top4 = [s["horse_no"] for s in predicted_scores[:4]]
            fallback_top3 = fallback_top4[:3]
            fallback_first = fallback_top4[0]

        orig_review = {
            "predicted_first": fallback_first,
            "predicted_top3": fallback_top3,
            "predicted_top4": fallback_top4,
            "actual_winner": review["actual_winner"],
            "actual_top3": review["actual_top3"],
            "actual_top4": review["actual_top4"],
            "first_won": fallback_first == review["actual_winner"],
            "first_placed": fallback_first in review["actual_top3"],
            "first_top4": fallback_first in review["actual_top4"],
            "top3_hit_count": len([h for h in fallback_top3 if h in review["actual_top3"]]),
            "top3_hits": [h for h in fallback_top3 if h in review["actual_top3"]],
            "top4_hit_count": len([h for h in fallback_top4 if h in review["actual_top4"]]),
            "top4_hits": [h for h in fallback_top4 if h in review["actual_top4"]],
        }

    combined_entry = {
        "predicted_first": orig_review["predicted_first"],
        "predicted_top3": orig_review["predicted_top3"],
        "predicted_top4": orig_review["predicted_top4"],
        "actual_winner": orig_review["actual_winner"],
        "actual_top3": orig_review["actual_top3"],
        "actual_top4": orig_review["actual_top4"],
        "first_won": orig_review["first_won"],
        "first_placed": orig_review["first_placed"],
        "first_top4": orig_review["first_top4"],
        "top3_hit_count": orig_review["top3_hit_count"],
        "top3_hits": orig_review["top3_hits"],
        "top4_hit_count": orig_review["top4_hit_count"],
        "top4_hits": orig_review["top4_hits"],
        "summary": "",
        "race_no": race_no,
        "race_name": race.race_name or "",
        "distance": race.distance,
        "surface": race.surface,
        "class_level": race.class_level,
        "going": race.going,
        "predicted_scores": predicted_scores,
        "results": results,
    }
    combined_reviews.append(combined_entry)

    # Update metrics
    if orig_review["first_won"]:
        metrics["first_won"] += 1
    if orig_review["first_placed"]:
        metrics["first_placed"] += 1
    if orig_review["actual_winner"] in orig_review["predicted_top4"]:
        metrics["champ_in_top4"] += 1
    metrics["top3_covered"] += orig_review["top3_hit_count"]
    metrics["top3_total"] += 3
    metrics["top4_hit_avg"] += orig_review["top4_hit_count"]

    wn = results[0]["horse_name"] if results else "?"
    tag = "WIN" if orig_review["first_won"] else ("PLACE" if orig_review["first_placed"] else "LOSS")
    print(f"{len(race.entries)}匹 | 冠军{wn} | {tag}")


# ---- Step 3: Save combined review ----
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


# ---- Step 4: Run tuner ----
print("\n运行权重调优...")
print("  重建 pace_stats...")
from hkjc_agent.pace_stats import build_pace_stats, save_pace_stats
ps = build_pace_stats()
if ps:
    p_out = save_pace_stats(ps)
    print(f"  pace_stats 已更新: {p_out}")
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
    pace_n = result.get("pace_scenarios", 0)
    pace_msg = f"，{pace_n} 个 pace 场景" if pace_n else ""
    print(f"权重已更新: {updated_count} 项调整{pace_msg}, 保存到 {result['weights_path']}")


# ---- Step 5: ROI report ----
print("\n" + "=" * 55)
print("ROI 模拟报告 — 三种投注玩法")
print("=" * 55)


# 5a: Win (独赢) — 每场首选 $10
def calc_win_roi(reviews_list: list[dict]) -> dict:
    total_bet = 0
    total_return = 0.0
    details = []
    for r in reviews_list:
        race_no = r["race_no"]
        first_pick = r["predicted_first"]
        pred_scores = r.get("predicted_scores", [])
        names = {s["horse_no"]: s["horse_name"] for s in pred_scores}
        first_name = names.get(first_pick, "?")
        results_data = r.get("results", [])
        result_by_no = {res["horse_no"]: res for res in results_data}
        horse_result = result_by_no.get(first_pick, {})
        win_odds = horse_result.get("win_odds")
        placing = horse_result.get("placing")

        total_bet += 10
        if r["first_won"] and win_odds:
            ret = round(10 * win_odds, 1)
            total_return += ret
            details.append(f'R{race_no}: {first_pick}号 {first_name} WIN {win_odds}x  +${ret:.1f}')
        else:
            placing_str = f"第{placing}名" if placing else "?"
            details.append(f'R{race_no}: {first_pick}号 {first_name} {placing_str}  -$10')

    roi = (total_return - total_bet) / total_bet * 100 if total_bet else 0
    return {"bet": total_bet, "return": total_return, "roi": roi, "details": details}


# 5b: Quinella Place (位置Q) — 首选做胆 + 次选/三选做脚, 每注$10, 每场2注
def parse_qp_dividends(html_text: str) -> dict:
    table_m = re.search(
        r'<table[^>]*class="table_bd f_tac f_fs13[^"]*"[^>]*>(.*?)</table>',
        html_text, re.S
    )
    if not table_m:
        return {}
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table_m.group(1), re.S)
    current_pool = None
    dividends = {}
    for row in rows:
        cells = re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)
        cleaned = [re.sub(r'<[^>]+>', '', c).strip() for c in cells]
        if len(cleaned) == 3:
            current_pool = cleaned[0].strip()
            combo_str = cleaned[1]
            div_str = cleaned[2]
        elif len(cleaned) == 2 and current_pool:
            combo_str = cleaned[0]
            div_str = cleaned[1]
        else:
            continue
        if current_pool != "QUINELLA PLACE":
            continue
        parts = combo_str.split(",")
        if len(parts) >= 2:
            try:
                key = tuple(sorted([int(parts[0]), int(parts[1])]))
                dividends[key] = float(div_str)
            except (ValueError, IndexError):
                pass
    return dividends


def calc_qp_roi(reviews_list: list[dict]) -> dict:
    total_bet = 0
    total_return = 0.0
    details = []
    for r in reviews_list:
        race_no = r["race_no"]
        pred_top3 = r["predicted_top3"]
        banker = pred_top3[0]
        legs = [pred_top3[1], pred_top3[2]]
        pred_scores = r.get("predicted_scores", [])
        names = {s["horse_no"]: s["horse_name"] for s in pred_scores}
        banker_name = names.get(banker, "?")
        actual_top3 = set(r.get("actual_top3", []))

        cache_file = CACHE_DIR / f"{DATE}_{COURSE}_R{race_no}.html"
        qp_divs = {}
        if cache_file.exists():
            qp_divs = parse_qp_dividends(cache_file.read_text("utf-8", errors="ignore"))

        race_return = 0.0
        leg_detail = []
        for leg in legs:
            leg_name = names.get(leg, "?")
            combo = tuple(sorted([banker, leg]))
            hit = banker in actual_top3 and leg in actual_top3
            div = qp_divs.get(combo, 0)
            total_bet += 10
            if hit and div > 0:
                race_return += div
                leg_detail.append(f"  {banker}+{leg} 中 ${div:.1f}")
            elif hit:
                leg_detail.append(f"  {banker}+{leg} 入前三但无QP派彩")
            else:
                leg_detail.append(f"  {banker}+{leg} 不中")

        total_return += race_return
        details.append({
            "race": f"R{race_no}",
            "banker": f"{banker}号 {banker_name}",
            "legs": f"{legs[0]}号+{legs[1]}号",
            "return": race_return,
            "lines": leg_detail,
        })

    roi = (total_return - total_bet) / total_bet * 100 if total_bet else 0
    hits = sum(1 for d in details if d["return"] > 0)
    return {"bet": total_bet, "return": total_return, "roi": roi, "hits": hits, "details": details}


# 5c: Trio (单T) — 首选做胆 + 次/三/四选任二做脚, 每注$10, 每场C(3,2)=3注
def parse_trio_dividend(html_text: str) -> float | None:
    table_m = re.search(
        r'<table[^>]*class="table_bd f_tac f_fs13[^"]*"[^>]*>(.*?)</table>',
        html_text, re.S
    )
    if not table_m:
        return None
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table_m.group(1), re.S)
    current_pool = None
    for row in rows:
        cells = re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)
        cleaned = [re.sub(r'<[^>]+>', '', c).strip() for c in cells]
        if len(cleaned) == 3:
            current_pool = cleaned[0].strip()
            combo_str = cleaned[1]
            div_str = cleaned[2]
        elif len(cleaned) == 2 and current_pool:
            combo_str = cleaned[0]
            div_str = cleaned[1]
        else:
            continue
        if current_pool != "TRIO":
            continue
        parts = combo_str.split(",")
        if len(parts) == 3:
            try:
                return float(div_str)
            except ValueError:
                pass
    return None


def calc_trio_roi(reviews_list: list[dict]) -> dict:
    total_bet = 0
    total_return = 0.0
    details = []
    for r in reviews_list:
        race_no = r["race_no"]
        pred_top4 = r["predicted_top4"]
        banker = pred_top4[0]
        legs = pred_top4[1:4]
        pred_scores = r.get("predicted_scores", [])
        names = {s["horse_no"]: s["horse_name"] for s in pred_scores}
        banker_name = names.get(banker, "?")
        actual_top3 = set(r.get("actual_top3", []))
        banker_in = banker in actual_top3

        cache_file = CACHE_DIR / f"{DATE}_{COURSE}_R{race_no}.html"
        trio_div = None
        if cache_file.exists():
            trio_div = parse_trio_dividend(cache_file.read_text("utf-8", errors="ignore"))

        race_return = 0.0
        combo_lines = []
        for leg_pair in itertools.combinations(legs, 2):
            total_bet += 10
            hit = banker_in and leg_pair[0] in actual_top3 and leg_pair[1] in actual_top3
            leg_str = "+".join(str(l) for l in leg_pair)
            if hit and trio_div:
                race_return += trio_div
                combo_lines.append(f"  {banker}+{leg_str} 中 ${trio_div:.1f}")
            elif hit:
                combo_lines.append(f"  {banker}+{leg_str} 入前三但无TRIO派彩")
            else:
                combo_lines.append(f"  {banker}+{leg_str} 不中")

        total_return += race_return
        details.append({
            "race": f"R{race_no}",
            "banker": f"{banker}号 {banker_name}",
            "legs": ", ".join(f"{l}号" for l in legs),
            "return": race_return,
            "lines": combo_lines,
        })

    roi = (total_return - total_bet) / total_bet * 100 if total_bet else 0
    hits = sum(1 for d in details if d["return"] > 0)
    return {"bet": total_bet, "return": total_return, "roi": roi, "hits": hits, "details": details}


# Run ROI calculations
win = calc_win_roi(combined_reviews)
qp = calc_qp_roi(combined_reviews)
trio = calc_trio_roi(combined_reviews)

print("\n--- 独赢 (首选 $10/场) ---")
for d in win["details"]:
    print(d)
print(f"总投注 ${win['bet']} | 总派彩 ${win['return']:.1f} | 净盈亏 ${win['return']-win['bet']:.1f} | ROI {win['roi']:.0f}%")

print("\n--- 位置Q (首选胆+次/三选脚, $20/场) ---")
for d in qp["details"]:
    print(f"{d['race']}: 胆 {d['banker']}")
    for line in d["lines"]:
        print(line)
print(f"总投注 ${qp['bet']} | 总派彩 ${qp['return']:.1f} | 净盈亏 ${qp['return']-qp['bet']:.1f} | ROI {qp['roi']:.0f}% | 命中 {qp['hits']}/{len(qp['details'])} 场")

print("\n--- 单T (首选胆+二/三/四选任二脚, $30/场) ---")
for d in trio["details"]:
    print(f"{d['race']}: 胆 {d['banker']} | 脚 {d['legs']}")
    for line in d["lines"]:
        print(line)
print(f"总投注 ${trio['bet']} | 总派彩 ${trio['return']:.1f} | 净盈亏 ${trio['return']-trio['bet']:.1f} | ROI {trio['roi']:.0f}% | 命中 {trio['hits']}/{len(trio['details'])} 场")

print("\n" + "=" * 55)
print("流水线完成。")