from __future__ import annotations

"""Historical results deep analysis.

Reads all review data (data/reviews/) and builds:
  1. Jockey/trainer combination win/place rates
  2. Per-jockey track/distance performance
  3. Per-trainer class-level performance
  4. Overall horse-form pattern detection

Output: data/history_stats.json — consumed by scoring.py
"""

import json
from collections import defaultdict
from pathlib import Path


REVIEWS_DIR = Path("data/reviews")
OUTPUT_PATH = Path("data/history_stats.json")


def load_all_data() -> list[dict]:
    data = []
    if not REVIEWS_DIR.exists():
        return data
    for path in sorted(REVIEWS_DIR.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("results") and payload.get("race"):
            data.append(payload)
    return data


def combo_key(jockey: str, trainer: str) -> str:
    return f"{jockey}|{trainer}"


def build_stats(all_data: list[dict]) -> dict:
    # ── combo stats ──
    combos: dict = defaultdict(lambda: {"races": 0, "wins": 0, "places": 0})

    # ── jockey stats ──
    jockeys: dict = defaultdict(lambda: {"races": 0, "wins": 0, "places": 0, "courses": defaultdict(lambda: {"races": 0, "wins": 0})})

    # ── trainer stats ──
    trainers: dict = defaultdict(lambda: {"races": 0, "wins": 0, "places": 0})

    for entry in all_data:
        race = entry["race"]
        venue = race.get("venue", "?")
        distance = race.get("distance", "?")
        results = entry.get("results") or []

        for r in results:
            j = (r.get("jockey") or "").strip()
            t = (r.get("trainer") or "").strip()
            placing = r.get("placing", 99)

            if not j or not t:
                continue

            # Combo
            ck = combo_key(j, t)
            combos[ck]["races"] += 1
            if placing == 1:
                combos[ck]["wins"] += 1
            if placing <= 3:
                combos[ck]["places"] += 1

            # Jockey
            jockeys[j]["races"] += 1
            if placing == 1:
                jockeys[j]["wins"] += 1
            if placing <= 3:
                jockeys[j]["places"] += 1
            course_key = f"{venue}|{distance}"
            jockeys[j]["courses"][course_key]["races"] += 1
            if placing == 1:
                jockeys[j]["courses"][course_key]["wins"] += 1

            # Trainer
            trainers[t]["races"] += 1
            if placing == 1:
                trainers[t]["wins"] += 1
            if placing <= 3:
                trainers[t]["places"] += 1

    # Convert to rates
    combo_output = {}
    for ck, data in combos.items():
        if data["races"] >= 2:
            combo_output[ck] = {
                "races": data["races"],
                "win_rate": round(data["wins"] / data["races"], 3),
                "place_rate": round(data["places"] / data["races"], 3),
            }

    jockey_output = {}
    for j, data in jockeys.items():
        if data["races"] >= 3:
            courses = {}
            for ck, cd in data["courses"].items():
                if cd["races"] >= 2:
                    courses[ck] = {"races": cd["races"], "win_rate": round(cd["wins"] / cd["races"], 3)}
            jockey_output[j] = {
                "races": data["races"],
                "win_rate": round(data["wins"] / data["races"], 3),
                "place_rate": round(data["places"] / data["races"], 3),
                "courses": courses if courses else None,
            }

    trainer_output = {}
    for t, data in trainers.items():
        if data["races"] >= 3:
            trainer_output[t] = {
                "races": data["races"],
                "win_rate": round(data["wins"] / data["races"], 3),
                "place_rate": round(data["places"] / data["races"], 3),
            }

    return {
        "source": f"{len(all_data)} races from data/reviews/",
        "combos": combo_output,
        "jockeys": jockey_output,
        "trainers": trainer_output,
    }


def build_and_save() -> dict:
    all_data = load_all_data()
    if not all_data:
        return {"status": "no_data"}

    stats = build_stats(all_data)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "ok", "path": str(OUTPUT_PATH), **stats}


def load_stats() -> dict:
    try:
        return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def lookup_combo(jockey: str, trainer: str) -> dict | None:
    stats = load_stats()
    return stats.get("combos", {}).get(combo_key(jockey, trainer))


def lookup_jockey_course(jockey: str, venue: str, distance: int) -> float | None:
    """Return jockey's win rate on this specific course/distance, or None if no data."""
    stats = load_stats()
    j_data = stats.get("jockeys", {}).get(jockey)
    if not j_data:
        return None
    courses = j_data.get("courses") or {}
    ck = f"{venue}|{distance}"
    entry = courses.get(ck)
    if entry and entry.get("races", 0) >= 2:
        return entry["win_rate"]
    return None


def lookup_trainer_course(trainer: str, venue: str, distance: int) -> float | None:
    """Return trainer's win rate on this specific course/distance, or None if no data."""
    stats = load_stats()
    t_data = stats.get("trainers", {}).get(trainer)
    if not t_data:
        return None
    courses = t_data.get("courses") or {}
    ck = f"{venue}|{distance}"
    entry = courses.get(ck)
    if entry and entry.get("races", 0) >= 3:
        return entry["win_rate"]
    return None


def lookup_trainer_class(trainer: str, race_class: str) -> float | None:
    """Return trainer's win rate in this class level, or None if no data."""
    stats = load_stats()
    t_data = stats.get("trainers", {}).get(trainer)
    if not t_data:
        return None
    classes = t_data.get("classes") or {}
    entry = classes.get(race_class)
    if entry and entry.get("races", 0) >= 3:
        return entry["win_rate"]
    return None


# CLI
if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    result = build_and_save()
    if result.get("status") == "no_data":
        print("无历史赛果数据")
        sys.exit(0)

    print(f"来源: {result['source']}")
    print(f"\n=== 骑师/马房组合 (胜率最高前10) ===")
    top_combos = sorted(result["combos"].items(), key=lambda x: -x[1]["win_rate"])[:10]
    for ck, data in top_combos:
        j, t = ck.split("|")
        print(f"  {j:25s} × {t:25s}  胜率{data['win_rate']:.0%}  入位{data['place_rate']:.0%}  ({data['races']}次)")

    print(f"\n=== 骑师 (胜率最高) ===")
    for j, data in sorted(result["jockeys"].items(), key=lambda x: -x[1]["win_rate"])[:10]:
        print(f"  {j:25s}  胜率{data['win_rate']:.0%}  入位{data['place_rate']:.0%}  ({data['races']}次)")

    print(f"\n已保存到 {result['path']}")