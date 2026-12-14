"""R1-R6 盲测: 从HKJC实时抓取排位表+赔率，跑 predict_race()"""
import sys, os
sys.path.insert(0, '.')
sys.stdout.reconfigure(encoding='utf-8')

from src.hkjc_agent.analyzer import predict_race

RACE_DATE = "2026-12-06"
COURSE = "ST"

for rn in range(1, 7):
    try:
        race, analysis, odds, result = predict_race(
            race_date=RACE_DATE,
            course=COURSE,
            race_no=rn,
            odds_source="stheadline",
            refresh_racecard=True,
            fetch_tips=True,
            save=False,
        )
        
        sorted_h = sorted(analysis.horse_analyses, key=lambda h: h.win_score, reverse=True)
        top4 = sorted_h[:4]
        
        print(f"\n{'='*50}")
        print(f"R{rn}  {race.race_name}")
        print(f"{race.distance}M  {race.surface}  {race.class_level or ''}")
        if race.going:
            print(f"场地: {race.going}")
        print(f"{'='*50}")
        
        # 从 race.entries 查评分/档位/赔率
        entry_map = {e.horse_no: e for e in race.entries}
        
        for i, h in enumerate(top4):
            tag = ["首选", "次选", "三选", "四选"][i]
            e = entry_map.get(h.horse_no)
            extra = []
            if e:
                if e.rating:
                    extra.append(f"评分{e.rating}")
                if e.draw:
                    extra.append(f"档{e.draw}")
                if e.win_odds:
                    extra.append(f"赔率{e.win_odds}")
            extra_str = "  ".join(extra)
            print(f"  {tag}: {h.horse_no}号 {h.horse_name}  独赢{h.win_score:.0f}分  {extra_str}")
        
        if odds:
            print(f"  赔率时间: {odds.get('last_update', '?')}")
            
    except Exception as e:
        print(f"\nR{rn} 失败: {e}")
        import traceback
        traceback.print_exc()

print(f"\n{'='*50}")
print("R1-R6 盲测完成")