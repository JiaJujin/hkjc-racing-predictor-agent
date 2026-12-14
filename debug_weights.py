import sys, json
sys.path.insert(0, 'src')
from hkjc_agent.scoring import _load_scenario_weights, _BASE_TAG_POINTS
from hkjc_agent.models import Race

race_data = json.load(open('data/cache/racecard_2026-11-25_HV_R6.json', encoding='utf-8'))
race = Race.from_dict(race_data)
key = f'{race.venue}|{race.surface}|{race.distance}|{race.class_level}'
print(f'Scenario key: {key}')

weights = _load_scenario_weights(race)
dw = weights.get('档位配合跑法', 'NOT FOUND')
dn = weights.get('档位有隐患', 'NOT FOUND')
print(f'draw tag in weights: {dw}')
print(f'draw neg in weights: {dn}')
print(f'base draw tag: {_BASE_TAG_POINTS.get("档位配合跑法")}')
print(f'base draw neg: {_BASE_TAG_POINTS.get("档位有隐患")}')

wj = json.load(open('data/scoring_weights.json', encoding='utf-8'))
if key in wj.get('weights', {}):
    w = wj['weights'][key]
    print(f'weights.json[{key}]: draw_pos={w.get("档位配合跑法", "?")}')
else:
    print(f'{key} NOT in weights.json')
    hv1200keys = [k for k in wj.get('weights', {}).keys() if '跑马地' in k and '1200' in k]
    print(f'HV 1200 keys: {hv1200keys[:5]}')