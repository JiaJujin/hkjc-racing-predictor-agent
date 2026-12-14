"""回测新改动: pace + trainer course + refined combo.
对比: 原版权重胜率 19.7% vs 新改动后胜率。
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.models import HorseEntry, Race
from src.hkjc_agent import scoring as _scoring
from src.hkjc_agent.running_style import load_running_style_db

RUNNING_DB = load_running_style_db()
print(f"跑法数据库: {len(RUNNING_DB)} 匹")


def _safe_int(val: str) -> int | None:
    if not val or val.strip() in ("", "---", "-"):
        return None
    try:
        return int(val)
    except ValueError:
        return None


def main():
    tianxi_dir = Path("data/tianxi_raw")
    review_dir = Path("data/reviews")

    # Load reviews for enrichment
    rmap = defaultdict(list)
    for rf in review_dir.glob("*.json"):
        try:
            data = json.loads(rf.read_text(encoding="utf-8"))
        except Exception:
            continue
        race = data.get("race", {})
        date = race.get("race_date", "")
        rno = race.get("race_no", 0)
        if date and rno:
            key = (date, rno)
            existing = rmap.get(key)
            if not existing or data.get("saved_at", "") > existing[0].get("_saved", ""):
                entries = race.get("entries", [])
                for e in entries:
                    e["_saved"] = data.get("saved_at", "")
                rmap[key] = entries

    VENUE_MAP = {"沙田": "沙田", "跑馬地": "跑马地"}

    hits = 0
    top3 = 0
    top4 = 0
    total = 0
    st_hits = 0
    st_total = 0
    hv_hits = 0
    hv_total = 0
    pace_affected = 0
    trainer_course_used = 0
    combo_mid_used = 0

    csv_files = sorted(tianxi_dir.glob("results_*.csv"))

    for csv_path in csv_files:
        races = {}
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rno = _safe_int(row.get("race_no", ""))
                if rno is None:
                    continue
                if rno not in races:
                    dist = _safe_int(row.get("distance_m", ""))
                    if dist is None:
                        continue
                    races[rno] = {
                        "date": row["date"], "race_no": rno,
                        "venue": row["venue"],
                        "surface": row.get("course", row.get("going", "草地")),
                        "distance": dist, "class_level": row["race_class"],
                        "going": row["going"], "horses": [],
                    }
                races[rno]["horses"].append(row)

        for race_data in races.values():
            date = race_data["date"]
            rno = race_data["race_no"]
            review_entries = rmap.get((date, rno))
            rv_lookup = {}
            if review_entries:
                for e in review_entries:
                    rv_lookup[e.get("horse_no", 0)] = e

            entries = []
            for h in race_data["horses"]:
                hno = _safe_int(h.get("horse_no", "")) or 0
                rv = rv_lookup.get(hno, {})
                draw = _safe_int(h.get("draw", ""))
                weight = None
                ws = h.get("actual_wt_lbs", "")
                if ws and ws.strip() not in ("", "---", "-"):
                    try:
                        weight = int(float(ws))
                    except ValueError:
                        pass

                # Fill running style from DB
                name = h.get("horse_name", "")
                style_db = RUNNING_DB.get(name)
                rstyle = style_db["primary_style"] if style_db else None

                entries.append(HorseEntry(
                    horse_no=hno, horse_name=name,
                    draw=draw, weight=weight,
                    jockey=h.get("jockey", ""), trainer=h.get("trainer", ""),
                    recent_runs=rv.get("recent_runs", []),
                    equipment_change=rv.get("equipment_change"),
                    barrier_trials=rv.get("barrier_trials"),
                    trackwork=rv.get("trackwork"),
                    vet_record=rv.get("vet_record"),
                    course_distance_record=rv.get("course_distance_record"),
                    distance_change=rv.get("distance_change"),
                    class_change=rv.get("class_change"),
                    last_race_incidents=rv.get("last_race_incidents", []),
                    running_style=rstyle,
                ))

            venue = VENUE_MAP.get(race_data["venue"], race_data["venue"])
            surface = "草地"
            if "全天候" in race_data["surface"] or "AWT" in race_data["surface"] or "泥地" in race_data["surface"]:
                surface = "泥地"

            race = Race(
                race_date=date, race_no=rno, venue=venue,
                surface=surface, distance=race_data["distance"],
                class_level=race_data["class_level"],
                going=race_data.get("going", "好地"),
                rail_position="", race_name=race_data.get("race_name", ""),
                entries=entries,
            )

            results = []
            for h in entries:
                try:
                    analysis = _scoring.analyze_horse(race, h, all_entries=entries, slim=False)
                    results.append(analysis)
                    # Track usage
                    if any("步速" in t for t in analysis.positive_tags + analysis.risk_tags):
                        pace_affected += 1
                    if "马房擅此程" in analysis.positive_tags:
                        trainer_course_used += 1
                    if "骑练合作多" in analysis.positive_tags:
                        combo_mid_used += 1
                except Exception:
                    continue

            if not results:
                continue
            results.sort(key=lambda a: a.win_score, reverse=True)
            first = results[0]

            actual = None
            for h in race_data["horses"]:
                ps = h.get("place", "")
                if ps and ps.strip() not in ("", "---", "-"):
                    try:
                        if int(ps) == 1:
                            actual = _safe_int(h.get("horse_no", ""))
                            break
                    except ValueError:
                        pass

            total += 1
            if actual and first.horse_no == actual:
                hits += 1
            if actual and any(a.horse_no == actual for a in results[:3]):
                top3 += 1
            if actual and any(a.horse_no == actual for a in results[:4]):
                top4 += 1
            if venue == "沙田":
                st_total += 1
                if actual and first.horse_no == actual:
                    st_hits += 1
            elif venue == "跑马地":
                hv_total += 1
                if actual and first.horse_no == actual:
                    hv_hits += 1

    rate = hits / total if total > 0 else 0
    print(f"\n=== 回测结果 ({total} 场) ===")
    print(f"首选夺冠: {rate*100:.1f}%")
    print(f"入三甲:   {top3/total*100:.1f}%")
    print(f"入前四:   {top4/total*100:.1f}%")
    if st_total:
        print(f"沙田 ({st_total}场): {st_hits/st_total*100:.1f}%")
    if hv_total:
        print(f"跑马地 ({hv_total}场): {hv_hits/hv_total*100:.1f}%")

    print(f"\n=== 新功能使用频率 ===")
    print(f"步速标签触发: {pace_affected} 次")
    print(f"马房擅此程触发: {trainer_course_used} 次")
    print(f"骑练合作多触发: {combo_mid_used} 次")

    print(f"\n对比基准: 调优权重 baseline = 19.7%")
    print(f"变化: {rate*100 - 19.7:+.1f}pp")


if __name__ == "__main__":
    main()