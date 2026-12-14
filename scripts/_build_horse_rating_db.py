"""
从历史排位表 HTML 中提取所有马匹的评分和近绩，建成马匹评分数据库。
每条记录按马匹编号（BrandNo）索引，保留最近一次赛前的评分。
"""
import sys
sys.path.insert(0, 'src')

import json
import os
import re
import glob
from collections import defaultdict
from hkjc_agent.scrapers.racecard import (
    _parse_entries, _parse_date_venue_time,
    _clean_cell, _to_int,
)

def build_horse_db(racecard_dir: str, cutoff_date: str = "2026-12-02") -> dict:
    """返回 {horse_code: {rating, rating_change, recent_runs, horse_name, date, venue}}"""
    db = {}
    files = sorted(glob.glob(os.path.join(racecard_dir, "*.html")))
    print(f"扫描 {len(files)} 个排位表文件...")
    
    parsed = 0
    skipped = 0
    no_entries = 0
    
    for fpath in files:
        fname = os.path.basename(fpath)
        with open(fpath, encoding='utf-8', errors='replace') as f:
            html = f.read()
        
        # 获取日期
        race_date, venue, _ = _parse_date_venue_time(html)
        if not race_date:
            continue
        
        # 只用到 12/2 之前的数据
        if race_date >= cutoff_date:
            continue
        
        # 解析马匹
        try:
            rows = re.findall(r'<tr class="f_tac f_fs13">\s*(.*?)\s*</tr>', html, flags=re.S)
        except Exception:
            skipped += 1
            continue
        
        if not rows:
            no_entries += 1
            continue
        
        for row in rows:
            cells = [_clean_cell(cell) for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, flags=re.S)]
            if len(cells) < 14 or not cells[0].isdigit():
                continue
            horse_code = cells[4] if len(cells) > 4 and cells[4] else None
            if not horse_code:
                continue
            
            rating = _to_int(cells[11])
            if rating is None:
                continue
            
            key = horse_code
            if key not in db or race_date > db[key]["date"]:
                db[key] = {
                    "horse_code": horse_code,
                    "horse_name": cells[3],
                    "horse_no": _to_int(cells[0]),
                    "rating": rating,
                    "rating_change": _to_int(cells[12]) if len(cells) > 12 else None,
                    "recent_runs": [p for p in cells[1].split("/") if p] if cells[1] else [],
                    "draw": _to_int(cells[8]),
                    "weight": _to_int(cells[5]),
                    "jockey": cells[6] or None,
                    "trainer": cells[9] or None,
                    "body_weight": _to_int(cells[13]),
                    "equipment_change": cells[22] if len(cells) > 22 and cells[22] else None,
                    "days_since_run": _to_int(cells[21]) if len(cells) > 21 else None,
                    "date": race_date,
                    "venue": venue,
                }
        
        parsed += 1
    
    print(f"解析成功: {parsed}, 无条目: {no_entries}, 跳过: {skipped}")
    print(f"马匹总数: {len(db)}")
    return db


if __name__ == "__main__":
    db = build_horse_db("data/cache/racecards")
    out_path = "data/horse_rating_db.json"
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(db, f, ensure_ascii=False, indent=1)
    print(f"已保存到 {out_path}")
    
    # 统计
    ratings = [v["rating"] for v in db.values()]
    print(f"评分范围: {min(ratings)}-{max(ratings)}, 均值: {sum(ratings)/len(ratings):.1f}")
    
    # 日期分布
    dates = defaultdict(int)
    for v in db.values():
        dates[v["date"]] += 1
    print(f"覆盖赛日: {len(dates)}")
    for d in sorted(dates.keys())[-5:]:
        print(f"  {d}: {dates[d]} 匹")