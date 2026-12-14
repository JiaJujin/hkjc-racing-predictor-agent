"""Debug pairwise adjustments for R10."""
import sys
sys.stderr.reconfigure(encoding='utf-8')

from src.hkjc_agent.scrapers.racecard import fetch_racecard
from src.hkjc_agent.scoring import analyze_horse
from src.hkjc_agent.head_to_head import pairwise_adjustment, lookup_h2h

race = fetch_racecard('2026-12-06', 'ST', 10, refresh=False)
print("Race entries:")
for e in race.entries[:4]:
    print(f"  #{e.horse_no} [{e.horse_name}] j=[{e.jockey}] t=[{e.trainer}]")

# Score each horse
analyses = [analyze_horse(race, h, all_entries=race.entries) for h in race.entries]
sorted_a = sorted(analyses, key=lambda x: x.win_score, reverse=True)

print("\nTop 6:")
for a in sorted_a[:6]:
    print(f"  #{a.horse_no} {a.horse_name}: {a.win_score}")

# Check pairwise
adj = pairwise_adjustment(analyses, race.entries)
print(f"\nPairwise adjustments: {len(adj)}")
for a, b, v in adj:
    print(f"  {a} vs {b}: adj={v}")

# Check H2H directly on top 3 pairs
for i in range(len(sorted_a)):
    for j in range(i+1, min(i+2, len(sorted_a))):
        a = sorted_a[i]
        b = sorted_a[j]
        gap = a.win_score - b.win_score
        dom = lookup_h2h(a.horse_name, b.horse_name)
        print(f"\n  {a.horse_name} vs {b.horse_name} (gap={gap:.1f}): h2h={dom}")