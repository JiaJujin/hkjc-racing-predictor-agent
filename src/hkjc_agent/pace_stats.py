from __future__ import annotations

"""跑法×场地状况 交叉统计 — 从历史复盘数据计算每种跑法在各场景的命中率。

产出 data/pace_stats.json，供 scoring.py 的步速推演使用（替代硬编码 _PACE_SCORES）。

数据来源：review 文件中的 analysis.scores[].running_style（需 post_race_pipeline 注入）。

维度: venue | surface | distance_bucket | going_bucket | running_style
统计: total (出现次数), top4 (入前四次), hit_rate (命中率)
"""

import json
from collections import defaultdict
from pathlib import Path

REVIEWS_DIR = Path("data/reviews")
OUTPUT_PATH = Path("data/pace_stats.json")


def _dist_bucket(d: int) -> str:
    if d <= 1200:
        return "short"
    elif d <= 1650:
        return "mid"
    return "long"


def _going_bucket(g: str) -> str:
    if g in ("好至快地", "快地"):
        return "fast"
    elif g == "好地":
        return "good"
    elif g in ("好至黏地", "黏地"):
        return "yielding"
    elif g in ("软地", "大烂地"):
        return "soft"
    return "unknown"


def build_pace_stats() -> dict:
    """遍历所有复盘数据，从 analysis.scores[].running_style 提取跑法×场景命中率。"""
    stats: dict[tuple, dict] = defaultdict(lambda: {"total": 0, "top4": 0})

    if not REVIEWS_DIR.exists():
        return {}

    files = sorted(REVIEWS_DIR.glob("*.json"))
    processed = 0
    has_style = 0
    total_horses = 0

    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        race = data.get("race") or {}
        results = data.get("results") or []
        scores = (data.get("analysis") or {}).get("scores") or []

        if not race or not results or not scores:
            continue

        venue = race.get("venue", "")
        surface = race.get("surface", "")
        distance = race.get("distance", 0)
        going = race.get("going", "")

        if not venue or not surface or not distance or not going:
            continue

        dist_b = _dist_bucket(distance)
        going_b = _going_bucket(going)
        if going_b == "unknown":
            continue

        # Build no → placing map
        placing_map = {r["horse_no"]: r.get("placing", 99) for r in results}

        for s in scores:
            style = s.get("running_style")
            if not style:
                continue
            has_style += 1
            total_horses += 1

            horse_no = s.get("horse_no")
            placing = placing_map.get(horse_no, 99)

            key = (venue, surface, dist_b, going_b, style)
            stats[key]["total"] += 1
            if placing <= 4:
                stats[key]["top4"] += 1

        processed += 1

    # ── 计算 hit_rate ──
    output: dict[str, dict] = {}
    for (venue, surface, dist_b, going_b, style), v in stats.items():
        if v["total"] < 3:
            continue
        hr = round(v["top4"] / v["total"], 3)
        composite = f"{venue}|{surface}|{dist_b}|{going_b}"
        if composite not in output:
            output[composite] = {}
        output[composite][style] = {
            "total": v["total"],
            "top4": v["top4"],
            "hit_rate": hr,
        }

    print(f"  已处理 {processed} 场复盘 → {len(output)} 个场景组合")
    print(f"  含跑法数据: {has_style} 条 (覆盖 {total_horses} 匹马)")
    return output


def save_pace_stats(stats: dict) -> str:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_from": f"{len(stats)} scenarios",
        "scenarios": stats,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(OUTPUT_PATH)


def load_pace_stats() -> dict:
    try:
        return json.loads(OUTPUT_PATH.read_text(encoding="utf-8")).get("scenarios", {})
    except (OSError, json.JSONDecodeError):
        return {}


# CLI
if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    stats = build_pace_stats()
    if stats:
        out = save_pace_stats(stats)
        print(f"已保存: {out}")
        for i, (scenario, styles) in enumerate(sorted(stats.items())):
            if i >= 10:
                break
            print(f"\n  {scenario}")
            for style, s in sorted(styles.items(), key=lambda x: -x[1]["hit_rate"]):
                print(f"    {style}: {s['hit_rate']:.0%} ({s['top4']}/{s['total']})")
    else:
        print("无数据可供统计。提示：审查数据中是否包含 running_style 字段。")