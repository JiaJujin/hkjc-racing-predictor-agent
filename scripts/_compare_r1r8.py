"""对比 R1-R8 预测 vs 实际赛果"""
import sys, os, json
sys.path.insert(0, '.')
sys.stdout.reconfigure(encoding='utf-8')

from src.hkjc_agent.scrapers.results import fetch_results

DATE = "2026-12-06"
COURSE = "ST"

for rn in range(1, 9):
    try:
        results, source = fetch_results(DATE, COURSE, rn, refresh=True)
    except Exception as e:
        print(f"R{rn}: 赛果获取失败 - {e}")
        continue
    
    if not results:
        print(f"R{rn}: 无赛果数据")
        continue
    
    winner = results[0]
    
    # Find prediction
    pred_files = [f for f in os.listdir('data/predictions') if f.startswith(f'{DATE}_R{rn}_')]
    if pred_files:
        with open(f'data/predictions/{pred_files[-1]}', encoding='utf-8') as f:
            pred = json.load(f)
        scores = pred.get('analysis', {}).get('scores', [])
        top4 = sorted(scores, key=lambda x: x.get('win_score', 0), reverse=True)[:4]
        top4_nos = [h['horse_no'] for h in top4]
        
        win_hit = winner['horse_no'] == top4_nos[0]
        top4_hit = winner['horse_no'] in top4_nos
        mark = "[HIT]" if win_hit else ("[TOP4]" if top4_hit else "[MISS]")
    else:
        mark = "[N/A]"
        top4_nos = []
    
    print(f"R{rn}: {mark} 冠军 #{winner['horse_no']} {winner['horse_name']} (赔率{winner['win_odds']})  |  预测Top4: {top4_nos}")

print(f"\n{source}")