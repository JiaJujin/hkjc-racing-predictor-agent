import sys, json
sys.path.insert(0, 'src')
from hkjc_agent.scoring import _load_scenario_weights, _BASE_TAG_POINTS

# R6 is HV, 1200m - check what class it is
# Let's check all 9 race scenarios
wj = json.load(open('data/scoring_weights.json', encoding='utf-8'))
weights_all = wj.get('weights', {})

# Look at the actual scoring computation for a horse
# Let's trace through _compute_tag_scores using real tags
from hkjc_agent.analyzer import predict_race

race, analysis, odds, _ = predict_race(
    '2026-11-25', 'HV', 6,
    refresh_racecard=False, fetch_tips=False, save=False, verbose=False,
)

key = f'{race.venue}|{race.surface}|{race.distance}|{race.class_level}'
print(f'R6 scenario: {key}')
print(f'In weights.json: {key in weights_all}')

if key in weights_all:
    w = weights_all[key]
    print(f'  draw_pos={w.get("档位配合跑法", "?")}')
    print(f'  draw_neg={w.get("档位有隐患", "?")}')
else:
    print(f'  NOT FOUND')

# Now check what _load_scenario_weights returns
scenario_w = _load_scenario_weights(race)
print(f'\nLoaded scenario weights for draw_pos: {scenario_w.get("档位配合跑法", "NOT FOUND")}')
print(f'Base tag points for draw_pos: {_BASE_TAG_POINTS.get("档位配合跑法")}')

# Now check: does the first horse have 档位配合跑法 tag?
h = analysis.horse_analyses[0]
print(f'\nTop horse: {h.horse_name} score={h.win_score:.1f}')
print(f'  pos tags: {h.positive_tags}')
print(f'  risk tags: {h.risk_tags}')

# Now compute what score this tag contributes
# The _tag_point function uses scenario weights first, then base, then 0
# Let's trace the actual scoring
from hkjc_agent.scoring import _tag_point
for tag in (h.positive_tags or []):
    pt = _tag_point(tag, scenario_w)
    if pt != 0:
        print(f'  tag "{tag}" = {pt} pts')