"""验证最优权重在真实 analyze_horse 上的效果。
Monkey-patches scoring.py 的权重，跑全量 v6 对比。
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

# Load best weights from Phase 2
with open("data/best_weights.json", encoding="utf-8") as f:
    bw_data = json.load(f)
BEST_WEIGHTS = bw_data["weights"]
BASELINE = bw_data["baseline"]
BEST = bw_data["best"]

print(f"Loaded best weights: baseline={BASELINE:.4f}, best={BEST:.4f}")


def _safe_int(val: str) -> int | None:
    if not val or val.strip() in ("", "---", "-"):
        return None
    try:
        return int(val)
    except ValueError:
        return None


# Store original
_original_analyze_horse = _scoring.analyze_horse


def tuned_analyze_horse(race, horse, weights=None, all_entries=None, slim=False):
    """Re-implement with best weights applied as multipliers to base values."""
    w = BEST_WEIGHTS
    score = 45.0
    place_score = 45.0
    value_score = 45.0
    risk_score = 25.0
    positive_tags = []
    risk_tags = []

    # Draw: w["draw_pos"] and w["draw_neg"] are multipliers on draw adjustment
    if horse.draw is not None:
        draw_adj = _scoring._draw_adjustment(race, horse)
        if draw_adj > 0:
            adj = draw_adj * w["draw_pos"]
        else:
            adj = draw_adj * w["draw_neg"]
        score += adj
        place_score += adj * 0.8
        if adj > 0:
            positive_tags.append("档位配合跑法")
        elif adj < 0:
            risk_score += abs(adj)
            risk_tags.append("档位有隐患")

    # Weight: w["weight_light"] and w["weight_heavy"] are absolute values (replacing defaults)
    if horse.weight is not None:
        if horse.weight <= 120:
            score += w["weight_light"]
            place_score += w["weight_light"]
            positive_tags.append("负磅有利")
        elif horse.weight >= 132:
            score += w["weight_heavy"]
            risk_score += abs(w["weight_heavy"])
            risk_tags.append("负磅偏重")

    # Jockey signature
    if horse.jockey and horse.jockey in _scoring.JOCKEY_SIGNATURE:
        for sig_venue, sig_dist_min, sig_dist_max in _scoring.JOCKEY_SIGNATURE[horse.jockey]:
            if race.venue == sig_venue:
                dist_match = True
                if sig_dist_min and race.distance < sig_dist_min:
                    dist_match = False
                if sig_dist_max and race.distance > sig_dist_max:
                    dist_match = False
                if dist_match:
                    score += w["jockey_sig"]
                    value_score += 2
                    positive_tags.append("骑师强配")
                    break

    from src.hkjc_agent.history_analyzer import lookup_combo, lookup_jockey_course

    if horse.jockey and horse.trainer:
        combo = lookup_combo(horse.jockey, horse.trainer)
        if combo and combo.get("races", 0) >= 3:
            wr_rate = combo["win_rate"]
            pr_rate = combo["place_rate"]
            if wr_rate >= 0.25:
                score += w["combo_good"]
                value_score += 3
                positive_tags.append("骑练组合佳")
            elif pr_rate >= 0.4:
                score += w["combo_ok"]
                positive_tags.append("骑练组合稳")
        jc_rate = lookup_jockey_course(horse.jockey, race.venue, race.distance)
        if jc_rate is not None and jc_rate >= 0.2:
            score += w["jockey_course"]
            positive_tags.append("骑师擅此程")

    jr = getattr(horse, '_jockey_win_rate', 0) or 0
    if jr >= 0.25:
        score += w["jockey_hot"]
        positive_tags.append("骑师当旺")

    tr = getattr(horse, '_trainer_win_rate', 0) or 0
    if tr >= 0.2:
        score += w["trainer_hot"]
        positive_tags.append("马房当旺")

    if slim:
        return _scoring.HorseAnalysis(
            horse_no=horse.horse_no, horse_name=horse.horse_name,
            win_score=max(0, min(100, round(score))),
            place_score=max(0, min(100, round(place_score))),
            value_score=max(0, min(100, round(value_score))),
            risk_score=max(0, min(100, round(risk_score))),
            positive_tags=positive_tags[:6], risk_tags=risk_tags[:5],
            short_reason="",
        )

    # Full mode additional
    GOOD = {"1", "2", "3", "4"}
    recent_good = sum(1 for run in horse.recent_runs[:6] if str(run) in GOOD)
    if recent_good >= 3:
        score += w["recent_3plus"]
        place_score += w["recent_3plus"] * 1.2
        positive_tags.append("近况稳定")
    elif recent_good == 2:
        score += w["recent_2"]
        place_score += w["recent_2"] * 1.2
        positive_tags.append("近绩有根基")
    elif horse.recent_runs:
        score += w["recent_bad"]
        risk_score += abs(w["recent_bad"])
        risk_tags.append("近绩未算硬净")

    if _scoring._has_positive_course_distance_record(horse.course_distance_record):
        score += w["course_dist_match"]
        place_score += w["course_dist_match"] * 0.9
        positive_tags.append("同场同程有根据")

    if horse.distance_change:
        if "回" in horse.distance_change or "合适" in horse.distance_change:
            score += w["dist_switch_good"]
            positive_tags.append("回师合适路程")
        elif "增程疑问" in horse.distance_change or "路程疑问" in horse.distance_change:
            score += w["dist_switch_bad"]
            risk_score += abs(w["dist_switch_bad"])
            risk_tags.append("路程疑问")

    if horse.class_change:
        if "降班" in horse.class_change:
            score += w["class_down"]
            value_score += w["class_down"] * 0.8
            positive_tags.append("降班反弹")
        elif "升班" in horse.class_change:
            score += w["class_up"]
            risk_score += abs(w["class_up"])
            risk_tags.append("升班压力")

    INCIDENT_KEYWORDS = ("受阻", "无位", "外叠", "慢闸", "抢口", "碰撞")
    incidents = " ".join(horse.last_race_incidents)
    if any(keyword in incidents for keyword in INCIDENT_KEYWORDS):
        score += w["incidents_excuse"]
        value_score += w["incidents_excuse"] * 0.7
        positive_tags.append("上仗有可原谅因素")

    tw_score_val = getattr(horse, '_trackwork_score', 0)
    if tw_score_val >= 4:
        score += w["trial_great"]
        positive_tags.append("试闸出色")
    elif tw_score_val >= 2:
        score += w["trial_ok"]
        positive_tags.append("试闸有表现")

    if horse.equipment_change:
        equip_count = _scoring._count_equipment_changes(horse.equipment_change)
        if equip_count >= 3:
            score += w["equip_big"]
            value_score += w["equip_big"] * 0.8
            positive_tags.append("配备大改可留意")
            if "近绩未算硬净" in risk_tags:
                risk_tags.remove("近绩未算硬净")
                score += 3
                risk_score -= 4
        elif equip_count == 2:
            score += w["equip_med"]
            value_score += w["equip_med"] * 0.7
            positive_tags.append("配备变化可留意")
        else:
            score += w["equip_small"]
            value_score += w["equip_small"] * 0.7
            positive_tags.append("配备变化可留意")

    if horse.barrier_trials:
        score += w["trial_has"]
        place_score += w["trial_has"] * 0.8
        positive_tags.append("试闸支持")

    if horse.trackwork:
        score += w["trackwork"]
        positive_tags.append("晨操有支持")

    if horse.vet_record:
        risk_score += abs(w["vet_bad"])
        risk_tags.append("有兽医或伤患记录")

    return _scoring.HorseAnalysis(
        horse_no=horse.horse_no, horse_name=horse.horse_name,
        win_score=max(0, min(100, round(score))),
        place_score=max(0, min(100, round(place_score))),
        value_score=max(0, min(100, round(value_score))),
        risk_score=max(0, min(100, round(risk_score))),
        positive_tags=positive_tags[:6], risk_tags=risk_tags[:5],
        short_reason="",
    )


def main():
    # Apply tuned function
    _scoring.analyze_horse = tuned_analyze_horse

    tianxi_dir = Path("data/tianxi_raw")
    review_dir = Path("data/reviews")

    # Load reviews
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
    top3_hits = 0
    top4_hits = 0
    total = 0
    st_hits = 0
    st_total = 0
    hv_hits = 0
    hv_total = 0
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
                entries.append(HorseEntry(
                    horse_no=hno, horse_name=h.get("horse_name", ""),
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
                    analysis = _scoring.analyze_horse(race, h, slim=False)
                    results.append(analysis)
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
                top3_hits += 1
            if actual and any(a.horse_no == actual for a in results[:4]):
                top4_hits += 1
            if venue == "沙田":
                st_total += 1
                if actual and first.horse_no == actual:
                    st_hits += 1
            elif venue == "跑马地":
                hv_total += 1
                if actual and first.horse_no == actual:
                    hv_hits += 1

    rate = hits / total if total > 0 else 0
    print(f"\nTotal races: {total}")
    print(f"TUNED win rate: {rate:.4f} ({rate*100:.1f}%)")
    print(f"TUNED top-3 rate: {top3_hits/total*100:.1f}%")
    print(f"TUNED top-4 rate: {top4_hits/total*100:.1f}%")
    if st_total:
        print(f"Sha Tin ({st_total}): {st_hits/st_total*100:.1f}%")
    if hv_total:
        print(f"Happy Valley ({hv_total}): {hv_hits/hv_total*100:.1f}%")
    print(f"\nBaseline Full was 18.3% / top3 38.5% / top4 45.8%")
    print(f"Improvement: +{(rate - 0.183)*100:.1f}pp win, +{(top3_hits/total - 0.385)*100:.1f}pp top3")

    # Restore
    _scoring.analyze_horse = _original_analyze_horse


if __name__ == "__main__":
    main()