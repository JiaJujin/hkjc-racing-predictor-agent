import urllib.request, json
from pathlib import Path

DATA_DIR = Path("data/tianxi_raw")
DATA_DIR.mkdir(parents=True, exist_ok=True)

years = ['2023', '2024', '2025', '2026']

total_ok = 0
total_all = 0

for year in years:
    api_url = f"https://api.github.com/repos/sleepingarhat/tianxi-database/contents/data/{year}"
    try:
        req = urllib.request.Request(api_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as r:
            files = json.loads(r.read().decode())
    except Exception as e:
        print(f"SKIP {year}: {e}")
        continue
    
    results = [f for f in files if f['name'].startswith('results_')]
    print(f"{year}: {len(results)} files")
    
    ok = 0
    for f in results:
        dest = DATA_DIR / f['name']
        if dest.exists():
            ok += 1
            continue
        try:
            req2 = urllib.request.Request(f['download_url'], headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req2, timeout=20) as r2:
                dest.write_bytes(r2.read())
            ok += 1
        except Exception:
            pass
    
    total_ok += ok
    total_all += len(results)
    print(f"  downloaded: {ok}/{len(results)}")

print(f"\nDone: {total_ok}/{total_all} across {len(years)} years")