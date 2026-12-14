"""Check R9 all horses"""
import json, glob

files = sorted(glob.glob('data/predictions/2026-12-06_R9_*.json'))
with open(files[-1], encoding='utf-8') as f:
    data = json.load(f)

scores = data.get('scores', data.get('horse_analyses', []))
for h in sorted(scores, key=lambda x: x.get('win_score', 0), reverse=True):
    mark = ">>>" if h['horse_no'] == 5 else "   "
    print(f"{mark} #{h['horse_no']:2d} {h['horse_name']:<25s} win={h.get('win_score','?'):.0f}  {h.get('short_reason','')}")