from __future__ import annotations

"""Running-style database — learns each horse's typical running pattern from HKJC form comments.

HKJC running comments always start with a position description, e.g.:
  "Settled in midfield, ..."       → 中置
  "Led, ..."                       → 放头
  "Raced in 2nd, ..."              → 跟前
  "At rear, ..."                   → 留后
  "Began well, settled behind leaders, ..." → 跟前

The module:
  1. Reads all review data (data/reviews/) to extract running comments
  2. Parses the opening phrase to determine running position
  3. Builds a per-horse running-style profile
  4. Exports data/running_styles.json
  5. Provides lookup: get_style(horse_name) → "放头" | "跟前" | "中置" | "留后" | None
"""

import json
import re
from collections import defaultdict
from pathlib import Path


REVIEWS_DIR = Path("data/reviews")
OUTPUT_PATH = Path("data/running_styles.json")

# ── comment → running style mapping ──
STYLE_PATTERNS: list[tuple[re.Pattern, str]] = [
    # 放头 (Leader)
    (re.compile(r"\bled\b", re.I), "放头"),
    (re.compile(r"\bmade all\b", re.I), "放头"),
    (re.compile(r"\btook (?:them )?along\b", re.I), "放头"),
    (re.compile(r"\bshowed good speed (?:to lead|and led)\b", re.I), "放头"),
    (re.compile(r"\bsent forward\b", re.I), "放头"),
    # 跟前 (Prominent / on-pace)
    (re.compile(r"\braced in (?:2nd|3rd|4th|second|third|fourth)\b", re.I), "跟前"),
    (re.compile(r"\bsettled (?:just )?behind (?:the )?leader", re.I), "跟前"),
    (re.compile(r"\bprominent\b", re.I), "跟前"),
    (re.compile(r"\bon pace\b", re.I), "跟前"),
    (re.compile(r"\btracked (?:the )?leader", re.I), "跟前"),
    (re.compile(r"\bsat (?:just )?(?:in |on )(?:2nd|3rd|4th|second|third)\b", re.I), "跟前"),
    # 中置 (Midfield)
    (re.compile(r"\bsettled (?:in )?midfield\b", re.I), "中置"),
    (re.compile(r"\braced (?:in )?midfield\b", re.I), "中置"),
    (re.compile(r"\bmidfield\b", re.I), "中置"),
    (re.compile(r"\bin midfield\b", re.I), "中置"),
    (re.compile(r"\bbehind midfield\b", re.I), "中置"),
    # 留后 (Rear / back)
    (re.compile(r"\bat (?:the )?rear\b", re.I), "留后"),
    (re.compile(r"\btaken back\b", re.I), "留后"),
    (re.compile(r"\bfrom (?:the )?rear\b", re.I), "留后"),
    (re.compile(r"\bslow(?:ly)? (?:to begin|away|into stride)\b", re.I), "留后"),
    (re.compile(r"\b(?:raced|settled) (?:at|near) (?:the )?(?:tail|back)\b", re.I), "留后"),
    (re.compile(r"\b(?:towards|near) (?:the )?rear\b", re.I), "留后"),
]


def parse_running_style(comment: str) -> str | None:
    """Extract running style from a HKJC running comment."""
    if not comment:
        return None
    for pattern, style in STYLE_PATTERNS:
        if pattern.search(comment):
            return style
    return None


def build_running_style_db() -> dict[str, dict]:
    """Read all review data, extract running styles, build per-horse profiles."""
    horse_history: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    if not REVIEWS_DIR.exists():
        return {}

    for path in sorted(REVIEWS_DIR.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        results = payload.get("results") or []
        for r in results:
            name = r.get("horse_name", "").strip()
            comment = r.get("running_comment") or ""
            if not name or not comment:
                continue
            style = parse_running_style(comment)
            if style:
                horse_history[name][style] += 1

    # Pick the most frequent style for each horse
    output = {}
    for name, styles in horse_history.items():
        total = sum(styles.values())
        if total < 2:  # need at least 2 observations
            continue
        best_style = max(styles, key=styles.get)
        output[name] = {
            "primary_style": best_style,
            "confidence": round(styles[best_style] / total, 2),
            "observations": total,
            "breakdown": dict(styles),
        }

    return output


def save_running_style_db(db: dict) -> str:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(OUTPUT_PATH)


def load_running_style_db() -> dict:
    try:
        return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def lookup_style(horse_name: str, horse_code: str | None = None) -> str | None:
    """Look up a horse's running style from the database.

    匹配策略（按优先级）：
    1. 精确匹配 horse_name
    2. 用 horse_code 匹配: DB key 格式为 \"马名 (CODE)\"，检查 code 是否匹配
    3. 模糊匹配: horse_name 是 DB key 的子串
    4. 无码 DB key 的子串匹配
    """
    db = load_running_style_db()
    if not db:
        return None

    # 1. Exact match
    entry = db.get(horse_name)
    if entry:
        return entry["primary_style"]

    # 2. Match by horse_code: DB key ends with " (CODE)"
    if horse_code:
        code_suffix = f" ({horse_code})"
        for key, val in db.items():
            if key.endswith(code_suffix):
                return val["primary_style"]

    # 3. horse_name is a substring of any DB key
    name_lower = horse_name.lower()
    for key, val in db.items():
        if name_lower in key.lower():
            return val["primary_style"]

    # 4. Reverse: DB key name part (without code) is substring of horse_name
    for key, val in db.items():
        # Strip trailing " (CODE)" from key
        name_part = re.sub(r"\s*\([A-Z]\d+\)\s*$", "", key)
        if len(name_part) >= 2 and name_part.lower() in name_lower:
            return val["primary_style"]

    return None


# CLI
if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    db = build_running_style_db()
    if not db:
        print("未找到跑法数据。review数据中缺少running_comment字段。")
        print("提示：需要先跑一次 comments.py 的 fetch_comments 并保存running_comment到review。")
        sys.exit(0)

    save_running_style_db(db)
    print(f"已生成 {len(db)} 匹马的跑法数据库")
    for name, info in sorted(db.items(), key=lambda x: -x[1]["observations"])[:15]:
        print(f"  {name:25s} → {info['primary_style']} (置信度{info['confidence']:.0%}, {info['observations']}次观察)")