"""
12月2日 HV 盲测预测 — 使用评分库补全数据 v2
从赛果HTML提取马匹，用历史评分库填补 rating 和 recent_runs，然后调用 analyze_race()
"""
import sys
sys.path.insert(0, 'src')

import json
import os
import re
import glob
from hkjc_agent.scrapers.racecard import (_clean_cell, _to_int, _parse_date_venue_time,
    _parse_race_title, _parse_surface_course_distance, _parse_class_level)
from hkjc_agent.models import Race, HorseEntry
from hkjc_agent.analyzer import analyze_race

def load_rating_db(path="data/horse_rating_db.json"):
    with open(path, encoding='utf-8') as f:
        return json.load(f)

def build_race_from_results(html: str, rating_db: dict) -> Race:
    """从赛果HTML + 评分库构建 Race 对象"""
    # 赛果页面标题格式: RACE 9 (246) — 不是 race card 的 "Race 9 - Name"
    rc = re.search(r'RACE\s+(\d+)\s*\((\d+)\)', html)
    if rc:
        race_no = int(rc.group(1))
        race_name = f"Race {race_no}"
    else:
        race_no, race_name = _parse_race_title(html)
    
    race_date, venue, race_time = _parse_date_venue_time(html)
    surface, rail_position, distance, going = _parse_surface_course_distance(html)
    class_level = _parse_class_level(html)
    
    # 只匹配主结果表: performance div，结束于下一个 table.hourse_breed_tab
    perf_section = re.search(r'<div class="performance">(.*?)</div>\s*<table class="hourse_breed_tab', html, re.S)
    if not perf_section:
        perf_section = re.search(r'<div class="performance">(.*?)</div>\s*<table class="hourse_breed', html, re.S)
    search_html = perf_section.group(1) if perf_section else html
    
    rows = re.findall(
        r'<tr>\s*<td[^>]*>\s*(?:\d+|(?:<a[^>]*>.*?</a>.*?)?\d+)\s*</td>\s*<td>\s*(\d+)\s*</td>'
        r'\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>.*?\(([A-Z]\d+)\).*?</td>'
        r'\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>.*?</td>'
        r'\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>.*?</td>'
        r'\s*<td[^>]*>\s*(\d+)\s*</td>'
        r'\s*<td[^>]*>\s*(\d+)\s*</td>'
        r'\s*<td[^>]*>\s*(\d+)\s*</td>'
        r'.*?<td[^>]*>\s*([\d.]+)\s*</td>',
        search_html, re.S
    )
    
    race_entries = []
    matched = 0
    for match in rows:
        horse_no, horse_name, horse_code, jockey, trainer, act_wt, declar_wt, draw, odds = match
        code = horse_code
        db_entry = rating_db.get(code)
        
        if db_entry:
            rating = db_entry["rating"]
            recent_runs = db_entry.get("recent_runs", [])
            rating_change = db_entry.get("rating_change")
            matched += 1
        else:
            rating = None
            recent_runs = []
            rating_change = None
        
        race_entries.append(HorseEntry(
            horse_no=int(horse_no),
            horse_name=horse_name.strip(),
            horse_code=code,
            draw=int(draw),
            rating=rating,
            rating_change=rating_change,
            weight=int(act_wt),
            jockey=jockey.strip(),
            trainer=trainer.strip(),
            recent_runs=recent_runs,
            body_weight=int(declar_wt),
            win_odds=float(odds),
        ))
    
    total = len(race_entries)
    print(f"  R{race_no}: {matched}/{total} 匹配评分 ({matched*100//total if total else 0}%)")
    
    return Race(
        race_date=race_date,
        race_no=race_no,
        venue=venue,
        surface=surface,
        rail_position=rail_position,
        distance=distance,
        class_level=class_level,
        going=going,
        race_name=race_name,
        entries=race_entries,
    )


if __name__ == "__main__":
    rating_db = load_rating_db()
    print(f"评分库: {len(rating_db)} 匹马\n")
    
    results_dir = "data/cache/results"
    races = []
    
    for rn in range(1, 10):
        html_path = os.path.join(results_dir, f"2026-12-02_HV_R{rn}.html")
        if not os.path.exists(html_path):
            print(f"R{rn}: 无赛果文件")
            continue
        with open(html_path, encoding='utf-8', errors='replace') as f:
            html = f.read()
        race = build_race_from_results(html, rating_db)
        races.append(race)
    
    print(f"\n=== 盲测预测结果 (12/2 HV) ===\n")
    
    correct_top1 = 0
    correct_top4 = 0
    correct_top3 = 0
    
    for race in races:
        analysis = analyze_race(race)
        
        # 冠军: 从赛果读取
        with open(f"data/cache/results/2026-12-02_HV_R{race.race_no}.html", encoding='utf-8', errors='replace') as f:
            res_html = f.read()
        win_match = re.search(
            r'<td[^>]*>\s*1\s*</td>\s*<td>\s*(\d+)\s*</td>'
            r'\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>',
            res_html
        )
        winner_no = int(win_match.group(1)) if win_match else None
        winner_name = win_match.group(2).strip() if win_match else "?"
        
        # 按 win_score 排序 Top4
        sorted_h = sorted(analysis.horse_analyses, key=lambda h: h.win_score, reverse=True)
        top4 = sorted_h[:4]
        
        top1_hit = top4[0].horse_no == winner_no if top4 else False
        top4_hit = any(h.horse_no == winner_no for h in top4)
        top3_hit = any(h.horse_no == winner_no for h in top4[:3])
        
        if top1_hit: correct_top1 += 1
        if top4_hit: correct_top4 += 1
        if top3_hit: correct_top3 += 1
        
        hit_mark = "[HIT]" if top1_hit else ("[TOP4]" if top4_hit else "[MISS]")
        print(f"{hit_mark} R{race.race_no} {race.race_name}")
        print(f"   冠军: #{winner_no} {winner_name}")
        pred_str = " | ".join(
            f"#{h.horse_no} {h.horse_name} (Win:{h.win_score:.0f})"
            for h in top4
        )
        print(f"   预测: {pred_str}")
        print()
    
    total = len(races)
    print(f"=== 汇总 ===")
    print(f"首选命中: {correct_top1}/{total} ({correct_top1*100//total if total else 0}%)")
    print(f"冠军在Top3: {correct_top3}/{total} ({correct_top3*100//total if total else 0}%)")
    print(f"冠军在Top4: {correct_top4}/{total} ({correct_top4*100//total if total else 0}%)")
    print(f"\n对比之前(无评分): 首选 0/9, Top4 2/9, Top3 0/9")