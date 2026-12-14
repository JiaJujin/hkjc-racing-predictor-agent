from __future__ import annotations

"""Tune scoring weights based on review (prediction vs. result) data.

Reads all reviews from data/reviews/, groups by scenario (venue|surface|distance|class),
analyzes which tags correlate with top-4 finishes, and writes suggested weights to
data/scoring_weights.json.  scoring.py reads this file to adjust its built-in weights.
"""

import json
from collections import defaultdict
from pathlib import Path
from datetime import datetime, timedelta


REVIEWS_DIR = Path("data/reviews")
WEIGHTS_PATH = Path("data/scoring_weights.json")
BACKUP_PATH = Path("data/scoring_weights_wf.json")

# ── tag → built-in points in scoring.py ──
# (these are the "base" values we may tune per scenario)
TAG_POINTS: dict[str, float] = {
    "近况稳定": 10.0,
    "近绩有根基": 6.0,
    "近绩未算硬净": -5.0,
    "同场同程有根据": 11.0,
    "回师合适路程": 8.0,
    "路程疑问": -8.0,
    "降班反弹": 8.0,
    "升班压力": -6.0,
    "档位配合跑法": 5.0,
    "档位有隐患": -5.0,
    "负磅有利": 4.0,
    "负磅偏重": -4.0,
    "上仗有可原谅因素": 5.0,
    "配备变化可留意": 3.0,
    "试闸支持": 4.0,
    "晨操有支持": 3.0,
    "有兽医或伤患记录": -10.0,
}


def _going_bucket(g: str) -> str:
    """将场地状况归类为桶，用于场景分组。"""
    if g in ("好至快地", "快地"):
        return "fast"
    elif g == "好地":
        return "good"
    elif g in ("好至黏地", "黏地"):
        return "yielding"
    elif g in ("软地", "大烂地"):
        return "soft"
    return "unknown"


def scenario_key(race: dict) -> str:
    """Build a scenario key from race metadata, including going."""
    venue = race.get("venue", "?")
    surface = race.get("surface", "?")
    distance = str(race.get("distance", "?"))
    class_level = race.get("class_level", "?")
    going_b = _going_bucket(race.get("going", ""))
    return f"{venue}|{surface}|{distance}|{class_level}|{going_b}"


def load_reviews() -> list[dict]:
    """Load all review JSON files."""
    reviews: list[dict] = []
    if not REVIEWS_DIR.exists():
        return reviews
    for path in sorted(REVIEWS_DIR.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not payload.get("review") or not payload.get("results"):
            continue
        reviews.append(payload)
    return reviews


def tag_performance(reviews: list[dict]) -> dict[str, dict[str, dict]]:
    """For each scenario, calculate how often each tag appears in top-4 finishers.

    Returns: { scenario_key: { tag_name: {"tagged": N, "in_top4": N, "hit_rate": 0.0} } }
    """
    stats: dict[str, dict[str, dict]] = defaultdict(lambda: defaultdict(lambda: {"tagged": 0, "in_top4": 0}))

    for review in reviews:
        race = review.get("race") or {}
        key = scenario_key(race)

        # Build tag → horse_no mapping from prediction
        scores = (review.get("analysis") or {}).get("scores") or []
        tag_map: dict[int, list[str]] = {}
        tag_map_risk: dict[int, list[str]] = {}
        for item in scores:
            hn = item.get("horse_no")
            if hn is None:
                continue
            tag_map[hn] = item.get("positive_tags") or []
            tag_map_risk[hn] = item.get("risk_tags") or []

        # Get top-4 finishers from results
        results = review.get("results") or []
        top4 = {r["horse_no"] for r in results if r.get("placing", 99) <= 4}

        # Count
        for hn, tags in tag_map.items():
            for tag in tags:
                stats[key][tag]["tagged"] += 1
                if hn in top4:
                    stats[key][tag]["in_top4"] += 1
        for hn, tags in tag_map_risk.items():
            for tag in tags:
                stats[key][tag]["tagged"] += 1
                # risk tags are "anti-tags" — we count non-top4 as "hit" for risk tags
                if hn not in top4:
                    stats[key][tag]["in_top4"] += 1

    # Calculate hit rates
    for scenario_tags in stats.values():
        for tag_data in scenario_tags.values():
            if tag_data["tagged"] > 0:
                tag_data["hit_rate"] = round(tag_data["in_top4"] / tag_data["tagged"], 3)

    return dict(stats)


def generate_weights(tag_stats: dict[str, dict[str, dict]]) -> dict[str, dict]:
    """Convert tag performance stats into weight adjustments per scenario.

    Logic:
      - If a positive tag's hit_rate > 0.5, bump its weight up (proportional to how much above 0.5)
      - If a positive tag's hit_rate < 0.35, reduce its weight
      - Risk tags: if hit_rate > 0.7 (meaning horses with this risk tag rarely make top 4),
        increase the penalty
    """
    weights: dict[str, dict] = {}

    for scenario, tags in tag_stats.items():
        adjustments: dict[str, float] = {}
        for tag, data in tags.items():
            if data["tagged"] < 3:
                continue  # too few samples
            base = TAG_POINTS.get(tag, 0)
            hr = data["hit_rate"]
            if base > 0 and hr > 0.55:
                # positive tag working well → bump up
                factor = 1.0 + (hr - 0.5) * 2.0
                adjustments[tag] = round(base * factor, 1)
            elif base > 0 and hr < 0.35:
                # positive tag not working → reduce
                factor = max(0.3, hr / 0.35)
                adjustments[tag] = round(base * factor, 1)
            elif base < 0 and hr > 0.7:
                # risk tag reliably predicts failure → increase penalty
                factor = 1.0 + (hr - 0.7) * 2.0
                adjustments[tag] = round(base * factor, 1)
            elif base < 0 and hr < 0.5:
                # risk tag not very predictive → reduce penalty
                factor = max(0.3, hr / 0.5)
                adjustments[tag] = round(base * factor, 1)
            else:
                adjustments[tag] = base

        if adjustments:
            weights[scenario] = adjustments

    return weights


def build_pace_weights() -> dict:
    """从 pace_stats.json 计算每个场景×跑法的永久权重。

    Returns:
        { "venue|surface|dist_b|going_b": { "放头": 3.5, "跟前": 2.0, ... } }
    """
    try:
        from .pace_stats import load_pace_stats as _load_ps
    except ImportError:
        return {}

    stats = _load_ps()
    if not stats:
        return {}

    PACE_MULTIPLIER = 20.0   # 偏差→评分调整的乘数，与 _pace_from_history 一致
    MIN_SAMPLES = 3

    pace_weights: dict[str, dict[str, float]] = {}
    for composite, style_data in stats.items():
        # 计算该场景的加权基线命中率
        total_all = sum(v["total"] for v in style_data.values())
        if total_all == 0:
            continue
        baseline = sum(v["hit_rate"] * v["total"] for v in style_data.values()) / total_all

        weights_for_scenario: dict[str, float] = {}
        for style, s in style_data.items():
            if s["total"] < MIN_SAMPLES:
                continue
            deviation = s["hit_rate"] - baseline
            weights_for_scenario[style] = round(deviation * PACE_MULTIPLIER, 1)

        if weights_for_scenario:
            pace_weights[composite] = weights_for_scenario

    return pace_weights


def tune() -> dict:
    """Main entry: load reviews, compute stats, generate weights, save to file."""
    reviews = load_reviews()
    if not reviews:
        return {"status": "no_reviews", "message": "data/reviews/ 中没有复盘数据"}

    stats = tag_performance(reviews)
    weights = generate_weights(stats)
    pace_w = build_pace_weights()
    summary = build_summary(stats, weights, len(reviews))

    WEIGHTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload: dict = {
        "generated_from": f"{len(reviews)} reviews",
        "weights": weights,
    }
    if pace_w:
        payload["pace_weights"] = pace_w
        summary["pace_scenarios"] = len(pace_w)
    WEIGHTS_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    summary["status"] = "ok"
    summary["weights_path"] = str(WEIGHTS_PATH)
    return summary


def build_summary(stats: dict, weights: dict, review_count: int) -> dict:
    """Build a human-readable summary."""
    scenarios = []
    for scenario, tags in stats.items():
        entries = []
        for tag, data in sorted(tags.items(), key=lambda x: -x[1]["hit_rate"]):
            if data["tagged"] < 3:
                continue
            tuned = weights.get(scenario, {}).get(tag)
            base = TAG_POINTS.get(tag, 0)
            arrow = "→" if tuned is not None and tuned != base else " "
            entries.append(
                {
                    "tag": tag,
                    "tagged": data["tagged"],
                    "top4": data["in_top4"],
                    "hit_rate": data["hit_rate"],
                    "base_weight": base,
                    "tuned_weight": tuned,
                }
            )
        if entries:
            scenarios.append({"scenario": scenario, "entries": entries})

    return {"review_count": review_count, "scenarios": scenarios}


def load_weights() -> dict[str, float]:
    """Load tuned weights for a specific scenario. Returns empty dict if no config."""
    try:
        data = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data.get("weights", {})


# ── CLI ──

if __name__ == "__main__":
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    result = tune()
    if result.get("status") == "no_reviews":
        print(result["message"])
    else:
        print(f"读取 {result['review_count']} 条复盘记录\n")
        for sc in result.get("scenarios") or []:
            print(f"【{sc['scenario']}】")
            for e in sc["entries"]:
                arrow = "▲" if (e["tuned_weight"] or 0) > e["base_weight"] else "▼" if (e["tuned_weight"] or 0) < e["base_weight"] else "─"
                print(
                    f"  {arrow} {e['tag']:12s}  命中率 {e['hit_rate']:.0%} ({e['top4']}/{e['tagged']})  "
                    f"权重 {e['base_weight']} → {e['tuned_weight']}"
                )
        print(f"\n权重已保存到 {result['weights_path']}")