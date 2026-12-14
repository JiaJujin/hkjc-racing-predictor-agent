"""权重调优 v2: 两阶段 — 先录特征向量，再离线搜权。
Phase 1: 跑一次全量，记录每匹马哪些规则触发了 → features.json
Phase 2: 纯数学计算，10000 次迭代几秒完成
"""
from __future__ import annotations

import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.models import HorseEntry, Race

# ── 特征定义 ──
# 每个特征是 (函数, 参数值列表) — 参数为空表示 bool 特征
# draw_adj 是连续值，用两个特征：正部分和负部分

FEATURE_NAMES = [
    "draw_pos",          # draw adjustment (positive part)
    "draw_neg",          # draw adjustment (negative part, stored as positive value)
    "weight_light",      # weight ≤ 120
    "weight_heavy",      # weight ≥ 132
    "jockey_sig",        # elite jockey at signature distance
    "combo_good",        # combo win rate ≥ 25%
    "combo_ok",          # combo place rate ≥ 40%
    "jockey_course",     # jockey course rate ≥ 20%
    "jockey_hot",        # jockey recent win rate ≥ 25%
    "trainer_hot",       # trainer recent win rate ≥ 20%
    "recent_3plus",      # ≥3 good recent runs
    "recent_2",          # =2 good recent runs
    "recent_bad",        # <2 good recent runs
    "course_dist_match", # positive course+distance record
    "dist_switch_good",  # 回师合适路程
    "dist_switch_bad",   # 路程疑问
    "class_down",        # 降班
    "class_up",          # 升班
    "incidents_excuse",  # 上仗有可原谅因素
    "equip_big",         # 3+ equipment changes
    "equip_med",         # 2 equipment changes
    "equip_small",       # 1 equipment change
    "trial_great",       # trackwork score ≥ 4
    "trial_ok",          # trackwork score ≥ 2
    "trial_has",         # has barrier trials
    "trackwork",         # has trackwork notes
    "vet_bad",           # has vet record
]


def _safe_int(val: str) -> int | None:
    if not val or val.strip() in ("", "---", "-"):
        return None
    try:
        return int(val)
    except ValueError:
        return None


def extract_features(race: Race, horse: HorseEntry) -> dict:
    """Extract binary/continuous features for one horse."""
    from src.hkjc_agent import scoring as _scoring
    from src.hkjc_agent.history_analyzer import lookup_combo, lookup_jockey_course

    f = {name: 0 for name in FEATURE_NAMES}

    # Draw
    if horse.draw is not None:
        draw_adj = _scoring._draw_adjustment(race, horse)
        if draw_adj > 0:
            f["draw_pos"] = draw_adj
        elif draw_adj < 0:
            f["draw_neg"] = abs(draw_adj)

    # Weight
    if horse.weight is not None:
        if horse.weight <= 120:
            f["weight_light"] = 1
        elif horse.weight >= 132:
            f["weight_heavy"] = 1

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
                    f["jockey_sig"] = 1
                    break

    # Jockey/trainer combo
    if horse.jockey and horse.trainer:
        combo = lookup_combo(horse.jockey, horse.trainer)
        if combo and combo.get("races", 0) >= 3:
            wr = combo["win_rate"]
            pr = combo["place_rate"]
            if wr >= 0.25:
                f["combo_good"] = 1
            elif pr >= 0.4:
                f["combo_ok"] = 1
        jc_rate = lookup_jockey_course(horse.jockey, race.venue, race.distance)
        if jc_rate is not None and jc_rate >= 0.2:
            f["jockey_course"] = 1

    jr = getattr(horse, '_jockey_win_rate', 0) or 0
    if jr >= 0.25:
        f["jockey_hot"] = 1

    tr = getattr(horse, '_trainer_win_rate', 0) or 0
    if tr >= 0.2:
        f["trainer_hot"] = 1

    # Recent runs
    GOOD = {"1", "2", "3", "4"}
    recent_good = sum(1 for run in horse.recent_runs[:6] if str(run) in GOOD)
    if recent_good >= 3:
        f["recent_3plus"] = 1
    elif recent_good == 2:
        f["recent_2"] = 1
    elif horse.recent_runs:
        f["recent_bad"] = 1

    # Course/distance
    if _scoring._has_positive_course_distance_record(horse.course_distance_record):
        f["course_dist_match"] = 1

    if horse.distance_change:
        if "回" in horse.distance_change or "合适" in horse.distance_change:
            f["dist_switch_good"] = 1
        elif "增程疑问" in horse.distance_change or "路程疑问" in horse.distance_change:
            f["dist_switch_bad"] = 1

    # Class change
    if horse.class_change:
        if "降班" in horse.class_change:
            f["class_down"] = 1
        elif "升班" in horse.class_change:
            f["class_up"] = 1

    # Incidents
    INCIDENT_KEYWORDS = ("受阻", "无位", "外叠", "慢闸", "抢口", "碰撞")
    incidents = " ".join(horse.last_race_incidents)
    if any(keyword in incidents for keyword in INCIDENT_KEYWORDS):
        f["incidents_excuse"] = 1

    # Equipment
    if horse.equipment_change:
        equip_count = _scoring._count_equipment_changes(horse.equipment_change)
        if equip_count >= 3:
            f["equip_big"] = 1
        elif equip_count == 2:
            f["equip_med"] = 1
        else:
            f["equip_small"] = 1

    # Trials/trackwork
    tw_score = getattr(horse, '_trackwork_score', 0)
    if tw_score >= 4:
        f["trial_great"] = 1
    elif tw_score >= 2:
        f["trial_ok"] = 1

    if horse.barrier_trials:
        f["trial_has"] = 1

    if horse.trackwork:
        f["trackwork"] = 1

    # Vet
    if horse.vet_record:
        f["vet_bad"] = 1

    return f


def phase1_extract():
    """Extract feature vectors for all races."""
    print("Phase 1: Extracting feature vectors...")
    tianxi_dir = Path("data/tianxi_raw")
    review_dir = Path("data/reviews")

    # Load reviews
    rmap: dict[tuple, list] = defaultdict(list)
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

    # Default weights for reference
    DEFAULT_WEIGHTS = {
        "draw_pos": 1.0, "draw_neg": 1.0,
        "weight_light": 4, "weight_heavy": -4,
        "jockey_sig": 3,
        "combo_good": 6, "combo_ok": 3,
        "jockey_course": 4,
        "jockey_hot": 2, "trainer_hot": 2,
        "recent_3plus": 10, "recent_2": 6, "recent_bad": -5,
        "course_dist_match": 11,
        "dist_switch_good": 8, "dist_switch_bad": -8,
        "class_down": 8, "class_up": -6,
        "incidents_excuse": 5,
        "equip_big": 10, "equip_med": 6, "equip_small": 3,
        "trial_great": 4, "trial_ok": 3, "trial_has": 4,
        "trackwork": 3,
        "vet_bad": -10,
    }

    all_races = []
    csv_files = sorted(tianxi_dir.glob("results_*.csv"))
    total = 0

    for i, csv_path in enumerate(csv_files):
        races: dict[int, dict] = {}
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
                        "going": row["going"], "race_name": row.get("race_name", ""),
                        "horses": [],
                    }
                races[rno]["horses"].append(row)

        for race_data in races.values():
            date = race_data["date"]
            rno = race_data["race_no"]
            review_entries = rmap.get((date, rno))

            # Build review lookup dict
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
                    horse_no=hno,
                    horse_name=h.get("horse_name", ""),
                    draw=draw, weight=weight,
                    jockey=h.get("jockey", ""),
                    trainer=h.get("trainer", ""),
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

            VENUE_MAP = {"沙田": "沙田", "跑马地": "跑马地"}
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

            # Actual winner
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

            # Extract features per horse
            horse_features = []
            for entry in entries:
                feats = extract_features(race, entry)
                horse_features.append({
                    "horse_no": entry.horse_no,
                    "horse_name": entry.horse_name,
                    "features": feats,
                })

            all_races.append({
                "date": date, "race_no": rno, "venue": venue,
                "horses": horse_features,
                "winner": actual,
            })
            total += 1

        if (i + 1) % 50 == 0:
            print(f"  {i+1}/{len(csv_files)} files, {total} races...")

    # Compute baseline with default weights
    def score_horse(feats, weights):
        s = 45
        for name, w in weights.items():
            if name in ("draw_pos", "draw_neg"):
                s += feats[name] * w
            else:
                s += feats[name] * w
        return s

    baseline_hits = 0
    for race_data in all_races:
        winner = race_data["winner"]
        if not winner:
            continue
        best_horse = max(race_data["horses"], key=lambda h: score_horse(h["features"], DEFAULT_WEIGHTS))
        if best_horse["horse_no"] == winner:
            baseline_hits += 1

    baseline_rate = baseline_hits / len(all_races) if all_races else 0
    print(f"\nTotal races: {len(all_races)}")
    print(f"Baseline win rate (default weights): {baseline_rate:.4f} ({baseline_rate*100:.1f}%)")

    # Save
    with open("data/features.json", "w", encoding="utf-8") as f:
        json.dump({
            "feature_names": FEATURE_NAMES,
            "default_weights": DEFAULT_WEIGHTS,
            "baseline_rate": baseline_rate,
            "races": all_races,
        }, f, ensure_ascii=False)
    print(f"Saved → data/features.json ({len(all_races)} races)")


def phase2_search():
    """Fast weight search using pre-extracted features."""
    print("Phase 2: Weight search...")
    with open("data/features.json", encoding="utf-8") as f:
        data = json.load(f)

    feature_names = data["feature_names"]
    default_weights = data["default_weights"]
    baseline_rate = data["baseline_rate"]
    all_races = data["races"]

    def score_horse(feats, weights):
        s = 45.0
        for name in feature_names:
            w = weights[name]
            if name in ("draw_pos", "draw_neg"):
                s += feats[name] * w
            else:
                s += feats[name] * w
        return s

    def eval_weights(weights):
        hits = 0
        total = 0
        for race_data in all_races:
            winner = race_data["winner"]
            if not winner:
                continue
            best = max(race_data["horses"], key=lambda h: score_horse(h["features"], weights))
            if best["horse_no"] == winner:
                hits += 1
            total += 1
        return hits / total if total > 0 else 0

    print(f"Baseline: {baseline_rate:.4f} ({baseline_rate*100:.1f}%)")
    print(f"Searching...\n")

    best_weights = dict(default_weights)
    best_score = baseline_rate

    # Define search ranges as multipliers of default
    # Key params and their search range multipliers
    search_space = {
        "recent_3plus": (0.3, 2.5),
        "recent_2": (0.3, 2.5),
        "recent_bad": (0.3, 2.5),
        "course_dist_match": (0.3, 2.5),
        "dist_switch_good": (0.3, 2.5),
        "dist_switch_bad": (0.3, 2.5),
        "class_down": (0.3, 2.5),
        "class_up": (0.3, 2.5),
        "combo_good": (0.3, 2.5),
        "combo_ok": (0.3, 2.5),
        "jockey_course": (0.3, 2.5),
        "jockey_sig": (0.3, 2.5),
        "weight_light": (0.3, 2.5),
        "weight_heavy": (0.3, 2.5),
        "draw_pos": (0.3, 2.5),
        "draw_neg": (0.3, 2.5),
        "incidents_excuse": (0.3, 2.5),
        "equip_big": (0.3, 2.5),
        "equip_med": (0.3, 2.5),
    }

    N_ITER = 500
    for i in range(N_ITER):
        weights = {}
        for name, (low, high) in search_space.items():
            weights[name] = default_weights[name] * random.uniform(low, high)
        # Fill in non-searched params with defaults
        for name in feature_names:
            if name not in weights:
                weights[name] = default_weights[name]

        score = eval_weights(weights)
        if score > best_score:
            best_score = score
            best_weights = dict(weights)
            improvement = (score - baseline_rate) * 100
            print(f"  Iter {i+1}: {score:.4f} ({score*100:.1f}%) ★ +{improvement:.1f}pp")

        if (i + 1) % 100 == 0:
            print(f"  ... {i+1}/{N_ITER}, best: {best_score:.4f}")

    print(f"\n{'='*60}")
    print(f"Best win rate: {best_score:.4f} ({best_score*100:.1f}%)")
    print(f"Improvement vs baseline: +{(best_score - baseline_rate)*100:.1f}pp")
    print(f"\nBest weights (changed from default marked with *):")
    for name in feature_names:
        dv = default_weights[name]
        bv = best_weights[name]
        marker = " ★" if abs(bv - dv) > 0.01 else ""
        print(f"  {name:<20}: {bv:>7.2f} (default: {dv:>7.2f}){marker}")

    with open("data/best_weights.json", "w", encoding="utf-8") as f:
        json.dump({
            "baseline": baseline_rate,
            "best": best_score,
            "improvement_pp": (best_score - baseline_rate) * 100,
            "weights": best_weights,
        }, f, indent=2, ensure_ascii=False)
    print(f"\nSaved → data/best_weights.json")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "search":
        phase2_search()
    else:
        phase1_extract()