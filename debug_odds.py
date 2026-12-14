import sys
sys.path.insert(0, 'src')
from hkjc_agent.analyzer import predict_race

race, analysis, odds, _ = predict_race(
    '2026-11-25', 'HV', 7,
    refresh_racecard=False, fetch_tips=False, save=False, verbose=False,
)

print('=== Odds data ===')
print(f'Type: {type(odds)}')
if isinstance(odds, list):
    print(f'Len: {len(odds)}')
    for o in odds[:3]:
        print(f'  {o}')
else:
    print(f'Odds: {odds}')

print('\n=== Race entries win_odds ===')
for e in race.entries[:5]:
    print(f'  {e.horse_name}: win_odds={e.win_odds}, place_odds={e.place_odds}')

# Check market adjustment for HERO MASTERMIND
print('\n=== Market adjustment for HERO MASTERMIND ===')
from hkjc_agent.market import compute_market_adjustment
h = next((e for e in race.entries if 'HERO' in e.horse_name), None)
if h:
    print(f'  win_odds={h.win_odds}')
    ma = compute_market_adjustment(h, 47.3, race.entries)
    print(f'  category={ma.category}')
    print(f'  adjustment={ma.adjustment}')
    print(f'  tags={ma.tags}')