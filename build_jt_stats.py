"""构建 recent_jockey_stats.json 和 recent_trainer_stats.json

从天喜赛马数据库 results CSV 中计算骑师/练马师近期胜率。
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

BASE = Path("data")
TIANXI_DIR = BASE / "tianxi_raw"
OUT_JOCKEY = BASE / "recent_jockey_stats.json"
OUT_TRAINER = BASE / "recent_trainer_stats.json"


def main():
    jockey_rides: dict[str, int] = defaultdict(int)
    jockey_wins: dict[str, int] = defaultdict(int)
    trainer_runners: dict[str, int] = defaultdict(int)
    trainer_wins: dict[str, int] = defaultdict(int)

    files = sorted(TIANXI_DIR.glob("results_*.csv"))
    print(f"Processing {len(files)} tianxi results CSVs...", file=sys.stderr)

    for path in files:
        try:
            with open(path, encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    jockey = (row.get("jockey") or "").strip()
                    trainer = (row.get("trainer") or "").strip()
                    place = (row.get("place") or "").strip()

                    if not jockey or not trainer:
                        continue

                    jockey_rides[jockey] += 1
                    trainer_runners[trainer] += 1

                    if place == "1":
                        jockey_wins[jockey] += 1
                        trainer_wins[trainer] += 1
        except Exception as exc:
            print(f"  Skip {path.name}: {exc}", file=sys.stderr)
            continue

    print(f"Parsed: {len(jockey_rides)} jockeys, {len(trainer_runners)} trainers", file=sys.stderr)

    # Compute rates
    jockey_stats = {}
    for name, rides in jockey_rides.items():
        wins = jockey_wins.get(name, 0)
        jockey_stats[name] = {
            "rides": rides,
            "wins": wins,
            "win_rate_14d": round(wins / rides, 4) if rides > 0 else 0,
        }

    trainer_stats = {}
    for name, runners in trainer_runners.items():
        wins = trainer_wins.get(name, 0)
        trainer_stats[name] = {
            "runners": runners,
            "wins": wins,
            "win_rate_14d": round(wins / runners, 4) if runners > 0 else 0,
        }

    # Save
    OUT_JOCKEY.write_text(
        json.dumps(jockey_stats, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    OUT_TRAINER.write_text(
        json.dumps(trainer_stats, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"Saved: {len(jockey_stats)} jockeys → {OUT_JOCKEY}", file=sys.stderr)
    print(f"Saved: {len(trainer_stats)} trainers → {OUT_TRAINER}", file=sys.stderr)

    # Top performers
    top_j = sorted(jockey_stats.items(), key=lambda x: (-x[1]["rides"]))[:10]
    print("\nMost rides:", file=sys.stderr)
    for name, s in top_j:
        wr = s["win_rate_14d"]
        print(f"  {name:12s}: {s['wins']:3d}/{s['rides']:4d} = {wr:.1%}", file=sys.stderr)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    main()