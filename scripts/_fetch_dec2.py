"""Fetch race list, racecards, and results for 2026-12-02 HV."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from hkjc_agent.scrapers.racecard import fetch_race_list, fetch_racecard
from hkjc_agent.scrapers.results import fetch_results

DATE = "2026-12-02"
COURSE = "HV"

# Step 1: Get race list
print(f"Fetching race list for {DATE} {COURSE}...")
try:
    race_list = fetch_race_list(race_date=DATE, course=COURSE, refresh=True)
    races = race_list.get("races", [])
    print(f"Found {len(races)} races")
    for r in races:
        print(f"  R{r.get('race_no')}: {r.get('race_name', '?')} | {r.get('distance')}m | class {r.get('class_level', '?')}")
except Exception as e:
    print(f"Race list ERROR: {e}")
    # Try to guess: HV usually has 8-9 races
    races = [{"race_no": i} for i in range(1, 10)]
    print("Falling back to guess: 9 races")

# Step 2: Fetch racecards
print("\nFetching racecards...")
for r in races:
    rn = r.get("race_no", r if isinstance(r, int) else 0)
    try:
        race = fetch_racecard(race_date=DATE, course=COURSE, race_no=rn, refresh=True)
        print(f"  R{rn}: {len(race.entries)} horses OK")
    except Exception as e:
        print(f"  R{rn}: FAILED - {e}")

# Step 3: Fetch results
print("\nFetching results...")
for r in races:
    rn = r.get("race_no", r if isinstance(r, int) else 0)
    try:
        results, status = fetch_results(DATE, COURSE, rn, refresh=True)
        print(f"  R{rn}: {len(results)} results - {status[:50]}")
        if results:
            wn = results[0].get("horse_name", "?")
            print(f"    Winner: {wn} (No.{results[0].get('horse_no')})")
    except Exception as e:
        print(f"  R{rn}: FAILED - {e}")

print("\nDone.")