import sys
sys.path.insert(0, 'src')
from hkjc_agent.analyzer import predict_race
from hkjc_agent.scoring import analyze_horse, _BASE_TAG_POINTS

race, analysis, odds, _ = predict_race(
    '2026-11-25', 'HV', 6,
    refresh_racecard=False, fetch_tips=False, save=False, verbose=False,
)

print('Base 近况稳定:', _BASE_TAG_POINTS.get('近况稳定'))

# Check if any horse has 近况稳定 tag
for h in analysis.horse_analyses:
    if '近况稳定' in (h.positive_tags or []):
        print(f'{h.horse_name}: score={h.win_score:.1f}, has 近况稳定 tag')
        break
else:
    print('No horse has 近况稳定 tag!')

# Also check SAME TO YOU from R5 since that had high score
race5, analysis5, _, _ = predict_race(
    '2026-11-25', 'HV', 5,
    refresh_racecard=False, fetch_tips=False, save=False, verbose=False,
)
h = next((x for x in analysis5.horse_analyses if x.horse_name == 'SAME TO YOU'), None)
if h:
    print(f'\nSAME TO YOU: score={h.win_score:.1f}')
    print(f'  pos tags: {h.positive_tags}')
    # Now compute what each tag contributes
    from hkjc_agent.scoring import _load_scenario_weights
    weights = _load_scenario_weights(race5)
    total = 0
    for tag in (h.positive_tags or []):
        from hkjc_agent.scoring import _tag_point
        pt = _tag_point(tag, weights)
        print(f'  {tag}: {pt}')
        total += pt
    print(f'  Tag total: {total}')