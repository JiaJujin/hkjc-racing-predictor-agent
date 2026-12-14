import sys
sys.path.insert(0, 'src')
from hkjc_agent.analyzer import predict_race

race, analysis, odds, save_result = predict_race(
    '2026-11-25', 'HV', 1,
    refresh_racecard=False, fetch_tips=False, save=False,
)

import json

# Check running styles
print("=== R1 跑法覆盖率 ===")
styles = [(e.horse_name, e.running_style) for e in race.entries]
filled = sum(1 for _, s in styles if s)
print(f"已填: {filled}/{len(styles)}")
for name, style in styles:
    print(f"  {name}: {style or 'N/A'}")

# Check score distribution
print("\n=== R1 评分分布（新） ===")
scores = [(h.horse_name, h.win_score) for h in analysis.horse_analyses]
scores.sort(key=lambda x: -x[1])
for name, s in scores:
    bar = '#' * int(s / 2)
    print(f"  {name:25s}: {s:5.1f} {bar}")

# Check place Q ranking
print("\n=== R1 位置Q前三（新） ===")
if analysis.place_q_ranking:
    for h in analysis.place_q_ranking[:3]:
        from hkjc_agent.scoring import _horse_profile
        print(f"  {h.horse_name}: {h.win_score:.1f} 分 profile={_horse_profile(h)}")
else:
    print("  无位置Q排名")

# Compare with old prediction
print("\n=== 旧预测前三 ===")
old = json.loads(open('data/predictions/2026-11-25_R1_20261125_183241.json', encoding='utf-8').read())
for s in old['analysis']['scores'][:3]:
    print(f"  {s['horse_name']}: {s['win_score']:.1f} 分")

# Actual result
print("\n=== 实际赛果前三 ===")
results = json.loads(open('data/results_20261125.json', encoding='utf-8').read())
r1 = [r for r in results if r['race_no'] == 1][0]
for res in r1['results'][:3]:
    print(f"  {res['placing']}. {res['horse_name']}")