"""Download Tianxi CSV files for bulk conversion."""
import urllib.request
import json
import os
from pathlib import Path

DATA_DIR = Path("data/tianxi_raw")
DATA_DIR.mkdir(parents=True, exist_ok=True)

def download_file(url, dest):
    if dest.exists():
        return True
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as r:
            dest.write_bytes(r.read())
        return True
    except Exception as e:
        print(f"  FAIL: {url} - {e}")
        return False

# Get file list from GitHub API (2026 only first for speed)
years = ['2026', '2025', '2024']
total = 0
downloaded = 0

for year in years:
    api_url = f"https://api.github.com/repos/sleepingarhat/tianxi-database/contents/data/{year}"
    try:
        req = urllib.request.Request(api_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as r:
            files = json.loads(r.read().decode())
    except Exception as e:
        print(f"Skip {year}: {e}")
        continue
    
    results_files = [f for f in files if f['name'].startswith('results_')]
    total += len(results_files)
    print(f"\n{year}: {len(results_files)} files")
    
    for f in results_files:
        dest = DATA_DIR / f['name']
        url = f['download_url']
        if download_file(url, dest):
            downloaded += 1
            if downloaded % 20 == 0:
                print(f"  {downloaded}/{total} downloaded...")

print(f"\nDone! {downloaded}/{total} files saved to {DATA_DIR}")