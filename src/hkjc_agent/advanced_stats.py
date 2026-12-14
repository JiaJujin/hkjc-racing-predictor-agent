"""Build advanced stats: weight change, jockey/trainer recent form.

Reads all Tianxi results CSVs and computes per-race:
  - weight_change: current weight vs previous race weight
  - jockey_win_rate_14d: jockey's win rate in last 14 days
  - trainer_win_rate_14d: trainer's win rate in last 14 days

Output: data/advanced_stats.json — keyed by (date, race_no, horse_no)
"""

import csv, json
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timedelta

TIANXI_RAW = Path("data/tianxi_raw")
OUTPUT = Path("data/advanced_stats.json")


def load_all_races():
    """Load all race data sorted by date."""
    all_rows = []
    for fp in sorted(TIANXI_RAW.glob("results_*.csv")):
        with open(fp, "r", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                hn = row["horse_no"].strip()
                if not hn.isdigit(): continue
                w = row.get("declared_wt_lbs", "").strip()
                all_rows.append({
                    "date": row["date"],
                    "race_no": int(row["race_no"]),
                    "horse_no": int(hn),
                    "horse_name": row["horse_name"].strip(),
                    "jockey": row.get("jockey", "").strip(),
                    "trainer": row.get("trainer", "").strip(),
                    "weight": int(w) if w.isdigit() else None,
                    "place": int(row["place"]) if row.get("place", "").strip().isdigit() else None,
                })
    all_rows.sort(key=lambda x: (x["date"], x["race_no"]))
    return all_rows


def build_stats(rows):
    """Build per-race stats: weight_change, jockey/trainer rolling win rates."""
    stats = {}
    weight_history = {}  # horse_name -> last weight
    jockey_rides = defaultdict(list)  # jockey -> [(date, won)]
    trainer_rides = defaultdict(list)

    for i, r in enumerate(rows):
        if i % 5000 == 0:
            print(f"  processing row {i}/{len(rows)}...")

        date = r["date"]
        key = f"{date}_{r['race_no']}_{r['horse_no']}"
        name = r["horse_name"]
        jockey = r["jockey"]
        trainer = r["trainer"]
        weight = r["weight"]
        won = 1 if r["place"] == 1 else 0

        # Weight change
        weight_change = None
        if name in weight_history and weight:
            weight_change = weight - weight_history[name]
        if weight:
            weight_history[name] = weight

        # Jockey recent form (14 days)
        cutoff = (datetime.strptime(date, "%Y-%m-%d") - timedelta(days=14)).strftime("%Y-%m-%d")
        jockey_wins = sum(1 for d, w in jockey_rides[jockey] if d >= cutoff and w)
        jockey_rides[jockey].append((date, won))
        jockey_total = sum(1 for d, _ in jockey_rides[jockey] if d >= cutoff)
        jockey_rate = round(jockey_wins / jockey_total, 3) if jockey_total >= 3 else None

        # Trainer recent form
        trainer_wins = sum(1 for d, w in trainer_rides[trainer] if d >= cutoff and w)
        trainer_rides[trainer].append((date, won))
        trainer_total = sum(1 for d, _ in trainer_rides[trainer] if d >= cutoff)
        trainer_rate = round(trainer_wins / trainer_total, 3) if trainer_total >= 3 else None

        stats[key] = {
            "weight_change": weight_change,
            "jockey_win_rate_14d": jockey_rate,
            "trainer_win_rate_14d": trainer_rate,
        }

    return stats


def main():
    print("Loading all races...")
    rows = load_all_races()
    print(f"Loaded {len(rows)} race entries")

    print("Building stats...")
    stats = build_stats(rows)
    print(f"Computed stats for {len(stats)} entries")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(stats, ensure_ascii=False), encoding="utf-8")
    print(f"Saved to {OUTPUT}")

    # Show some stats
    print("\nSample stats:")
    for k, v in list(stats.items())[:5]:
        if v["weight_change"] is not None:
            print(f"  {k}: wt_change={v['weight_change']:+d}  j_rate={v['jockey_win_rate_14d']}  t_rate={v['trainer_win_rate_14d']}")

    # Summary
    wt_changes = [v["weight_change"] for v in stats.values() if v["weight_change"] is not None]
    jr = [v["jockey_win_rate_14d"] for v in stats.values() if v["jockey_win_rate_14d"] is not None]
    tr = [v["trainer_win_rate_14d"] for v in stats.values() if v["trainer_win_rate_14d"] is not None]
    print(f"\nWeight changes: {len(wt_changes)} entries, range {min(wt_changes)} to {max(wt_changes)}")
    print(f"Jockey rates: {len(jr)} entries, range {min(jr):.2f} to {max(jr):.2f}")
    print(f"Trainer rates: {len(tr)} entries, range {min(tr):.2f} to {max(tr):.2f}")


if __name__ == "__main__":
    main()