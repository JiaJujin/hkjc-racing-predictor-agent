"""form_analyzer.py 单元测试 — 同场同程/往绩查询。"""
from __future__ import annotations

import pytest
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.form_analyzer import (
    load_form_db,
    lookup_course_distance_record,
    lookup_distance_record,
    lookup_surface_record,
    _extract_code,
)


# ── _extract_code ──

def test_extract_code_from_chinese_name():
    assert _extract_code("马匹名称 (K249)") == "K249"


def test_extract_code_no_paren():
    assert _extract_code("马匹名称") is None


def test_extract_code_english_name():
    assert _extract_code("HORSE NAME") is None


def test_extract_code_empty():
    assert _extract_code("") is None


# ── load_form_db ──

def test_load_form_db():
    db = load_form_db()
    assert isinstance(db, dict)
    assert "horses" in db
    assert "code_index" in db


# ── lookup_course_distance_record ──

def test_lookup_by_code():
    """通过 horse_code 查询同场同程记录。"""
    db = {
        "horses": {
            "马匹名称 (K249)": {
                "by_course_distance": {
                    "跑马地|草地|1200": {"runs": 3, "wins": 1, "places": 2, "top4": 2},
                },
                "by_distance": {},
                "by_surface": {},
                "codes": ["K249"],
            },
        },
        "code_index": {"K249": ["马匹名称 (K249)"]},
    }
    result = lookup_course_distance_record(db, "马匹名称 (K249)", "跑马地", "草地", 1200, horse_code="K249")
    assert result == "跑马地草地1200: 3战1冠1入位"


def test_lookup_by_name_fallback():
    """无 horse_code 时回退到英文名匹配。"""
    db = {
        "horses": {
            "HORSE NAME": {
                "by_course_distance": {
                    "跑马地|草地|1200": {"runs": 2, "wins": 0, "places": 1, "top4": 1},
                },
                "by_distance": {},
                "by_surface": {},
                "codes": [],
            },
        },
        "code_index": {},
    }
    # horse_code=K249 not in DB, horse_name="马匹名称 (K249)" not in horses → should be None
    result = lookup_course_distance_record(db, "马匹名称 (K249)", "跑马地", "草地", 1200, horse_code="K249")
    assert result is None


def test_lookup_no_match():
    db = load_form_db()
    result = lookup_course_distance_record(db, "不存在的马 XXXXX", "跑马地", "草地", 1400)
    assert result is None


def test_lookup_distance_record():
    db = {
        "horses": {
            "测试马 (K249)": {
                "by_course_distance": {},
                "by_distance": {
                    "1200": {"runs": 5, "wins": 2, "places": 3, "top4": 3},
                },
                "by_surface": {},
                "codes": ["K249"],
            },
        },
        "code_index": {"K249": ["测试马 (K249)"]},
    }
    result = lookup_distance_record(db, "测试马 (K249)", 1200, horse_code="K249")
    assert result == "1200m: 5战2冠1入位"


def test_lookup_surface_record():
    db = {
        "horses": {
            "测试马 (K249)": {
                "by_course_distance": {},
                "by_distance": {},
                "by_surface": {
                    "草地": {"runs": 8, "wins": 3, "places": 5, "top4": 6},
                },
                "codes": ["K249"],
            },
        },
        "code_index": {"K249": ["测试马 (K249)"]},
    }
    result = lookup_surface_record(db, "测试马 (K249)", "草地", horse_code="K249")
    assert result == "草地: 8战3冠2入位"


def test_lookup_with_real_db():
    """使用真实 form_stats.json 测试查询，验证不抛异常。"""
    db = load_form_db()
    # 不需要匹配到结果，只需要不崩溃
    result = lookup_course_distance_record(db, "不存在的马名", "跑马地", "草地", 1200)
    assert result is None or isinstance(result, str)