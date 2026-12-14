"""SQLite 赛马数据库 — P3 蓄水核心模块。

替代 form_analyzer.py 的 JSON 文件查询，提供：
  1. 批量导入 reviews JSON → 结构化表
  2. 马匹往绩快速查询（同场同程/同程/同场地）
  3. 赛事/马匹/评分统计分析

用法:
    import racing_db
    db = racing_db.get_db()                        # 获取连接（自动建表）
    racing_db.import_from_reviews(db)              # 从 reviews 导入
    stats = racing_db.get_horse_form(db, "H123", "沙田", "草地", 1200)  # 查往绩
"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

DB_PATH = Path("data/racing.db")
REVIEWS_DIR = Path("data/reviews")

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS races (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    race_date TEXT NOT NULL,
    race_no INTEGER NOT NULL,
    venue TEXT NOT NULL,
    surface TEXT NOT NULL,
    distance INTEGER NOT NULL,
    class_level TEXT DEFAULT '',
    race_name TEXT DEFAULT '',
    going TEXT DEFAULT '',
    rail_position TEXT DEFAULT '',
    total_horses INTEGER DEFAULT 0,
    source_file TEXT DEFAULT '',
    UNIQUE(race_date, venue, race_no)
);

CREATE TABLE IF NOT EXISTS horses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    horse_name TEXT NOT NULL,
    horse_code TEXT DEFAULT '',
    UNIQUE(horse_name)
);

CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    race_id INTEGER NOT NULL REFERENCES races(id),
    horse_id INTEGER NOT NULL REFERENCES horses(id),
    horse_no INTEGER NOT NULL,
    draw INTEGER,
    rating INTEGER,
    weight INTEGER,
    jockey TEXT DEFAULT '',
    trainer TEXT DEFAULT '',
    recent_runs TEXT DEFAULT '[]',
    equipment_change TEXT,
    win_odds REAL,
    place_odds REAL,
    -- 预测
    predicted_rank INTEGER,
    win_score REAL DEFAULT 0,
    place_score REAL DEFAULT 0,
    value_score REAL DEFAULT 0,
    risk_score REAL DEFAULT 0,
    positive_tags TEXT DEFAULT '[]',
    risk_tags TEXT DEFAULT '[]',
    short_reason TEXT DEFAULT '',
    -- 赛果
    actual_placing INTEGER,
    actual_win_odds REAL,
    -- 诊断
    predicted_first INTEGER DEFAULT 0,
    top3_hit_count INTEGER DEFAULT 0,
    top4_hit_count INTEGER DEFAULT 0,
    diagnosis TEXT DEFAULT '[]',
    UNIQUE(race_id, horse_no)
);

CREATE INDEX IF NOT EXISTS idx_entries_race ON entries(race_id);
CREATE INDEX IF NOT EXISTS idx_entries_horse ON entries(horse_id);
CREATE INDEX IF NOT EXISTS idx_entries_placing ON entries(actual_placing);
CREATE INDEX IF NOT EXISTS idx_races_date ON races(race_date);
CREATE INDEX IF NOT EXISTS idx_races_venue ON races(venue, surface, distance);
CREATE INDEX IF NOT EXISTS idx_horses_code ON horses(horse_code);
CREATE INDEX IF NOT EXISTS idx_horses_name ON horses(horse_name);

-- 马匹往绩聚合视图（实时计算，不在导入时写入）
CREATE VIEW IF NOT EXISTS v_form_stats AS
SELECT
    h.id AS horse_id,
    r.venue,
    r.surface,
    r.distance,
    COUNT(*) AS runs,
    SUM(CASE WHEN e.actual_placing = 1 THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS places,
    SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 4 THEN 1 ELSE 0 END) AS top4
FROM entries e
JOIN races r ON r.id = e.race_id
JOIN horses h ON h.id = e.horse_id
WHERE e.actual_placing IS NOT NULL
GROUP BY h.id, r.venue, r.surface, r.distance;

CREATE VIEW IF NOT EXISTS v_distance_stats AS
SELECT
    h.id AS horse_id,
    r.distance,
    COUNT(*) AS runs,
    SUM(CASE WHEN e.actual_placing = 1 THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS places,
    SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 4 THEN 1 ELSE 0 END) AS top4
FROM entries e
JOIN races r ON r.id = e.race_id
JOIN horses h ON h.id = e.horse_id
WHERE e.actual_placing IS NOT NULL
GROUP BY h.id, r.distance;

CREATE VIEW IF NOT EXISTS v_surface_stats AS
SELECT
    h.id AS horse_id,
    r.surface,
    COUNT(*) AS runs,
    SUM(CASE WHEN e.actual_placing = 1 THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS places,
    SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 4 THEN 1 ELSE 0 END) AS top4
FROM entries e
JOIN races r ON r.id = e.race_id
JOIN horses h ON h.id = e.horse_id
WHERE e.actual_placing IS NOT NULL
GROUP BY h.id, r.surface;
"""


# ── 连接管理 ─────────────────────────────────────────────────────────

def get_db(readonly: bool = False) -> sqlite3.Connection:
    """获取数据库连接，自动建表。"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    uri = f"file:{DB_PATH.resolve().as_posix()}"
    if readonly:
        uri += "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def db_exists() -> bool:
    return DB_PATH.exists()


# ── 导入 ─────────────────────────────────────────────────────────────

def import_from_reviews(
    db: sqlite3.Connection | None = None,
    progress: bool = True,
    batch_size: int = 500,
) -> dict[str, int]:
    """从 data/reviews/*.json 批量导入到 SQLite。

    返回: {"races": N, "horses": N, "entries": N, "errors": N}
    """
    own_db = db is None
    if own_db:
        db = get_db()
    assert db is not None

    review_files = sorted(REVIEWS_DIR.glob("*.json"))
    total = len(review_files)
    stats = {"races": 0, "horses": 0, "entries": 0, "errors": 0}

    # 先收集所有 horse names/codes 做批量 upsert
    name_to_code: dict[str, str] = {}
    horse_code_set: set[str] = set()

    # Pass 1: 预扫描收集 horse_code
    if progress:
        print(f"  racing_db: 预扫描 {total} 个 review 文件...", file=sys.stderr)
    for fp in review_files:
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            stats["errors"] += 1
            continue
        race = data.get("race", {})
        for e in race.get("entries", []):
            nm = (e.get("horse_name") or "").strip()
            if nm:
                code = _extract_code(nm)
                if code:
                    name_to_code[nm] = code
                    horse_code_set.add(code)

    # 批量写入 horses（不存在的）
    if progress:
        print(f"  racing_db: 写入 {len(name_to_code)} 匹马...", file=sys.stderr)
    db.executemany(
        "INSERT OR IGNORE INTO horses (horse_name, horse_code) VALUES (?, ?)",
        [(name, code) for name, code in name_to_code.items()],
    )

    # 构建 horse_name → id 映射
    horse_map: dict[str, int] = {}
    for row in db.execute("SELECT id, horse_name FROM horses"):
        horse_map[row["horse_name"]] = row["id"]

    # 构建 code → [name,...] 映射（用于 code 索引匹配）
    code_to_horse_ids: dict[str, list[int]] = defaultdict(list)
    for name, hid in horse_map.items():
        code = name_to_code.get(name)
        if code:
            code_to_horse_ids[code].append(hid)

    # Pass 2: 导入 race + entries
    if progress:
        print(f"  racing_db: 导入赛事和出赛记录...", file=sys.stderr)

    race_batch: list[tuple] = []
    entry_batch: list[tuple] = []

    for i, fp in enumerate(review_files):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            stats["errors"] += 1
            continue

        race = data.get("race", {})
        race_date = race.get("race_date", "")
        race_no = race.get("race_no", 0)
        venue = race.get("venue", "")
        if not race_date or not race_no or not venue:
            continue

        race_batch.append((
            race_date, race_no, venue,
            race.get("surface", ""),
            race.get("distance", 0),
            race.get("class_level", ""),
            race.get("race_name", ""),
            race.get("going", ""),
            race.get("rail_position", ""),
            len(race.get("entries", [])),
            fp.name,
        ))

        # 构建预测分数映射
        scores = data.get("analysis", {}).get("scores", [])
        score_by_no: dict[int, dict] = {}
        for rank, sc in enumerate(scores, start=1):
            score_by_no[sc.get("horse_no", 0)] = {**sc, "predicted_rank": rank}

        # 构建赛果映射
        results = data.get("results", [])
        result_by_no: dict[int, dict] = {}
        for r in results:
            result_by_no[r.get("horse_no", 0)] = r

        # 构建诊断映射
        review = data.get("review", {})
        diagnosis = json.dumps(review.get("diagnosis", []), ensure_ascii=False)
        predicted_first = review.get("predicted_first", 0)
        top3_hit = review.get("top3_hit_count", 0)
        top4_hit = review.get("top4_hit_count", 0)

        for e in race.get("entries", []):
            horse_no = e.get("horse_no", 0)
            nm = (e.get("horse_name") or "").strip()
            if not horse_no or not nm:
                continue
            hid = horse_map.get(nm)
            if not hid:
                # 可能名字有细微差异（老格式 review），通过 code 匹配
                code = _extract_code(nm)
                if code and code in code_to_horse_ids:
                    hid = code_to_horse_ids[code][0]
                else:
                    continue

            sc = score_by_no.get(horse_no, {})
            res = result_by_no.get(horse_no, {})

            entry_batch.append((
                len(race_batch),  # 当前批次中的 race 序号（1-based）
                hid, horse_no,
                e.get("draw"),
                e.get("rating"),
                e.get("weight"),
                e.get("jockey", ""),
                e.get("trainer", ""),
                json.dumps(e.get("recent_runs", []), ensure_ascii=False),
                e.get("equipment_change"),
                e.get("win_odds"),
                e.get("place_odds"),
                sc.get("predicted_rank"),
                sc.get("win_score", 0),
                sc.get("place_score", 0),
                sc.get("value_score", 0),
                sc.get("risk_score", 0),
                json.dumps(sc.get("positive_tags", []), ensure_ascii=False),
                json.dumps(sc.get("risk_tags", []), ensure_ascii=False),
                sc.get("short_reason", ""),
                res.get("placing"),
                res.get("win_odds"),
                predicted_first,
                top3_hit,
                top4_hit,
                diagnosis,
            ))

        # 批量提交
        if len(race_batch) >= batch_size:
            _flush_batches(db, race_batch, entry_batch)
            stats["races"] += len(race_batch)
            stats["entries"] += len(entry_batch)
            if progress:
                print(f"  racing_db: {i+1}/{total} ({stats['races']} 场, {stats['entries']} 条)", file=sys.stderr)
            race_batch.clear()
            entry_batch.clear()

    # 最后一批
    if race_batch:
        _flush_batches(db, race_batch, entry_batch)
        stats["races"] += len(race_batch)
        stats["entries"] += len(entry_batch)

    stats["horses"] = len(horse_map)
    if own_db:
        db.commit()
        db.close()

    if progress:
        print(f"  racing_db: 导入完成 — {stats['races']} 场 {stats['horses']} 匹马 {stats['entries']} 条出赛记录", file=sys.stderr)

    return stats


def _flush_batches(db: sqlite3.Connection, race_batch: list, entry_batch: list):
    """批量写入 races 和 entries，用 race 自增 id 关联。"""
    cur = db.cursor()
    cur.executemany(
        """INSERT OR IGNORE INTO races
           (race_date, race_no, venue, surface, distance, class_level, race_name,
            going, rail_position, total_horses, source_file)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        race_batch,
    )

    # 查询刚插入的 race id
    # 因为用 INSERT OR IGNORE，需要逐个查询真实 id
    race_ids: dict[tuple, int] = {}
    for row in cur.execute("SELECT id, race_date, venue, race_no FROM races ORDER BY id"):
        race_ids[(row["race_date"], row["venue"], row["race_no"])] = row["id"]

    real_entry_batch = []
    for (race_idx, hid, horse_no, draw, rating, weight, jockey, trainer,
         recent_runs, equip, win_odds, place_odds, pred_rank, win_score,
         place_score, value_score, risk_score, pos_tags, risk_tags,
         short_reason, actual_placing, actual_win_odds, pred_first,
         top3_hit, top4_hit, diagnosis) in entry_batch:
        if race_idx < 1:
            continue
        rb = race_batch[race_idx - 1]
        race_key = (rb[0], rb[2], rb[1])  # date, venue, no
        real_race_id = race_ids.get(race_key)
        if not real_race_id:
            continue
        real_entry_batch.append((
            real_race_id, hid, horse_no, draw, rating, weight, jockey, trainer,
            recent_runs, equip, win_odds, place_odds, pred_rank, win_score,
            place_score, value_score, risk_score, pos_tags, risk_tags,
            short_reason, actual_placing, actual_win_odds, pred_first,
            top3_hit, top4_hit, diagnosis,
        ))

    cur.executemany(
        """INSERT OR IGNORE INTO entries
           (race_id, horse_id, horse_no, draw, rating, weight, jockey, trainer,
            recent_runs, equipment_change, win_odds, place_odds,
            predicted_rank, win_score, place_score, value_score, risk_score,
            positive_tags, risk_tags, short_reason,
            actual_placing, actual_win_odds,
            predicted_first, top3_hit_count, top4_hit_count, diagnosis)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        real_entry_batch,
    )
    db.commit()


# ── 往绩查询（替代 form_analyzer.py）───────────────────────────────

def _resolve_horse_id(db: sqlite3.Connection, horse_name: str, horse_code: str | None) -> int | None:
    """用 horse_name 或 horse_code 查找 horse_id。"""
    # 1. code 优先
    if horse_code:
        row = db.execute(
            "SELECT id FROM horses WHERE horse_code = ? LIMIT 1",
            (horse_code,),
        ).fetchone()
        if row:
            return row["id"]
    # 2. 精确名
    row = db.execute(
        "SELECT id FROM horses WHERE horse_name = ? LIMIT 1",
        (horse_name,),
    ).fetchone()
    if row:
        return row["id"]
    # 3. 不区分大小写
    row = db.execute(
        "SELECT id FROM horses WHERE upper(horse_name) = upper(?) LIMIT 1",
        (horse_name,),
    ).fetchone()
    if row:
        return row["id"]
    return None


def _fmt_record(runs: int, wins: int, places: int) -> str | None:
    """格式化往绩为可读文本。"""
    if runs == 0:
        return None
    parts = [f"{runs}战"]
    if wins > 0:
        parts.append(f"{wins}冠")
    non_win_places = places - wins
    if non_win_places > 0:
        parts.append(f"{non_win_places}入位")
    return "".join(parts)


def get_course_distance_record(
    db: sqlite3.Connection,
    horse_name: str, venue: str, surface: str, distance: int,
    horse_code: str | None = None,
) -> str | None:
    """查询同场同程往绩。"""
    hid = _resolve_horse_id(db, horse_name, horse_code)
    if not hid:
        return None
    row = db.execute(
        """SELECT runs, wins, places FROM v_form_stats
           WHERE horse_id = ? AND venue = ? AND surface = ? AND distance = ?""",
        (hid, venue, surface, distance),
    ).fetchone()
    if not row:
        return None
    text = _fmt_record(row["runs"], row["wins"], row["places"])
    if not text:
        return None
    return f"{venue}{surface}{distance}: {text}"


def get_distance_record(
    db: sqlite3.Connection,
    horse_name: str, distance: int,
    horse_code: str | None = None,
) -> str | None:
    """查询同程往绩。"""
    hid = _resolve_horse_id(db, horse_name, horse_code)
    if not hid:
        return None
    row = db.execute(
        "SELECT runs, wins, places FROM v_distance_stats WHERE horse_id = ? AND distance = ?",
        (hid, distance),
    ).fetchone()
    if not row:
        return None
    text = _fmt_record(row["runs"], row["wins"], row["places"])
    if not text:
        return None
    return f"{distance}m: {text}"


def get_surface_record(
    db: sqlite3.Connection,
    horse_name: str, surface: str,
    horse_code: str | None = None,
) -> str | None:
    """查询同场地往绩。"""
    hid = _resolve_horse_id(db, horse_name, horse_code)
    if not hid:
        return None
    row = db.execute(
        "SELECT runs, wins, places FROM v_surface_stats WHERE horse_id = ? AND surface = ?",
        (hid, surface),
    ).fetchone()
    if not row:
        return None
    text = _fmt_record(row["runs"], row["wins"], row["places"])
    if not text:
        return None
    return f"{surface}: {text}"


def has_positive_cd_record(
    db: sqlite3.Connection,
    horse_name: str, venue: str, surface: str, distance: int,
    horse_code: str | None = None,
) -> bool:
    """同场同程是否有正向记录（冠或入位率≥30%）。"""
    hid = _resolve_horse_id(db, horse_name, horse_code)
    if not hid:
        return False
    row = db.execute(
        """SELECT runs, wins, places FROM v_form_stats
           WHERE horse_id = ? AND venue = ? AND surface = ? AND distance = ?""",
        (hid, venue, surface, distance),
    ).fetchone()
    if not row or row["runs"] == 0:
        return False
    if row["wins"] > 0:
        return True
    if row["places"] / row["runs"] >= 0.3:
        return True
    return False


# ── 统计查询 ─────────────────────────────────────────────────────────

def get_horse_history(db: sqlite3.Connection, horse_code: str, limit: int = 20) -> list[dict]:
    """获取一匹马最近的出赛记录。"""
    rows = db.execute(
        """SELECT r.race_date, r.venue, r.surface, r.distance, r.class_level,
                  e.horse_no, e.actual_placing, e.win_odds, e.win_score,
                  e.jockey, e.trainer, e.draw, e.weight, e.rating
           FROM entries e
           JOIN races r ON r.id = e.race_id
           JOIN horses h ON h.id = e.horse_id
           WHERE h.horse_code = ? AND e.actual_placing IS NOT NULL
           ORDER BY r.race_date DESC
           LIMIT ?""",
        (horse_code, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def get_venue_stats(db: sqlite3.Connection) -> list[dict]:
    """按场地统计预测准确率。"""
    rows = db.execute(
        """SELECT r.venue,
                  COUNT(DISTINCT r.id) AS total_races,
                  ROUND(100.0 * SUM(CASE WHEN e.predicted_first = 1 AND e.actual_placing = 1 THEN 1 ELSE 0 END)
                        / COUNT(DISTINCT r.id), 1) AS first_won_rate,
                  ROUND(100.0 * SUM(CASE WHEN e.predicted_first = 1 AND e.actual_placing <= 3 THEN 1 ELSE 0 END)
                        / COUNT(DISTINCT r.id), 1) AS first_top3_rate,
                  ROUND(AVG(e.top3_hit_count), 2) AS avg_top3_hit
           FROM races r
           JOIN entries e ON e.race_id = r.id
           WHERE e.predicted_first = 1
           GROUP BY r.venue
           ORDER BY r.venue""",
    ).fetchall()
    return [dict(row) for row in rows]


def get_distance_stats(db: sqlite3.Connection) -> list[dict]:
    """按路程分组统计。"""
    rows = db.execute(
        """SELECT CASE
                    WHEN r.distance <= 1200 THEN '短途(≤1200m)'
                    WHEN r.distance <= 1650 THEN '中途(1201-1650m)'
                    ELSE '长途(>1650m)'
                  END AS bucket,
                  COUNT(DISTINCT r.id) AS total_races,
                  ROUND(100.0 * SUM(CASE WHEN e.predicted_first = 1 AND e.actual_placing = 1 THEN 1 ELSE 0 END)
                        / COUNT(DISTINCT r.id), 1) AS first_won_rate,
                  ROUND(100.0 * SUM(CASE WHEN e.predicted_first = 1 AND e.actual_placing <= 3 THEN 1 ELSE 0 END)
                        / COUNT(DISTINCT r.id), 1) AS first_top3_rate,
                  ROUND(AVG(e.top3_hit_count), 2) AS avg_top3_hit
           FROM races r
           JOIN entries e ON e.race_id = r.id
           WHERE e.predicted_first = 1
           GROUP BY bucket
           ORDER BY bucket""",
    ).fetchall()
    return [dict(row) for row in rows]


def get_db_summary(db: sqlite3.Connection) -> dict:
    """数据库概览统计。"""
    race_count = db.execute("SELECT COUNT(*) as n FROM races").fetchone()["n"]
    horse_count = db.execute("SELECT COUNT(*) as n FROM horses").fetchone()["n"]
    entry_count = db.execute("SELECT COUNT(*) as n FROM entries").fetchone()["n"]
    date_range = db.execute(
        "SELECT MIN(race_date) as d1, MAX(race_date) as d2 FROM races"
    ).fetchone()
    return {
        "total_races": race_count,
        "total_horses": horse_count,
        "total_entries": entry_count,
        "date_range": f"{date_range['d1']} ~ {date_range['d2']}" if date_range else "",
        "db_path": str(DB_PATH.resolve()),
    }


# ── 辅助 ─────────────────────────────────────────────────────────────

_CODE_RE = __import__("re").compile(r"\(([A-Z]\d+)\)$")


def _extract_code(name: str) -> str | None:
    m = _CODE_RE.search(name.strip())
    return m.group(1) if m else None


# ── CLI ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="SQLite 赛马数据库管理")
    ap.add_argument("--import", dest="do_import", action="store_true", help="从 reviews 导入")
    ap.add_argument("--rebuild", action="store_true", help="删除旧库重建")
    ap.add_argument("--summary", action="store_true", help="显示概览")
    ap.add_argument("--venue-stats", action="store_true", help="场地统计")
    ap.add_argument("--distance-stats", action="store_true", help="路程统计")
    ap.add_argument("--horse", type=str, help="查马匹历史 (horse_code, 如 J463)")
    args = ap.parse_args()

    if args.rebuild and DB_PATH.exists():
        DB_PATH.unlink()
        print("旧库已删除")

    db = get_db()

    if args.do_import:
        import_from_reviews(db)

    if args.summary:
        s = get_db_summary(db)
        print(f"赛事: {s['total_races']} 场")
        print(f"马匹: {s['total_horses']} 匹")
        print(f"出赛记录: {s['total_entries']} 条")
        print(f"日期范围: {s['date_range']}")
        print(f"数据库: {s['db_path']}")

    if args.venue_stats:
        print("\n场地统计:")
        for row in get_venue_stats(db):
            print(f"  {row['venue']}: {row['total_races']}场 "
                  f"首选夺冠{row['first_won_rate']}% 首选入三甲{row['first_top3_rate']}% "
                  f"前三均命中{row['avg_top3_hit']}")

    if args.distance_stats:
        print("\n路程统计:")
        for row in get_distance_stats(db):
            print(f"  {row['bucket']}: {row['total_races']}场 "
                  f"首选夺冠{row['first_won_rate']}% 首选入三甲{row['first_top3_rate']}% "
                  f"前三均命中{row['avg_top3_hit']}")

    if args.horse:
        print(f"\n{args.horse} 最近出赛:")
        for e in get_horse_history(db, args.horse):
            print(f"  {e['race_date']} {e['venue']}{e['surface']}{e['distance']}m "
                  f"#{e['horse_no']} 名次{e['actual_placing']} "
                  f"赔率{e['win_odds']} 评分{e['win_score']}")

    db.close()