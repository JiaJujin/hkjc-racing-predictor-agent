"""马匹往绩分析 — 从 reviews 自动统计同场同程/同程/场地往绩。

数据来源: data/reviews/*.json (auto_pipeline 赛后自动生成)
输出:     data/horse_form_stats.json

匹配策略: horse_code 优先（从 review 中文名末尾括号提取如 "马名 (K249)"），
         无 code 时退化为英文名匹配。
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

REVIEWS_DIR = Path("data/reviews")
OUTPUT_PATH = Path("data/horse_form_stats.json")

# 从 "中文名 (H123)" 提取 horse_code
_CODE_RE = re.compile(r"\(([A-Z]\d+)\)$")


def _extract_code(name: str) -> str | None:
    m = _CODE_RE.search(name.strip())
    return m.group(1) if m else None


# ── 构建 ────────────────────────────────────────────────────────────

def build_form_db() -> dict:
    """扫描所有 review，构建 {horse_name: {stats, codes}} 和 code_index。
    
    返回:
        {"horses": {name: {stats, "codes": [code, ...]}},
         "code_index": {code: [name, ...]}}
    """
    horses: dict = defaultdict(lambda: {
        "by_course_distance": defaultdict(lambda: {"runs": 0, "wins": 0, "places": 0, "top4": 0}),
        "by_distance": defaultdict(lambda: {"runs": 0, "wins": 0, "places": 0, "top4": 0}),
        "by_surface": defaultdict(lambda: {"runs": 0, "wins": 0, "places": 0, "top4": 0}),
        "codes": set(),
    })
    code_index: dict[str, set] = defaultdict(set)

    review_files = sorted(REVIEWS_DIR.glob("*.json"))
    for fp in review_files:
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue

        race = data.get("race", {})
        results = data.get("results", [])
        if not race or not results:
            continue

        venue = race.get("venue", "")
        surface = race.get("surface", "")
        distance = str(race.get("distance", ""))
        if not venue or not surface or not distance:
            continue

        # horse_no → (name, code) 映射
        no_to_info: dict[int, tuple[str, str | None]] = {}
        for e in race.get("entries", []):
            no = e.get("horse_no")
            nm = e.get("horse_name", "").strip()
            if no and nm:
                code = _extract_code(nm)
                no_to_info[no] = (nm, code)

        cd_key = f"{venue}|{surface}|{distance}"

        for entry in results:
            name = entry.get("horse_name", "").strip()
            placing = entry.get("placing", 0)
            # 缺 horse_name 时从 entries 反查
            if not name:
                info = no_to_info.get(entry.get("horse_no", 0))
                if info:
                    name, _ = info
            if not name or not placing:
                continue

            code = _extract_code(name)
            horse = horses[name]

            if code:
                horse["codes"].add(code)
                code_index[code].add(name)

            # 同场同程
            horse["by_course_distance"][cd_key]["runs"] += 1
            if placing == 1:
                horse["by_course_distance"][cd_key]["wins"] += 1
            if placing <= 3:
                horse["by_course_distance"][cd_key]["places"] += 1
            if placing <= 4:
                horse["by_course_distance"][cd_key]["top4"] += 1

            # 同程
            horse["by_distance"][distance]["runs"] += 1
            if placing == 1:
                horse["by_distance"][distance]["wins"] += 1
            if placing <= 3:
                horse["by_distance"][distance]["places"] += 1
            if placing <= 4:
                horse["by_distance"][distance]["top4"] += 1

            # 同场地
            horse["by_surface"][surface]["runs"] += 1
            if placing == 1:
                horse["by_surface"][surface]["wins"] += 1
            if placing <= 3:
                horse["by_surface"][surface]["places"] += 1
            if placing <= 4:
                horse["by_surface"][surface]["top4"] += 1

    # 转普通 dict
    result_horses = {}
    for name, data in horses.items():
        result_horses[name] = {
            "by_course_distance": dict(data["by_course_distance"]),
            "by_distance": dict(data["by_distance"]),
            "by_surface": dict(data["by_surface"]),
            "codes": sorted(data["codes"]),
        }
    result_code_index = {code: sorted(names) for code, names in code_index.items()}

    return {"horses": result_horses, "code_index": result_code_index}


# ── 查询 ────────────────────────────────────────────────────────────

def _resolve(db: dict, horse_name: str, horse_code: str | None) -> str | None:
    """用 code 或 name 查找马匹在 DB 中的 key。"""
    horses = db.get("horses", {})
    code_index = db.get("code_index", {})

    # 1. code 匹配（最可靠）
    if horse_code and horse_code in code_index:
        names = code_index[horse_code]
        # 选择出赛次数最多的那个名字
        best = max(names, key=lambda n: sum(
            v["runs"] for v in horses.get(n, {}).get("by_course_distance", {}).values()
        ))
        return best

    # 2. 精确名匹配
    if horse_name in horses:
        return horse_name

    # 3. 英文名模糊匹配（review 中少数马用英文名）
    for name in horses:
        if horse_name.upper() == name.upper():
            return name

    return None


def _fmt_record(stats: dict) -> str | None:
    """将统计 dict 格式化为人类可读文本。如 '3战1冠2季'"""
    if not stats or stats.get("runs", 0) == 0:
        return None
    runs = stats["runs"]
    parts = [f"{runs}战"]
    if stats.get("wins"):
        parts.append(f"{stats['wins']}冠")
    places = stats.get("places", 0)
    non_win_places = places - stats.get("wins", 0)
    if non_win_places > 0:
        parts.append(f"{non_win_places}入位")
    elif places > 0:
        parts.append(f"{places}入位")
    return "".join(parts)


def lookup_course_distance_record(
    db: dict, horse_name: str, venue: str, surface: str, distance: int | str,
    horse_code: str | None = None,
) -> str | None:
    key = _resolve(db, horse_name, horse_code)
    if not key:
        return None
    horse = db["horses"].get(key, {})
    cd_key = f"{venue}|{surface}|{distance}"
    stats = horse.get("by_course_distance", {}).get(cd_key, {})
    text = _fmt_record(stats)
    if not text:
        return None
    return f"{venue}{surface}{distance}: {text}"


def lookup_distance_record(
    db: dict, horse_name: str, distance: int | str,
    horse_code: str | None = None,
) -> str | None:
    key = _resolve(db, horse_name, horse_code)
    if not key:
        return None
    horse = db["horses"].get(key, {})
    stats = horse.get("by_distance", {}).get(str(distance), {})
    text = _fmt_record(stats)
    if not text:
        return None
    return f"{distance}m: {text}"


def lookup_surface_record(
    db: dict, horse_name: str, surface: str,
    horse_code: str | None = None,
) -> str | None:
    key = _resolve(db, horse_name, horse_code)
    if not key:
        return None
    horse = db["horses"].get(key, {})
    stats = horse.get("by_surface", {}).get(surface, {})
    text = _fmt_record(stats)
    if not text:
        return None
    return f"{surface}: {text}"


def has_positive_record(
    db: dict, horse_name: str, venue: str, surface: str, distance: int | str,
    horse_code: str | None = None,
) -> bool:
    key = _resolve(db, horse_name, horse_code)
    if not key:
        return False
    horse = db["horses"].get(key, {})
    cd_key = f"{venue}|{surface}|{distance}"
    stats = horse.get("by_course_distance", {}).get(cd_key, {})
    if not stats:
        return False
    runs = stats.get("runs", 0)
    if runs == 0:
        return False
    if stats.get("wins", 0) > 0:
        return True
    if stats.get("places", 0) / runs >= 0.3:
        return True
    return False


def load_form_db() -> dict:
    """加载往绩统计 DB，不存在则自动构建。"""
    if OUTPUT_PATH.exists():
        try:
            return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    print("  form_analyzer: 构建往绩统计 DB ...", file=sys.stderr)
    db = build_form_db()
    OUTPUT_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
    hcount = len(db.get("horses", {}))
    ccount = len(db.get("code_index", {}))
    print(f"  form_analyzer: 完成 ({hcount} 匹马, {ccount} codes)", file=sys.stderr)
    return db


# ── CLI ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true", help="强制重新构建")
    ap.add_argument("--stats", action="store_true", help="显示 DB 统计")
    args = ap.parse_args()

    if args.build or not OUTPUT_PATH.exists():
        print("Building horse form stats DB ...")
        db = build_form_db()
        OUTPUT_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        horses = db.get("horses", {})
        codes = db.get("code_index", {})
        print(f"Done. {len(horses)} horses, {len(codes)} codes.")

    if args.stats:
        db = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        horses = db.get("horses", {})
        codes = db.get("code_index", {})
        total_cd = sum(len(h["by_course_distance"]) for h in horses.values())
        total_d = sum(len(h["by_distance"]) for h in horses.values())
        total_s = sum(len(h["by_surface"]) for h in horses.values())
        print(f"Horses: {len(horses)}, Codes: {len(codes)}")
        print(f"Course+Distance combos: {total_cd}")
        print(f"Distance combos: {total_d}")
        print(f"Surface combos: {total_s}")