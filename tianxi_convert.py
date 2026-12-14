"""Bulk convert Tianxi raw CSVs → Agent reviews → scoring_tuner.

Handles local files downloaded from Tianxi repo.
"""
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from collections import defaultdict
from datetime import timedelta


TIANXI_RAW = Path("data/tianxi_raw")
OUTPUT_DIR = Path("data/reviews")

CLASS_MAP = {
    "第一班": "第一班", "第二班": "第二班", "第三班": "第三班",
    "第四班": "第四班", "第五班": "第五班",
    "三級賽": "三级赛", "二級賽": "二级赛", "一級賽": "一级赛",
    "國際一級賽": "一级赛", "國際二級賽": "二级赛", "國際三級賽": "三级赛",
}


def parse_venue(v: str) -> str:
    return "沙田" if "沙田" in v else "跑马地"


def parse_course(c: str) -> tuple[str, str]:
    import re
    if "全天候" in c:
        return "全天候泥地", ""
    if "草地" in c:
        surface = "草地"
        rail = re.search(r'"([^"]+)"', c)
        return surface, rail.group(1) if rail else ""
    return "未知场地", ""


def parse_class_level(s: str) -> str:
    for k, v in CLASS_MAP.items():
        if k in s:
            return v
    return s or "未知班次"


def load_races(filepath: Path) -> dict:
    races = defaultdict(lambda: {"race": {}, "entries": [], "results": []})

    with open(filepath, "r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = (row["date"], row["race_no"])
            if not races[key]["race"] and row.get("distance_m", "").strip():
                surface, rail = parse_course(row.get("course", ""))
                races[key]["race"] = {
                    "race_date": row["date"],
                    "race_no": int(row["race_no"]),
                    "venue": parse_venue(row["venue"]),
                    "surface": surface,
                    "rail_position": rail,
                    "distance": int(row["distance_m"]),
                    "class_level": parse_class_level(row.get("race_class", "")),
                    "going": row.get("going", "未知"),
                    "race_name": row.get("race_name", ""),
                }

            hn_str = row["horse_no"].strip()
            if not hn_str.isdigit():
                continue
            hn = int(hn_str)

            draw_str = row.get("draw", "").strip()
            draw = int(draw_str) if draw_str.isdigit() else None
            wt_str = row.get("declared_wt_lbs", "").strip()
            wt = int(wt_str) if wt_str.isdigit() else None
            wo_str = row.get("win_odds", "").strip()
            wo = float(wo_str) if wo_str.replace(".", "").isdigit() else None

            races[key]["entries"].append({
                "horse_no": hn, "horse_name": row["horse_name"].strip(),
                "draw": draw, "weight": wt,
                "jockey": row.get("jockey", "").strip() or None,
                "trainer": row.get("trainer", "").strip() or None,
                "win_odds": wo, "recent_runs": [],
            })

            if row.get("place", "").strip().isdigit():
                races[key]["results"].append({
                    "placing": int(row["place"]), "horse_no": hn, "win_odds": wo,
                })

    return dict(races)


def run_scoring(race_info: dict) -> dict | None:
    sys.path.insert(0, str(Path.cwd()))
    from src.hkjc_agent.models import Race, HorseEntry
    from src.hkjc_agent.analyzer import analyze_race

    r = race_info["race"]
    entries = [HorseEntry(**e) for e in race_info["entries"]]
    race = Race(**{k: v for k, v in r.items() if k != "entries"}, entries=entries)

    if not entries or len(entries) < 4:
        return None

    analysis = analyze_race(race)
    scores = [
        {"horse_no": h.horse_no, "horse_name": h.horse_name,
         "win_score": h.win_score, "place_score": h.place_score,
         "value_score": h.value_score, "risk_score": h.risk_score,
         "positive_tags": h.positive_tags, "risk_tags": h.risk_tags}
        for h in analysis.horse_analyses
    ]

    if not scores:
        return None

    p_top4 = [x["horse_no"] for x in sorted(scores, key=lambda s: -s["win_score"])[:4]]
    results = sorted(race_info["results"], key=lambda x: x["placing"])
    a_top4 = [x["horse_no"] for x in results[:4]]
    hit_top4 = [h for h in p_top4 if h in a_top4]

    return {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "race": {
            "race_date": r["race_date"], "race_no": r["race_no"],
            "venue": r["venue"], "surface": r["surface"],
            "distance": r["distance"], "class_level": r["class_level"],
            "going": r["going"], "race_name": r["race_name"],
            "entries": race_info["entries"],
        },
        "analysis": {"scores": scores},
        "results": race_info["results"],
        "review": {
            "predicted_first": p_top4[0],
            "predicted_top3": p_top4[:3],
            "predicted_top4": p_top4,
            "actual_winner": a_top4[0] if a_top4 else None,
            "actual_top3": a_top4[:3],
            "actual_top4": a_top4,
            "first_won": p_top4[0] == a_top4[0],
            "top3_hit_count": len([h for h in p_top4[:3] if h in a_top4[:3]]),
            "top4_hit_count": len(hit_top4),
            "top3_hits": [h for h in p_top4[:3] if h in a_top4[:3]],
            "top4_hits": hit_top4,
        },
    }


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", default=None)
    parser.add_argument("--recent-days", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    files = sorted(TIANXI_RAW.glob("results_*.csv"))
    if args.year:
        files = [f for f in files if f.stem.startswith(f"results_{args.year}")]
    if args.recent_days:
        files = sorted(files)[-args.recent_days:]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    total_races = 0
    total_reviews = 0
    total_hits = 0

    for i, filepath in enumerate(files):
        date_str = filepath.stem.replace("results_", "")
        if i % 10 == 0:
            print(f"[{i+1}/{len(files)}] {date_str}", end=" ")

        try:
            races = load_races(filepath)
        except Exception as e:
            print(f"SKIP")
            continue

        for (date, race_no), race_data in races.items():
            if len(race_data["entries"]) < 4 or len(race_data["results"]) < 4:
                continue

            try:
                review = run_scoring(race_data)
            except Exception as e:
                continue

            if not review:
                continue

            total_races += 1
            hits = review["review"]["top4_hit_count"]
            total_hits += hits

            if not args.dry_run:
                ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                path = OUTPUT_DIR / f"{date}_R{race_no}_{ts}.json"
                path.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
                total_reviews += 1

    pct = total_hits / (total_races * 4) * 100 if total_races else 0
    print(f"\n\nDone! {total_races} races → {total_reviews} reviews")
    print(f"Top-4 hit rate: {total_hits}/{total_races*4} ({pct:.0f}%)")
    print(f"Run: python -m src.hkjc_agent.scoring_tuner")


if __name__ == "__main__":
    main()