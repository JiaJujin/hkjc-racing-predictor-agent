"""Batch walk-forward backtest — no lookahead bias.

For each test date, trains on reviews STRICTLY before that date,
tests on that date's Tianxi data. Measures:
- Top-4 hit rate (any prediction in actual top-4)
- Win rate (first pick wins)
- Top-3 rate (first pick in top-3)
- ROI (WIN bet on first pick, PLACE bet on first pick)

Usage:
    python wf_batch.py                          # all dates
    python wf_batch.py --min-date 2026-01-01    # 2026 only
    python wf_batch.py --min-date 2026-09-01    # recent only
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from src.hkjc_agent.models import Race, HorseEntry
from src.hkjc_agent.analyzer import analyze_race
from src.hkjc_agent.scoring_tuner import TAG_POINTS, load_reviews

TIANXI_RAW = Path("data/tianxi_raw")
WEIGHTS_PATH = Path("data/scoring_weights.json")
WF_BAK = Path("data/scoring_weights.wf.bak.json")


def tune_weights(reviews: list[dict]) -> dict:
    """Tune weights from reviews (training data only)."""
    tag_stats = defaultdict(lambda: defaultdict(lambda: {"tagged": 0, "in_top4": 0}))
    for review in reviews:
        r = review.get("race") or {}
        key = f"{r.get('venue','?')}|{r.get('surface','?')}|{r.get('distance','?')}|{r.get('class_level','?')}"
        scores = review.get("analysis", {}).get("scores") or []
        results = review.get("results", [])
        top4 = {res["horse_no"] for res in results if res.get("placing", 99) <= 4}
        for s in scores:
            for tag in s.get("positive_tags", []) + s.get("risk_tags", []):
                tag_stats[key][tag]["tagged"] += 1
                if s["horse_no"] in top4:
                    tag_stats[key][tag]["in_top4"] += 1

    weights = {}
    for scenario, tags in tag_stats.items():
        adj: dict[str, float] = {}
        for tag, data in tags.items():
            if data["tagged"] < 30:
                continue
            base = TAG_POINTS.get(tag, 0)
            hr = data["in_top4"] / data["tagged"]
            if base > 0 and hr > 0.55:
                adj[tag] = round(base * (1.0 + (hr - 0.5) * 2.0), 1)
            elif base > 0 and hr < 0.35:
                adj[tag] = round(base * max(0.3, hr / 0.35), 1)
            elif base < 0 and hr > 0.7:
                adj[tag] = round(base * (1.0 + (hr - 0.7) * 2.0), 1)
            elif base < 0 and hr < 0.5:
                adj[tag] = round(base * max(0.3, hr / 0.5), 1)
            else:
                adj[tag] = base
        if adj:
            weights[scenario] = adj
    return weights


def load_csv(filepath: str) -> dict:
    """Load one Tianxi CSV into { (date, race_no): {race, entries, results} }."""
    races = defaultdict(lambda: {"race": {}, "entries": [], "results": []})
    with open(filepath, "r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = (row["date"], row["race_no"])
            races[key]["race"] = {
                "race_date": row["date"],
                "race_no": int(row["race_no"]),
                "venue": "沙田" if "沙田" in row["venue"] else "跑马地",
                "surface": "全天候泥地" if "全天候" in row.get("course", "") else "草地",
                "rail_position": "",
                "distance": int(row.get("distance_m") or 0),
                "class_level": row.get("race_class", ""),
                "going": row.get("going", "未知"),
                "race_name": row.get("race_name", ""),
            }
            hn_str = row["horse_no"].strip()
            if not hn_str.isdigit():
                continue
            hn = int(hn_str)
            d_s = row.get("draw", "").strip()
            w_s = row.get("declared_wt_lbs", "").strip()
            o_s = row.get("win_odds", "").strip()
            races[key]["entries"].append({
                "horse_no": hn,
                "horse_name": row["horse_name"].strip(),
                "draw": int(d_s) if d_s.isdigit() else None,
                "weight": int(w_s) if w_s.isdigit() else None,
                "jockey": row.get("jockey", "").strip() or None,
                "trainer": row.get("trainer", "").strip() or None,
                "win_odds": float(o_s) if o_s.replace(".", "").isdigit() else None,
                "recent_runs": [],
            })
            if row.get("place", "").strip().isdigit():
                races[key]["results"].append({
                    "placing": int(row["place"]),
                    "horse_no": hn,
                })
    return dict(races)


def load_dividends(date_str: str) -> tuple[dict, dict]:
    """Load WIN and PLACE dividends for a date."""
    fp = TIANXI_RAW / f"dividends_{date_str}.csv"
    if not fp.exists():
        return {}, {}
    win_d, place_d = {}, {}
    with open(fp, "r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            div_str = row["dividend_hkd"].strip().replace(",", "")
            if not div_str or not div_str.replace(".", "").isdigit():
                continue
            div = float(div_str)
            combo = row["combination"].strip('"').strip()
            if not combo.isdigit() and "," not in combo:
                continue
            try:
                rn = row["race_no"]
                if row["pool"] == "獨贏":
                    win_d[(rn, int(combo))] = div
                elif row["pool"] == "位置":
                    place_d[(rn, int(combo))] = div
            except (ValueError, KeyError):
                pass
    return win_d, place_d


def score_race(race_data: dict, no_odds: bool = False) -> list[dict]:
    """Run analyzer on race data, return sorted horse analyses."""
    try:
        entries = [HorseEntry(**e) for e in race_data["entries"]]
    except Exception:
        return []
    if no_odds:
        for e in entries:
            e.win_odds = None
    r = race_data["race"]
    race = Race(
        r["race_date"], r["race_no"], r["venue"], r["surface"],
        r["rail_position"], r["distance"], r["class_level"],
        r["going"], r["race_name"], entries,
    )
    try:
        analysis = analyze_race(race)
    except Exception:
        return []
    return sorted(analysis.horse_analyses, key=lambda h: -h.win_score)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-date", default=None, help="Only test dates >= YYYY-MM-DD")
    parser.add_argument("--max-dates", type=int, default=0, help="Max test dates (0=all)")
    parser.add_argument("--no-tune", action="store_true", help="Skip weight tuning, use defaults")
    parser.add_argument("--no-odds", action="store_true", help="Strip win_odds (pure form analysis)")
    parser.add_argument("--min-training", type=int, default=50, help="Min training reviews to proceed")
    parser.add_argument("--no-stats", action="store_true", help="Skip static stats files")
    args = parser.parse_args()

    # If --no-stats, hide static data files so scoring falls back to defaults
    _stats_backups: dict[str, Path | None] = {}
    if args.no_stats:
        import shutil as _sh
        for _name in ["history_stats", "horse_stats", "track_stats", "running_styles"]:
            _p = Path(f"data/{_name}.json")
            if _p.exists():
                _bak = Path(f"data/{_name}.wf_bak.json")
                _sh.copy(_p, _bak)
                _p.unlink()
                _stats_backups[_name] = _bak
            else:
                _stats_backups[_name] = None

    # Gather all available test dates
    csv_files = sorted(TIANXI_RAW.glob("results_*.csv"))
    dates: list[str] = []
    for fp in csv_files:
        d = fp.stem.replace("results_", "")
        if args.min_date and d < args.min_date:
            continue
        dates.append(d)

    if args.max_dates > 0:
        dates = dates[: args.max_dates]

    print(f"Testing {len(dates)} dates (from {dates[0] if dates else 'N/A'})" +
      (" [NO ODDS]" if args.no_odds else " [with SP]") +
      (" [NO TUNE]" if args.no_tune else "") +
      (" [NO STATS]" if args.no_stats else ""))

    # Load all reviews once, sorted by date
    all_reviews = load_reviews()
    all_reviews.sort(key=lambda r: r["race"]["race_date"])
    print(f"Total reviews available: {len(all_reviews)}")

    # Backup original weights
    import shutil
    if WEIGHTS_PATH.exists():
        shutil.copy(WEIGHTS_PATH, WF_BAK)

    # Metrics
    total_races = 0
    first_won = 0
    first_top3 = 0
    first_top4 = 0
    top3_any = 0
    total_win_bet = 0.0
    total_win_return = 0.0
    total_place_bet = 0.0
    total_place_return = 0.0
    by_venue: dict[str, dict] = defaultdict(lambda: {"races": 0, "won": 0, "top3": 0})
    by_dist: dict[str, dict] = defaultdict(lambda: {"races": 0, "won": 0, "top3": 0})
    date_results: list[dict] = []

    for test_date in dates:
        training = [r for r in all_reviews if r["race"]["race_date"] < test_date]
        if len(training) < args.min_training:
            print(f"  {test_date}: SKIP (only {len(training)} training reviews)")
            continue

        # Tune weights from training data (skip if --no-tune)
        if args.no_tune:
            tuned = {}
        else:
            tuned = tune_weights(training)
        wf_weights = {
            "generated_from": f"{len(training)} pre-{test_date} reviews",
            "weights": tuned,
        }
        WEIGHTS_PATH.write_text(json.dumps(wf_weights, ensure_ascii=False, indent=2), encoding="utf-8")

        # Load test data
        csv_path = TIANXI_RAW / f"results_{test_date}.csv"
        win_divs, place_divs = load_dividends(test_date)
        races = load_csv(str(csv_path))

        d_won = d_top3 = d_top4 = d_any = d_races = 0
        d_win_bet = d_win_ret = d_place_bet = d_place_ret = 0.0

        for (_, race_no), race_data in races.items():
            if len(race_data["results"]) == 0:
                continue
            analyses = score_race(race_data, no_odds=args.no_odds)
            if not analyses:
                continue

            actual_top3 = {r["horse_no"] for r in race_data["results"] if r.get("placing", 99) <= 3}
            actual_top4 = {r["horse_no"] for r in race_data["results"] if r.get("placing", 99) <= 4}
            actual_winner = next((r for r in race_data["results"] if r.get("placing") == 1), None)
            pred_top3 = [h.horse_no for h in analyses[:3]]
            pred_top4 = [h.horse_no for h in analyses[:4]]
            first_no = analyses[0].horse_no

            d_races += 1
            if first_no == (actual_winner["horse_no"] if actual_winner else None):
                d_won += 1
            if first_no in actual_top3:
                d_top3 += 1
            if first_no in actual_top4:
                d_top4 += 1
            if set(pred_top3) & actual_top3:
                d_any += 1

            # ROI: bet $10 on first pick to WIN
            d_win_bet += 10
            if actual_winner and first_no == actual_winner["horse_no"]:
                div_key = (race_no, first_no)
                d_win_ret += win_divs.get(div_key, 0) * 10

            # ROI: bet $10 on first pick to PLACE
            d_place_bet += 10
            if first_no in {r["horse_no"] for r in race_data["results"] if r.get("placing", 99) <= 3}:
                div_key = (race_no, first_no)
                d_place_ret += place_divs.get(div_key, 0) * 10

            # Venue/dist tracking
            v = race_data["race"]["venue"]
            dist = race_data["race"]["distance"]
            if dist <= 1200:
                bucket = "短"
            elif dist <= 1650:
                bucket = "中"
            else:
                bucket = "长"
            by_venue[v]["races"] += 1
            by_dist[bucket]["races"] += 1
            if first_no == (actual_winner["horse_no"] if actual_winner else None):
                by_venue[v]["won"] += 1
                by_dist[bucket]["won"] += 1
            if first_no in actual_top3:
                by_venue[v]["top3"] += 1
                by_dist[bucket]["top3"] += 1

        total_races += d_races
        first_won += d_won
        first_top3 += d_top3
        first_top4 += d_top4
        top3_any += d_any
        total_win_bet += d_win_bet
        total_win_return += d_win_ret
        total_place_bet += d_place_bet
        total_place_return += d_place_ret

        win_pct = d_won / d_races * 100 if d_races else 0
        top3_pct = d_top3 / d_races * 100 if d_races else 0
        win_roi = (d_win_ret - d_win_bet) / d_win_bet * 100 if d_win_bet else 0
        date_results.append({
            "date": test_date, "races": d_races,
            "first_won_pct": round(win_pct, 1),
            "first_top3_pct": round(top3_pct, 1),
            "win_roi_pct": round(win_roi, 1),
        })
        print(f"  {test_date}: {d_races}R  win={win_pct:.0f}%  top3={top3_pct:.0f}%  winROI={win_roi:+.0f}%")

    # Restore original weights
    if WF_BAK.exists():
        shutil.copy(WF_BAK, WEIGHTS_PATH)
        WF_BAK.unlink()

    # Restore static stats files
    if args.no_stats:
        for _name, _bak in _stats_backups.items():
            if _bak and _bak.exists():
                shutil.copy(_bak, Path(f"data/{_name}.json"))
                _bak.unlink()

    # Summary
    if total_races == 0:
        print("\nNo races to evaluate (all dates skipped).")
        return
    print(f"\n{'='*60}")
    print(f"WALK-FORWARD SUMMARY ({total_races} races)")
    print(f"{'='*60}")
    print(f"首选夺冠率: {first_won/total_races*100:.1f}%")
    print(f"首选入三甲率: {first_top3/total_races*100:.1f}%")
    print(f"首选入前四率: {first_top4/total_races*100:.1f}%")
    print(f"前三至少中一: {top3_any/total_races*100:.1f}%")
    print(f"WIN ROI: {total_win_return-total_win_bet:+.0f} / {total_win_bet:.0f} = {(total_win_return/total_win_bet-1)*100:+.1f}%")
    print(f"PLACE ROI: {total_place_return-total_place_bet:+.0f} / {total_place_bet:.0f} = {(total_place_return/total_place_bet-1)*100:+.1f}%")

    print(f"\n按场地:")
    for v in sorted(by_venue):
        d = by_venue[v]
        if d["races"]:
            print(f"  {v}: {d['races']}R  win={d['won']/d['races']*100:.1f}%  top3={d['top3']/d['races']*100:.1f}%")

    print(f"\n按路程:")
    for v in ["短", "中", "长"]:
        d = by_dist[v]
        if d["races"]:
            print(f"  {v}: {d['races']}R  win={d['won']/d['races']*100:.1f}%  top3={d['top3']/d['races']*100:.1f}%")

    # Save detailed results
    output = {
        "total_races": total_races,
        "first_won_pct": round(first_won / total_races * 100, 1) if total_races else 0,
        "first_top3_pct": round(first_top3 / total_races * 100, 1) if total_races else 0,
        "first_top4_pct": round(first_top4 / total_races * 100, 1) if total_races else 0,
        "top3_any_pct": round(top3_any / total_races * 100, 1) if total_races else 0,
        "win_roi_pct": round((total_win_return / total_win_bet - 1) * 100, 1) if total_win_bet else 0,
        "place_roi_pct": round((total_place_return / total_place_bet - 1) * 100, 1) if total_place_bet else 0,
        "by_venue": {v: {"races": d["races"], "win_pct": round(d["won"]/d["races"]*100, 1) if d["races"] else 0, "top3_pct": round(d["top3"]/d["races"]*100, 1) if d["races"] else 0} for v, d in by_venue.items()},
        "by_distance": {v: {"races": d["races"], "win_pct": round(d["won"]/d["races"]*100, 1) if d["races"] else 0, "top3_pct": round(d["top3"]/d["races"]*100, 1) if d["races"] else 0} for v, d in by_dist.items()},
        "by_date": date_results,
    }
    suffix = ""
    if args.no_odds: suffix += "_no_odds"
    if args.no_tune: suffix += "_no_tune"
    if args.no_stats: suffix += "_no_stats"
    out_path = Path(f"data/walk_forward_results{suffix}.json")
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved: {out_path}")


if __name__ == "__main__":
    main()