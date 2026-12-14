"""racing_db.py 单元测试。

测试 SQLite 数据库的各查询函数。使用临时数据库做导入测试，
用只读模式验证已有数据库的查询。
"""

import json
import sqlite3
import tempfile
from pathlib import Path

import pytest

from src.hkjc_agent.racing_db import (
    get_db,
    get_db_summary,
    _extract_code,
    _fmt_record,
    _resolve_horse_id,
    get_course_distance_record,
    get_distance_record,
    get_surface_record,
    has_positive_cd_record,
    get_horse_history,
    get_venue_stats,
    get_distance_stats,
    import_from_reviews,
    db_exists,
)


# ── 辅助 ─────────────────────────────────────────────────────────────

def _make_temp_db() -> sqlite3.Connection:
    """创建临时 SQLite 数据库用于测试。"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    # 手动建表（绕过 get_db 的文件路径）
    conn.executescript("""
        CREATE TABLE races (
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
        CREATE TABLE horses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            horse_name TEXT NOT NULL,
            horse_code TEXT DEFAULT '',
            UNIQUE(horse_name)
        );
        CREATE TABLE entries (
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
            predicted_rank INTEGER,
            win_score REAL DEFAULT 0,
            place_score REAL DEFAULT 0,
            value_score REAL DEFAULT 0,
            risk_score REAL DEFAULT 0,
            positive_tags TEXT DEFAULT '[]',
            risk_tags TEXT DEFAULT '[]',
            short_reason TEXT DEFAULT '',
            actual_placing INTEGER,
            actual_win_odds REAL,
            predicted_first INTEGER DEFAULT 0,
            top3_hit_count INTEGER DEFAULT 0,
            top4_hit_count INTEGER DEFAULT 0,
            diagnosis TEXT DEFAULT '[]',
            UNIQUE(race_id, horse_no)
        );
        -- 视图
        CREATE VIEW v_form_stats AS
        SELECT
            h.id AS horse_id, r.venue, r.surface, r.distance,
            COUNT(*) AS runs,
            SUM(CASE WHEN e.actual_placing = 1 THEN 1 ELSE 0 END) AS wins,
            SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS places,
            SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 4 THEN 1 ELSE 0 END) AS top4
        FROM entries e
        JOIN races r ON r.id = e.race_id
        JOIN horses h ON h.id = e.horse_id
        WHERE e.actual_placing IS NOT NULL
        GROUP BY h.id, r.venue, r.surface, r.distance;

        CREATE VIEW v_distance_stats AS
        SELECT
            h.id AS horse_id, r.distance,
            COUNT(*) AS runs,
            SUM(CASE WHEN e.actual_placing = 1 THEN 1 ELSE 0 END) AS wins,
            SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS places,
            SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 4 THEN 1 ELSE 0 END) AS top4
        FROM entries e
        JOIN races r ON r.id = e.race_id
        JOIN horses h ON h.id = e.horse_id
        WHERE e.actual_placing IS NOT NULL
        GROUP BY h.id, r.distance;

        CREATE VIEW v_surface_stats AS
        SELECT
            h.id AS horse_id, r.surface,
            COUNT(*) AS runs,
            SUM(CASE WHEN e.actual_placing = 1 THEN 1 ELSE 0 END) AS wins,
            SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS places,
            SUM(CASE WHEN e.actual_placing BETWEEN 1 AND 4 THEN 1 ELSE 0 END) AS top4
        FROM entries e
        JOIN races r ON r.id = e.race_id
        JOIN horses h ON h.id = e.horse_id
        WHERE e.actual_placing IS NOT NULL
        GROUP BY h.id, r.surface;
    """)
    return conn


def _seed_test_data(db: sqlite3.Connection):
    """插入测试数据：1场赛事，3匹马。"""
    db.executemany(
        "INSERT OR IGNORE INTO horses (horse_name, horse_code) VALUES (?, ?)",
        [("TEST HORSE A", "A001"), ("TEST HORSE B", "B002"), ("TEST HORSE C", "")],
    )
    db.execute(
        "INSERT OR IGNORE INTO races (race_date, race_no, venue, surface, distance, class_level, total_horses) "
        "VALUES ('2025-06-01', 1, '沙田', '草地', 1200, '第四班', 12)"
    )
    # 获取 race_id
    race_id = db.execute("SELECT id FROM races WHERE race_date='2025-06-01'").fetchone()["id"]

    # 获取 horse_ids
    horses = {
        row["horse_code"]: row["id"]
        for row in db.execute("SELECT id, horse_code FROM horses")
    }

    entries = [
        (race_id, horses["A001"], 1, 5, 60, 128, "Jockey A", "Trainer A",
         json.dumps(["1","2","3","4","5","6"]), None, 3.5, 1.5,
         1, 65.0, 55.0, 44.0, 10.0,
         json.dumps(["近绩有根基"]), json.dumps([]), "👍有力竞争",
         1, 3.5, 1, 1, 2, json.dumps(["首选方向正确"])),
        (race_id, horses["B002"], 2, 8, 55, 123, "Jockey B", "Trainer B",
         json.dumps(["4","7","2","6","3","1"]), "B1",
         2, 6.0, 2.0, 58.0, 52.0, 44.0, 5.0,
         json.dumps(["近况稳定"]), json.dumps(["负磅偏重"]), "📊中等机会",
         2, 6.0, 1, 1, 2, json.dumps(["首选方向正确"])),
        (race_id, horses[""], 3, 1, 52, 120, "Jockey C", "Trainer A",
         json.dumps(["8","5","9","11","6","4"]), "CP1/TT",
         3, 12.0, 3.5, 52.0, 48.0, 44.0, 15.0,
         json.dumps(["档位配合跑法"]), json.dumps(["近绩未算硬净", "久休复出"]), "👀边缘留意",
         3, 12.0, 1, 1, 2, json.dumps(["首选方向正确"])),
    ]
    db.executemany(
        """INSERT OR IGNORE INTO entries
           (race_id, horse_id, horse_no, draw, rating, weight, jockey, trainer,
            recent_runs, equipment_change, win_odds, place_odds,
            predicted_rank, win_score, place_score, value_score, risk_score,
            positive_tags, risk_tags, short_reason,
            actual_placing, actual_win_odds,
            predicted_first, top3_hit_count, top4_hit_count, diagnosis)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        entries,
    )
    db.commit()


# ── 测试: _extract_code ─────────────────────────────────────────────

class TestExtractCode:
    def test_chinese_name_with_code(self):
        assert _extract_code("馬名 (J463)") == "J463"

    def test_english_name_with_code(self):
        assert _extract_code("FORTUNE STAR (J463)") == "J463"

    def test_no_code(self):
        assert _extract_code("FORTUNE STAR") is None

    def test_empty(self):
        assert _extract_code("") is None

    def test_lowercase_code(self):
        assert _extract_code("馬名 (h123)") is None  # code must be uppercase


# ── 测试: _fmt_record ──────────────────────────────────────────────

class TestFmtRecord:
    def test_basic(self):
        assert _fmt_record(5, 1, 2) == "5战1冠1入位"

    def test_no_wins(self):
        assert _fmt_record(3, 0, 1) == "3战1入位"

    def test_only_wins(self):
        assert _fmt_record(4, 4, 4) == "4战4冠"  # no "入位" when all places are wins

    def test_zero_runs(self):
        assert _fmt_record(0, 0, 0) is None

    def test_no_places(self):
        assert _fmt_record(10, 0, 0) == "10战"


# ── 测试: 内存数据库查询 ────────────────────────────────────────────

class TestInMemoryQueries:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.db = _make_temp_db()
        _seed_test_data(self.db)
        yield
        self.db.close()

    def test_resolve_horse_by_code(self):
        hid = _resolve_horse_id(self.db, "ANYTHING", "A001")
        assert hid is not None

    def test_resolve_horse_by_name(self):
        hid = _resolve_horse_id(self.db, "TEST HORSE A", None)
        assert hid is not None

    def test_resolve_horse_case_insensitive(self):
        hid = _resolve_horse_id(self.db, "test horse a", None)
        assert hid is not None

    def test_resolve_horse_not_found(self):
        assert _resolve_horse_id(self.db, "NOBODY", None) is None

    def test_course_distance_record(self):
        result = get_course_distance_record(self.db, "TEST HORSE A", "沙田", "草地", 1200, "A001")
        assert result is not None
        assert "沙田草地1200" in result
        assert "1战" in result  # 1 冠，non_win_places=0, 所以只有 "1冠"

    def test_course_distance_record_no_match(self):
        result = get_course_distance_record(self.db, "TEST HORSE A", "跑马地", "草地", 1650, "A001")
        assert result is None

    def test_distance_record(self):
        result = get_distance_record(self.db, "TEST HORSE A", 1200, "A001")
        assert result is not None
        assert "1200m" in result

    def test_surface_record(self):
        result = get_surface_record(self.db, "TEST HORSE A", "草地", "A001")
        assert result is not None
        assert "草地" in result

    def test_has_positive_cd_record_win(self):
        # A001 won at 沙田草地1200
        assert has_positive_cd_record(self.db, "TEST HORSE A", "沙田", "草地", 1200, "A001") is True

    def test_has_positive_cd_record_no_match(self):
        assert has_positive_cd_record(self.db, "TEST HORSE A", "跑马地", "泥地", 1650, "A001") is False

    def test_horse_history(self):
        history = get_horse_history(self.db, "A001")
        assert len(history) == 1
        assert history[0]["actual_placing"] == 1
        assert history[0]["win_score"] == 65.0


# ── 测试: 真实数据库查询（readonly，依赖已导入数据）───────────────

@pytest.mark.skipif(not db_exists(), reason="racing.db 不存在，先运行 racing_db --import")
class TestRealDBQueries:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.db = get_db(readonly=True)
        yield
        self.db.close()

    def test_db_summary(self):
        s = get_db_summary(self.db)
        assert s["total_races"] > 0
        assert s["total_horses"] > 0
        assert s["total_entries"] > 0

    def test_venue_stats(self):
        stats = get_venue_stats(self.db)
        assert len(stats) > 0

    def test_distance_stats(self):
        stats = get_distance_stats(self.db)
        assert len(stats) > 0

    def test_horse_history_real(self):
        history = get_horse_history(self.db, "J463")
        assert len(history) > 0
        for e in history:
            assert "race_date" in e
            assert "actual_placing" in e

    def test_cd_record_real(self):
        result = get_course_distance_record(self.db, "FORTUNE STAR", "沙田", "草地", 1800, "J463")
        assert result is not None

    def test_no_duplicate_races(self):
        """验证 SQLite 去重正确：同一 (date, venue, no) 只有一条 race 记录。"""
        dups = self.db.execute(
            "SELECT race_date, venue, race_no, COUNT(*) as c FROM races GROUP BY race_date, venue, race_no HAVING c > 1"
        ).fetchall()
        assert len(dups) == 0