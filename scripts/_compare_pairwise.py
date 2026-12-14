"""Re-run R1-R8 with pairwise adjustments, compare against original predictions."""
import sys, json
sys.stderr.reconfigure(encoding='utf-8')

from src.hkjc_agent.analyzer import predict_race

changes = []
summaries = []

for r in range(1, 9):
    try:
        race, analysis, odds, save = predict_race(
            '2026-12-06', 'ST', r,
            odds_source='cache',
            refresh_racecard=False,
            fetch_tips=False,
            save=False,
        )
    except Exception as exc:
        print(f"R{r}: ERROR {exc}")
        continue

    # Original prediction (load from file)
    orig_path = None
    import glob as g
    for f in sorted(g.glob(f'data/predictions/2026-12-06_R{r}_*.json'), reverse=True):
        orig_path = f
        break

    orig_top4 = []
    if orig_path:
        orig = json.loads(open(orig_path, encoding='utf-8').read())
        orig_top4 = [(s['horse_no'], s['horse_name'], s['win_score']) for s in orig['analysis']['scores'][:4]]

    new_top4 = [(h.horse_no, h.horse_name, h.win_score)
                for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)[:4]]

    changed = orig_top4 != new_top4
    if changed:
        changes.append(r)

    print(f"\nR{r}: {'CHANGED' if changed else 'same'}")
    print(f"  Before: {', '.join(f'#{n} {name}({s})' for n, name, s in orig_top4)}")
    print(f"  After:  {', '.join(f'#{n} {name}({s})' for n, name, s in new_top4)}")

print(f"\n=== Summary: {len(changes)} races changed: {changes}")