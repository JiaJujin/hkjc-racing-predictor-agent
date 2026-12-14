"""补跑 R1-R6 预测 — 用 on.cc 赔率（缓存）"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.hkjc_agent.analyzer import predict_race

for race_no in range(1, 7):
    print(f"\n{'='*40}")
    print(f"R{race_no}...")
    try:
        race, analysis, odds, result = predict_race(
            race_date='2026-12-06', course='ST', race_no=race_no,
            odds_source='oncc', refresh_racecard=False, fetch_tips=False,
            save=True, verbose=True,
        )
        scores = sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
        print(f"  >> {len(race.entries)}匹马, 首选 #{scores[0].horse_no} {scores[0].horse_name} {scores[0].win_score:.1f}")
    except Exception as e:
        print(f"  失败: {e}")