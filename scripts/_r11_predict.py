#!/usr/bin/env python
"""手动跑 R11 预测"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.hkjc_agent.analyzer import predict_race

race, analysis, odds_provider, result = predict_race(
    race_date='2026-12-06',
    course='ST',
    race_no=11,
    odds_source='stheadline',
    refresh_racecard=False,
    fetch_tips=False,
    save=True,
)

print(f'Success: {len(race.horses)} horses')
scores = sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
for i, h in enumerate(scores[:4]):
    tag = ['*',' ',' ',' '][i]
    print(f"  {tag} {i+1}. #{h.horse_no} {h.horse_name}  {h.win_score:.1f}")