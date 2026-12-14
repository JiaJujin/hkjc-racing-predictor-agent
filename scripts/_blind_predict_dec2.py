"""Blind prediction for 2026-12-02 HV using results page + tianxi historical data.

Strategy:
1. Parse results HTML for basic entry data (horse_no, name, jockey, trainer, weight, draw, odds)
2. Look up each horse in tianxi database for recent runs, ratings, running styles
3. Build best-possible Race objects and run blind predictions
4. Compare with actual results
"""
import csv, io, json, re, sys
# Fix encoding for Windows console
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
from collections import defaultdict
from pathlib import Path
from html import unescape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hkjc_agent.models import Race, HorseEntry, HorseAnalysis
from hkjc_agent.analyzer import analyze_race
from hkjc_agent.scrapers.results import parse_results_html

DATE = "2026-12-02"
COURSE = "HV"
RESULTS_DIR = ROOT / "data" / "cache" / "results"
TIANXI_DIR = ROOT / "data" / "tianxi_raw"

# ── Load tianxi historical data ──
print("加载天喜历史数据...")
tianxi_horses = defaultdict(list)  # horse_name -> [rows]
tianxi_csvs = sorted(TIANXI_DIR.glob("results_2026-*.csv"))
for csv_path in tianxi_csvs:
    try:
        with open(csv_path, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                name = row.get("horse_name", "").strip()
                if name:
                    # Extract clean name (remove code like (K209))
                    clean = re.sub(r'\s*\([A-Z]\d+\)', '', name).strip()
                    tianxi_horses[clean].append(row)
    except Exception:
        pass
print(f"  加载 {len(tianxi_csvs)} 个CSV, {len(tianxi_horses)} 匹独特马匹")


def lookup_horse_history(horse_name: str) -> dict:
    """Look up a horse's recent history from tianxi data."""
    clean = re.sub(r'\s*\([A-Z]\d+\)', '', horse_name).strip()
    rows = tianxi_horses.get(clean, [])
    # Also try case-insensitive
    if not rows:
        for k, v in tianxi_horses.items():
            if k.upper() == clean.upper():
                rows = v
                break
    
    if not rows:
        return {}
    
    # Sort by date desc
    rows_sorted = sorted(rows, key=lambda r: r.get("date", ""), reverse=True)
    
    # Get recent runs (last 6)
    recent = rows_sorted[:6]
    recent_runs = []
    running_styles = []
    ratings = []
    body_weights = []
    
    for r in recent:
        place = r.get("place", "")
        horse_no = r.get("horse_no", "")
        dist = r.get("distance_m", "")
        venue = r.get("venue", "")
        rp = r.get("running_position", "")
        going = r.get("going", "")
        
        # Build recent run string like "1/12 1200m ST"
        run_str = f"{place}/{horse_no or '?'} {dist}m {venue}"
        recent_runs.append(run_str)
        
        # Running style from position
        if rp:
            running_styles.append(rp)
        
        # Actual weight
        try:
            body_weights.append(float(r.get("declared_wt_lbs", 0)))
        except (ValueError, TypeError):
            pass
    
    # Parse rating range from most recent race
    rating_range = rows_sorted[0].get("rating_range", "") if rows_sorted else ""
    
    # Try to estimate individual rating from rating range and weight
    # This is approximate - rating_range is like "40-0" for the race
    rating = None
    if rating_range:
        parts = rating_range.split("-")
        if len(parts) == 2:
            try:
                hi = int(parts[0])
                lo = int(parts[1])
                rating = (hi + lo) // 2  # midpoint estimate
            except (ValueError, TypeError):
                pass
    
    # Body weight change
    bw_change = None
    if len(body_weights) >= 2:
        bw_change = int(body_weights[0] - body_weights[1])
    
    # Most common running style
    style = None
    if running_styles:
        # Parse position sequences like "3 3 1" -> leading digit
        leads = []
        for s in running_styles:
            parts = s.split()
            if parts:
                try:
                    pos = int(parts[0])
                    leads.append(pos)
                except (ValueError, TypeError):
                    pass
        if leads:
            avg_pos = sum(leads) / len(leads)
            if avg_pos <= 3:
                style = "LEAD"
            elif avg_pos <= 6:
                style = "MID"
            else:
                style = "BACK"
    
    return {
        "recent_runs": recent_runs,
        "running_style": style,
        "rating": rating,
        "body_weight_change": bw_change,
    }


def parse_race_info_from_results(html: str) -> dict:
    """Extract race metadata from results page."""
    info = {}
    m = re.search(r'Class\s+(\d+)\s*-\s*(\d+)M', html)
    if m:
        info["class_level"] = m.group(1)
        info["distance"] = int(m.group(2))
    
    m = re.search(r'Going\s*:</td>\s*<td[^>]*>([A-Z ]+)</td>', html)
    if m:
        info["going"] = m.group(1).strip()
    
    m = re.search(r'<tr>\s*<td>([A-Z][A-Z ]+HANDICAP)</td>', html)
    if m:
        info["race_name"] = m.group(1).strip()
    
    m = re.search(r'Course\s*:</td>\s*<td[^>]*>(TURF|AWT)\s*-?\s*"?([^"]*)"?\s*(?:Course)?</td>', html)
    if m:
        info["surface"] = m.group(1).strip()
        info["rail_position"] = m.group(2).strip() if m.group(2) else ""
    
    # Rating range: "(40-0)"
    m = re.search(r'\((\d+-\d+)\)', html)
    if m:
        info["rating_range"] = m.group(1)
    
    return info


def parse_entries_from_results(html: str) -> list[dict]:
    """Parse horse entries from results performance table."""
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
        
        horse_name = cells[2].strip()
        horse_code = None
        m = re.search(r'\(([A-Z]\d+)\)', horse_name)
        if m:
            horse_code = m.group(1)
            horse_name = re.sub(r'\s*\([A-Z]\d+\)', '', horse_name).strip()
        
        jockey = cells[3].strip() if len(cells) > 3 else None
        trainer = cells[4].strip() if len(cells) > 4 else None
        
        weight = None
        if len(cells) > 5 and cells[5].isdigit():
            weight = int(cells[5])
        
        body_weight = None
        if len(cells) > 6 and cells[6].isdigit():
            body_weight = int(cells[6])
        
        draw = None
        if len(cells) > 7 and cells[7].isdigit():
            draw = int(cells[7])
        
        # Running position
        running_pos = cells[9].strip() if len(cells) > 9 else None
        
        finish_time = cells[10].strip() if len(cells) > 10 else None
        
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
            "running_position": running_pos,
            "finish_time": finish_time,
            "win_odds": win_odds,
        })
    
    return entries


# ── Main ──
print(f"\n{'='*60}")
print(f"盲测预测 — {DATE} {COURSE}（仅用赛前可得数据）")
print(f"{'='*60}\n")

all_predictions = []
all_results = {}

for rn in range(1, 12):
    cache_path = RESULTS_DIR / f"{DATE}_{COURSE}_R{rn}.html"
    if not cache_path.exists():
        continue
    
    html = cache_path.read_text("utf-8", errors="ignore")
    
    # Parse race info
    info = parse_race_info_from_results(html)
    if not info or "distance" not in info:
        continue
    
    # Parse entries
    entries_data = parse_entries_from_results(html)
    if not entries_data:
        continue
    
    # Parse actual results  
    actual = parse_results_html(html)
    all_results[rn] = actual
    
    # Enrich with tianxi data
    enriched = 0
    horse_entries = []
    for e in entries_data:
        hist = lookup_horse_history(e["horse_name"])
        
        he = HorseEntry(
            horse_no=e["horse_no"],
            horse_name=e["horse_name"],
            horse_code=e.get("horse_code"),
            jockey=e.get("jockey"),
            trainer=e.get("trainer"),
            weight=e.get("weight"),
            body_weight=e.get("body_weight"),
            body_weight_change=hist.get("body_weight_change"),
            draw=e.get("draw"),
            win_odds=e.get("win_odds"),
            rating=hist.get("rating"),
            recent_runs=hist.get("recent_runs", []),
            running_style=hist.get("running_style"),
        )
        if hist:
            enriched += 1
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
    
    # Analyze (blind - no result data used)
    try:
        analysis = analyze_race(race)
    except Exception as e:
        print(f"R{rn}: 分析异常 {e}")
        continue
    
    # Top 4 prediction
    sorted_horses = sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
    top4 = sorted_horses[:4]
    
    # Actual winner
    winner = actual[0] if actual else {"horse_name": "?", "horse_no": 0}
    
    winner_in_top4 = any(h.horse_no == winner["horse_no"] for h in top4)
    winner_is_first = top4[0].horse_no == winner["horse_no"]
    
    pred_entry = {
        "race_no": rn,
        "class": info.get("class_level", "?"),
        "distance": info.get("distance"),
        "going": info.get("going", "?"),
        "entries": len(entries_data),
        "enriched": enriched,
        "top4": [
            {"no": h.horse_no, "name": h.horse_name, "score": round(h.win_score, 1)}
            for h in top4
        ],
        "actual_winner_no": winner["horse_no"],
        "actual_winner_name": winner["horse_name"],
        "winner_in_top4": winner_in_top4,
        "winner_is_first": winner_is_first,
        "missing_fields": analysis.missing_fields,
    }
    all_predictions.append(pred_entry)
    
    # Print per-race
    tag = "WIN" if winner_is_first else ("TOP4" if winner_in_top4 else "MISS")
    print(f"R{rn} {info.get('class_level')}班 {info.get('distance')}m {info.get('going')} | {enriched}/{len(entries_data)}匹有天喜数据")
    print(f"  预测前四: " + " → ".join(f"{h.horse_no}号 {h.horse_name}({h.win_score:.0f})" for h in top4))
    print(f"  实际冠军: {winner['horse_no']}号 {winner['horse_name']} {tag}")
    if analysis.missing_fields:
        missing_short = [f for f in analysis.missing_fields[:4]]
        print(f"  缺数据: {', '.join(missing_short)}")
    print()


# ── Summary ──
total = len(all_predictions)
won = sum(1 for p in all_predictions if p["winner_is_first"])
placed = sum(1 for p in all_predictions if p["winner_in_top4"])
print(f"{'='*60}")
print(f"盲测汇总: {won}/{total} 首选命中, {placed}/{total} 冠军在Top4")
print(f"天喜数据覆盖率: {sum(p['enriched'] for p in all_predictions)}/{sum(p['entries'] for p in all_predictions)} 匹")

# Show per-race details table
print(f"\n{'场次':<5} {'预测冠军':<20} {'实际冠军':<20} {'结果'}")
for p in all_predictions:
    pred_champ = f"{p['top4'][0]['no']}号 {p['top4'][0]['name']}"
    actual_champ = f"{p['actual_winner_no']}号 {p['actual_winner_name']}"
    tag = "WIN" if p["winner_is_first"] else ("TOP4" if p["winner_in_top4"] else "MISS")
    print(f"R{p['race_no']:<4} {pred_champ:<20} {actual_champ:<20} {tag}")

print(f"\n注意: 缺 barrier_trials/trackwork/vet_record/equipment_change 等字段，预测质量受限。")