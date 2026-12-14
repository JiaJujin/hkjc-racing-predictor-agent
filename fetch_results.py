import sys
sys.path.insert(0, 'src')
from hkjc_agent.scrapers.results import fetch_results
import json

races = []
for r in range(1, 10):
    try:
        results, status = fetch_results('2026-11-25', 'HV', r, refresh=True)
        races.append({'race_no': r, 'results': results, 'status': status})
        print(f"R{r}: {status}")
        top3 = []
        for res in results[:3]:
            line = f"  {res['placing']}. #{res['horse_no']} {res['horse_name']}"
            top3.append(line)
        for line in top3:
            print(line)
    except Exception as e:
        races.append({'race_no': r, 'results': [], 'status': str(e)})
        print(f"R{r}: ERROR - {e}")

with open('data/results_20261125.json', 'w', encoding='utf-8') as f:
    json.dump(races, f, ensure_ascii=False, indent=2)
print('Saved to data/results_20261125.json')