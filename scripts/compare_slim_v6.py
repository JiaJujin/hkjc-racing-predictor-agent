"""v6: 用天喜CSV (draw/weight/jockey/trainer/place) + review JSON (recent_runs) 做 Slim vs Full 大规模对比。
不依赖 HKJC 实时抓取，纯离线。
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

# Ensure src is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.models import HorseEntry, Race
from src.hkjc_agent.scoring import analyze_horse

# ── helpers ──
VENUE_MAP = {"沙田": "沙田", "跑马地": "跑马地", "ST": "沙田", "HV": "跑马地"}
SURFACE_MAP = {"草地": "草地", "全天候跑道": "泥地", "全天候泥地": "泥地", "TURF": "草地", "AWT": "泥地"}


def load_review_map(review_dir: Path) -> dict[tuple[str, int], list[dict]]:
    """Build (date, race_no) → list of review entry dicts."""
    rmap: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for f in review_dir.glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        race = data.get("race", {})
        date = race.get("race_date", "")
        rno = race.get("race_no", 0)
        if date and rno:
            # Only keep the latest review per race (by saved_at)
            key = (date, rno)
            existing = rmap.get(key)
            if not existing or data.get("saved_at", "") > existing[0].get("_saved", ""):
                entries = race.get("entries", [])
                # Add saved_at for sorting
                for e in entries:
                    e["_saved"] = data.get("saved_at", "")
                rmap[key] = entries
    return rmap


def _safe_int(val: str) -> int | None:
    """Parse int, return None for empty or '---'."""
    if not val or val.strip() in ("", "---", "-"):
        return None
    try:
        return int(val)
    except ValueError:
        return None


def parse_tianxi_csv(csv_path: Path) -> list[dict]:
    """Parse one tianxi results CSV, return list of race dicts grouped by race_no."""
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
                    "date": row["date"],
                    "race_no": rno,
                    "venue": row["venue"],
                    "surface": row.get("course", row.get("going", "草地")),
                    "distance": dist,
                    "class_level": row["race_class"],
                    "going": row["going"],
                    "race_name": row.get("race_name", ""),
                    "horses": [],
                }
            races[rno]["horses"].append(row)
    return list(races.values())


def build_horse_entry(tx_horse: dict, review_entries: dict[int, dict] | None) -> HorseEntry:
    """Build HorseEntry from tianxi row + optional review data."""
    hno = _safe_int(tx_horse.get("horse_no", "")) or 0
    rv = (review_entries or {}).get(hno, {})

    draw = _safe_int(tx_horse.get("draw", ""))
    weight_str = tx_horse.get("actual_wt_lbs", "")
    weight = None
    if weight_str and weight_str.strip() not in ("", "---", "-"):
        try:
            weight = int(float(weight_str))
        except (ValueError, TypeError):
            weight = None

    win_odds = None
    wo_str = tx_horse.get("win_odds", "")
    if wo_str and wo_str.strip() not in ("", "---", "-"):
        try:
            win_odds = float(wo_str)
        except (ValueError, TypeError):
            win_odds = None

    return HorseEntry(
        horse_no=hno,
        horse_name=tx_horse.get("horse_name", ""),
        draw=draw,
        weight=weight,
        jockey=tx_horse.get("jockey", ""),
        trainer=tx_horse.get("trainer", ""),
        recent_runs=rv.get("recent_runs", []),
        equipment_change=rv.get("equipment_change"),
        barrier_trials=rv.get("barrier_trials"),
        trackwork=rv.get("trackwork"),
        vet_record=rv.get("vet_record"),
        course_distance_record=rv.get("course_distance_record"),
        distance_change=rv.get("distance_change"),
        class_change=rv.get("class_change"),
        last_race_incidents=rv.get("last_race_incidents", []),
        win_odds=win_odds,
    )


def compare_one_race(race_data: dict, review_entries: dict[int, dict] | None) -> dict | None:
    """Score one race with both slim and full, return comparison result."""
    try:
        # Build review lookup by horse_no
        rv_by_horse = {}
        if review_entries:
            for e in review_entries:
                rv_by_horse[e.get("horse_no", 0)] = e

        entries = [build_horse_entry(h, rv_by_horse) for h in race_data["horses"]]

        # Map tianxi venue/surface
        venue = VENUE_MAP.get(race_data["venue"], race_data["venue"])
        surface_raw = race_data["surface"]
        surface = "草地"
        for k, v in SURFACE_MAP.items():
            if k in surface_raw:
                surface = v
                break

        race = Race(
            race_date=race_data["date"],
            race_no=int(race_data.get("race_no", race_data.get("horses", [{}])[0].get("race_no", 1))),
            venue=venue,
            surface=surface,
            distance=race_data["distance"],
            class_level=race_data["class_level"],
            going=race_data.get("going", "好地"),
            rail_position="",  # Not in tianxi
            race_name=race_data.get("race_name", ""),
            entries=entries,
        )

        # ── Slim scoring ──
        slim_results = []
        for h in entries:
            analysis = analyze_horse(race, h, slim=True)
            slim_results.append(analysis)
        slim_results.sort(key=lambda a: a.win_score, reverse=True)
        slim_first = slim_results[0] if slim_results else None

        # ── Full scoring ──
        full_results = []
        for h in entries:
            analysis = analyze_horse(race, h, slim=False)
            full_results.append(analysis)
        full_results.sort(key=lambda a: a.win_score, reverse=True)
        full_first = full_results[0] if full_results else None

        # ── Actual winner ──
        actual_winner = None
        for h in race_data["horses"]:
            place_str = h.get("place", "")
            if place_str and place_str.strip() not in ("", "---", "-"):
                try:
                    if int(place_str) == 1:
                        actual_winner = _safe_int(h.get("horse_no", ""))
                        break
                except ValueError:
                    pass

        return {
            "date": race_data["date"],
            "venue": venue,
            "race_no": race.race_no,
            "distance": race.distance,
            "class_level": race.class_level,
            "n_horses": len(entries),
            "slim_first": slim_first.horse_no if slim_first else None,
            "slim_first_name": slim_first.horse_name if slim_first else "",
            "full_first": full_first.horse_no if full_first else None,
            "full_first_name": full_first.horse_name if full_first else "",
            "actual_winner": actual_winner,
            "slim_hit": slim_first.horse_no == actual_winner if slim_first and actual_winner else False,
            "full_hit": full_first.horse_no == actual_winner if full_first and actual_winner else False,
            "slim_top3": any(a.horse_no == actual_winner for a in slim_results[:3]) if actual_winner else False,
            "full_top3": any(a.horse_no == actual_winner for a in full_results[:3]) if actual_winner else False,
            "slim_top4": any(a.horse_no == actual_winner for a in slim_results[:4]) if actual_winner else False,
            "full_top4": any(a.horse_no == actual_winner for a in full_results[:4]) if actual_winner else False,
            "has_review": review_entries is not None and len(review_entries) > 0,
        }
    except Exception as e:
        return {"error": str(e), "date": race_data.get("date", "?"), "race_no": race_data.get("race_no", "?")}


def main():
    base = Path(__file__).resolve().parent.parent
    tianxi_dir = base / "data" / "tianxi_raw"
    review_dir = base / "data" / "reviews"

    # Load review map
    print("Loading reviews...")
    review_map = load_review_map(review_dir)
    print(f"  {len(review_map)} unique (date, race_no) combos with reviews")

    # Find all tianxi CSVs
    csv_files = sorted(tianxi_dir.glob("results_*.csv"))
    print(f"Found {len(csv_files)} tianxi CSV files")

    # Process
    results = []
    errors = []
    total_races = 0
    for i, csv_path in enumerate(csv_files):
        try:
            races = parse_tianxi_csv(csv_path)
        except Exception as e:
            errors.append(f"Parse {csv_path.name}: {e}")
            continue

        for race_data in races:
            total_races += 1
            date = race_data["date"]
            rno = race_data.get("race_no")
            if not rno:
                # Get from first horse
                rno = int(race_data["horses"][0]["race_no"])
                race_data["race_no"] = rno

            key = (date, rno)
            review_entries = review_map.get(key)
            result = compare_one_race(race_data, review_entries)
            if result:
                if "error" in result:
                    errors.append(f"Score {date} R{rno}: {result['error']}")
                else:
                    results.append(result)

        if (i + 1) % 50 == 0:
            print(f"  Processed {i+1}/{len(csv_files)} files, {len(results)} races scored...")

    print(f"\nTotal races: {total_races}, scored: {len(results)}, errors: {len(errors)}")

    if errors[:5]:
        print(f"\nFirst errors: {errors[:5]}")

    # ── Summary ──
    total = len(results)
    if total == 0:
        print("No races to summarize.")
        return

    slim_hits = sum(1 for r in results if r["slim_hit"])
    full_hits = sum(1 for r in results if r["full_hit"])
    slim_top3 = sum(1 for r in results if r["slim_top3"])
    full_top3 = sum(1 for r in results if r["full_top3"])
    slim_top4 = sum(1 for r in results if r["slim_top4"])
    full_top4 = sum(1 for r in results if r["full_top4"])

    print(f"\n{'='*60}")
    print(f"  Slim vs Full 对比 — {total} 场")
    print(f"{'='*60}")
    print(f"  {'指标':<20} {'Slim':>8} {'Full':>8} {'差距':>8}")
    print(f"  {'─'*20} {'─'*8} {'─'*8} {'─'*8}")
    print(f"  {'首选夺冠':<20} {slim_hits/total*100:>7.1f}% {full_hits/total*100:>7.1f}% {(slim_hits-full_hits)/total*100:>+7.1f}%")
    print(f"  {'首选入三甲':<20} {slim_top3/total*100:>7.1f}% {full_top3/total*100:>7.1f}% {(slim_top3-full_top3)/total*100:>+7.1f}%")
    print(f"  {'首选入前四':<20} {slim_top4/total*100:>7.1f}% {full_top4/total*100:>7.1f}% {(slim_top4-full_top4)/total*100:>+7.1f}%")

    # By venue
    for venue in ["沙田", "跑马地"]:
        v_races = [r for r in results if r["venue"] == venue]
        if len(v_races) < 5:
            continue
        v_total = len(v_races)
        v_slim = sum(1 for r in v_races if r["slim_hit"]) / v_total * 100
        v_full = sum(1 for r in v_races if r["full_hit"]) / v_total * 100
        print(f"  {venue} ({v_total}场) 首选夺冠: Slim {v_slim:.1f}%  Full {v_full:.1f}%")

    # By review availability
    with_rv = [r for r in results if r["has_review"]]
    without_rv = [r for r in results if not r["has_review"]]
    if with_rv:
        wr_slim = sum(1 for r in with_rv if r["slim_hit"]) / len(with_rv) * 100
        wr_full = sum(1 for r in with_rv if r["full_hit"]) / len(with_rv) * 100
        print(f"\n  有review ({len(with_rv)}场): Slim {wr_slim:.1f}%  Full {wr_full:.1f}%")
    if without_rv:
        nr_slim = sum(1 for r in without_rv if r["slim_hit"]) / len(without_rv) * 100
        nr_full = sum(1 for r in without_rv if r["full_hit"]) / len(without_rv) * 100
        print(f"  无review ({len(without_rv)}场): Slim {nr_slim:.1f}%  Full {nr_full:.1f}%")

    # Save raw results
    out_path = base / "data" / "compare_slim_v6.json"
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRaw results → {out_path}")


if __name__ == "__main__":
    main()