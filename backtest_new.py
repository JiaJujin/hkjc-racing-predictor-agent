import sys, json
sys.path.insert(0, 'src')
from hkjc_agent.analyzer import predict_race
from hkjc_agent.scoring import _horse_profile

results = json.loads(open('data/results_20261125.json', encoding='utf-8').read())
actuals = {r['race_no']: r['results'] for r in results}

total_races = 0
win_hits = 0       # 首选=冠军
place3_hits = 0    # 首选在前三
pq_hits = 0        # 位置Q命中(前三中有>=2匹在前三)

print("=" * 70)
print("场次 | 首选(新)           | 评分  | 实际冠军          | 首选成绩 | 位置Q命中")
print("-" * 70)

for r in range(1, 10):
    try:
        race, analysis, odds, _ = predict_race(
            '2026-11-25', 'HV', r,
            refresh_racecard=False, fetch_tips=False, save=False, verbose=False,
        )
    except Exception as e:
        print(f"R{r}: ERROR {e}")
        continue

    total_races += 1
    std_ranking = sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
    pq_ranking = analysis.place_q_ranking or std_ranking

    top1 = std_ranking[0]
    pq_top3 = pq_ranking[:3]

    # Actual top 3
    act = actuals.get(r, [])
    act_top3 = set()
    act_winner = ""
    for a in act[:3]:
        act_top3.add(a['horse_name'])
        if a['placing'] == 1:
            act_winner = a['horse_name']

    # Hit checks
    if top1.horse_name == act_winner:
        win_hits += 1
        win_mark = "WIN"
    elif top1.horse_name in act_top3:
        place3_hits += 1
        win_mark = "PLACE"
    else:
        win_mark = "MISS"

    # PQ check: at least 2 of pq_top3 in actual top 3
    pq_in_top3 = sum(1 for h in pq_top3 if h.horse_name in act_top3)
    if pq_in_top3 >= 2:
        pq_hits += 1
        pq_mark = "HIT"
    else:
        pq_mark = f"{pq_in_top3}/3"

    print(f" R{r}  | {top1.horse_name:18s} | {top1.win_score:5.1f} | {act_winner:18s} | {win_mark:5s} | {pq_mark:5s}")

print("-" * 70)
print(f"总结 ({total_races}场):")
print(f"  首选=冠军: {win_hits}/{total_races} ({win_hits/total_races*100:.0f}%)")
print(f"  首选在前三: {win_hits+place3_hits}/{total_races} ({(win_hits+place3_hits)/total_races*100:.0f}%)")
print(f"  位置Q命中: {pq_hits}/{total_races} ({pq_hits/total_races*100:.0f}%)")

# Comparison with old predictions
print("\n=== 旧系统对比 ===")
old_win = old_place3 = old_pq = 0
for r in range(1, 10):
    try:
        old_files = [
            f for f in ['data/predictions/2026-11-25_R' + str(r) + '_20261125_183241.json',
                       'data/predictions/2026-11-25_R2_20261125_185540.json',
                       'data/predictions/2026-11-25_R3_20261125_192543.json',
                       'data/predictions/2026-11-25_R4_20261125_195541.json',
                       'data/predictions/2026-11-25_R5_20261125_203609.json',
                       'data/predictions/2026-11-25_R6_20261125_223352.json',
                       'data/predictions/2026-11-25_R7_20261125_213414.json',
                       'data/predictions/2026-11-25_R8_20261125_222043.json',
                       'data/predictions/2026-11-25_R9_20261125_225541.json']
            if 'R' + str(r) + '_' in f
        ]
        if not old_files:
            continue
        old = json.loads(open(old_files[0], encoding='utf-8').read())
        old_scores = old['analysis']['scores']
        old_top1 = old_scores[0]
        old_top3_names = {s['horse_name'] for s in old_scores[:3]}
        act = actuals.get(r, [])
        act_top3 = set(a['horse_name'] for a in act[:3])
        act_winner = next((a['horse_name'] for a in act if a['placing'] == 1), '')

        if old_top1['horse_name'] == act_winner:
            old_win += 1
        elif old_top1['horse_name'] in act_top3:
            old_place3 += 1
        if sum(1 for n in old_top3_names if n in act_top3) >= 2:
            old_pq += 1
    except Exception:
        pass

print(f"  旧-首选=冠军: {old_win}/{total_races} ({old_win/total_races*100:.0f}%)")
print(f"  旧-首选在前三: {old_win+old_place3}/{total_races} ({(old_win+old_place3)/total_races*100:.0f}%)")
print(f"  旧-位置Q命中: {old_pq}/{total_races} ({old_pq/total_races*100:.0f}%)")