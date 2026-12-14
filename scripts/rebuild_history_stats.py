"""从天喜 CSV 全量重建 history_stats.json，加入 trainer course+distance 统计。
用法: python scripts/rebuild_history_stats.py
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

TIANXI_DIR = Path("data/tianxi_raw")
OUTPUT_PATH = Path("data/history_stats.json")


def safe_int(val: str) -> int | None:
    if not val or val.strip() in ("", "---", "-"):
        return None
    try:
        return int(val)
    except ValueError:
        return None


def main():
    csv_files = sorted(TIANXI_DIR.glob("results_*.csv"))
    if not csv_files:
        print("未找到天喜CSV文件")
        return

    # ── 累加器 ──
    combos: dict = defaultdict(lambda: {"races": 0, "wins": 0, "places": 0})
    jockeys: dict = defaultdict(lambda: {
        "races": 0, "wins": 0, "places": 0,
        "courses": defaultdict(lambda: {"races": 0, "wins": 0}),
    })
    trainers: dict = defaultdict(lambda: {
        "races": 0, "wins": 0, "places": 0,
        "courses": defaultdict(lambda: {"races": 0, "wins": 0}),
        "classes": defaultdict(lambda: {"races": 0, "wins": 0}),
    })

    total_entries = 0
    for csv_path in csv_files:
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                jockey = (row.get("jockey") or "").strip()
                trainer = (row.get("trainer") or "").strip()
                venue = (row.get("venue") or "").strip()
                dist_m = row.get("distance_m", "")
                distance = safe_int(dist_m)
                race_class = (row.get("race_class") or "").strip()
                placing = safe_int(row.get("place", ""))

                if not jockey or not trainer or placing is None:
                    continue

                course_key = f"{venue}|{distance}"

                # Combo
                ck = f"{jockey}|{trainer}"
                combos[ck]["races"] += 1
                if placing == 1:
                    combos[ck]["wins"] += 1
                if placing <= 3:
                    combos[ck]["places"] += 1

                # Jockey
                jockeys[jockey]["races"] += 1
                if placing == 1:
                    jockeys[jockey]["wins"] += 1
                if placing <= 3:
                    jockeys[jockey]["places"] += 1
                jockeys[jockey]["courses"][course_key]["races"] += 1
                if placing == 1:
                    jockeys[jockey]["courses"][course_key]["wins"] += 1

                # Trainer
                trainers[trainer]["races"] += 1
                if placing == 1:
                    trainers[trainer]["wins"] += 1
                if placing <= 3:
                    trainers[trainer]["places"] += 1
                trainers[trainer]["courses"][course_key]["races"] += 1
                if placing == 1:
                    trainers[trainer]["courses"][course_key]["wins"] += 1
                if race_class:
                    trainers[trainer]["classes"][race_class]["races"] += 1
                    if placing == 1:
                        trainers[trainer]["classes"][race_class]["wins"] += 1

                total_entries += 1

    # ── 转胜率 ──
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
            for ck_key, cd in data["courses"].items():
                if cd["races"] >= 2:
                    courses[ck_key] = {"races": cd["races"], "win_rate": round(cd["wins"] / cd["races"], 3)}
            jockey_output[j] = {
                "races": data["races"],
                "win_rate": round(data["wins"] / data["races"], 3),
                "place_rate": round(data["places"] / data["races"], 3),
                "courses": courses if courses else None,
            }

    trainer_output = {}
    for t, data in trainers.items():
        if data["races"] >= 3:
            courses = {}
            for ck_key, cd in data["courses"].items():
                if cd["races"] >= 3:
                    courses[ck_key] = {"races": cd["races"], "win_rate": round(cd["wins"] / cd["races"], 3)}
            classes = {}
            for cl_key, cd in data["classes"].items():
                if cd["races"] >= 3:
                    classes[cl_key] = {"races": cd["races"], "win_rate": round(cd["wins"] / cd["races"], 3)}
            trainer_output[t] = {
                "races": data["races"],
                "win_rate": round(data["wins"] / data["races"], 3),
                "place_rate": round(data["places"] / data["races"], 3),
                "courses": courses if courses else None,
                "classes": classes if classes else None,
            }

    output = {
        "source": f"{len(csv_files)} CSV files, {total_entries} entries",
        "combos": combo_output,
        "jockeys": jockey_output,
        "trainers": trainer_output,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"来源: {output['source']}")
    print(f"骑练组合: {len(combo_output)} 对")
    print(f"骑师: {len(jockey_output)} 人")
    print(f"练马师: {len(trainer_output)} 人")
    print(f"输出: {OUTPUT_PATH}")

    # ── 统计摘要 ──
    print(f"\n=== 骑练组合 TOP10 (胜率) ===")
    top10 = sorted(combo_output.items(), key=lambda x: -x[1]["win_rate"])[:10]
    for ck, data in top10:
        j, t = ck.split("|")
        print(f"  {j:25s} × {t:25s}  WR={data['win_rate']:.0%}  PR={data['place_rate']:.0%}  ({data['races']}次)")

    print(f"\n=== 练马师 TOP10 (胜率) ===")
    top10t = sorted(trainer_output.items(), key=lambda x: -x[1]["win_rate"])[:10]
    for t, data in top10t:
        top_courses = sorted(
            (data.get("courses") or {}).items(),
            key=lambda x: -x[1]["win_rate"],
        )[:3]
        course_str = " | ".join(f"{c}={cd['win_rate']:.0%}({cd['races']})" for c, cd in top_courses)
        print(f"  {t:25s}  WR={data['win_rate']:.0%}  ({data['races']}次)  强项: {course_str}")

    print(f"\n已保存到 {OUTPUT_PATH}")


if __name__ == "__main__":
    main()