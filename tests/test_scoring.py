"""scoring.py 单元测试 — 核心评分逻辑。"""
from __future__ import annotations

import pytest
import sys
from pathlib import Path

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.models import HorseEntry, Race, HorseAnalysis
from src.hkjc_agent.scoring import (
    analyze_horse,
    _draw_adjustment,
    _has_positive_course_distance_record,
    _count_equipment_changes,
    _clamp,
    _tag_point,
    _BASE_TAG_POINTS,
    _MANUAL_ONLY_TAGS,
)


# ── helpers ──

def _make_race(**kw) -> Race:
    defaults = {
        "race_date": "2026-11-18", "race_no": 1, "venue": "跑马地",
        "surface": "草地", "rail_position": "B", "distance": 1200,
        "class_level": "第四班", "going": "好地", "race_name": "Test R1",
        "entries": [],
    }
    defaults.update(kw)
    return Race(**defaults)


def _make_horse(**kw) -> HorseEntry:
    defaults = {
        "horse_no": 1, "horse_name": "Test Horse",
        "draw": 5, "weight": 125, "jockey": "Z Purton", "trainer": "J Size",
        "recent_runs": ["1", "2", "3", "4", "5", "6"],
        "age": 5, "sex": "G",
    }
    defaults.update(kw)
    return HorseEntry(**defaults)


# ── _has_positive_course_distance_record ──

def test_positive_record_with_win():
    assert _has_positive_course_distance_record("跑马地草地1200: 2战1冠") is True


def test_positive_record_with_place():
    assert _has_positive_course_distance_record("跑马地草地1200: 2战1入位") is True


def test_positive_record_empty():
    assert _has_positive_course_distance_record("") is False


def test_positive_record_none():
    assert _has_positive_course_distance_record(None) is False


def test_positive_record_no_result():
    assert _has_positive_course_distance_record("跑马地草地1200: 1战") is False


# ── _clamp ──

def test_clamp_normal():
    assert _clamp(50) == 50


def test_clamp_high():
    assert _clamp(150) == 100


def test_clamp_low():
    assert _clamp(-10) == 0.0


# ── _count_equipment_changes ──

def test_equipment_no_change():
    # _count_equipment_changes returns at least 1 by design
    assert _count_equipment_changes("") == 1


def test_equipment_single():
    assert _count_equipment_changes("B") == 1


def test_equipment_multiple():
    assert _count_equipment_changes("B/TT") == 2


def test_equipment_new():
    assert _count_equipment_changes("B1/TT1") == 2


def test_equipment_removed():
    assert _count_equipment_changes("B-/TT-") == 2


def test_equipment_split():
    assert _count_equipment_changes("B / TT") == 2


# ── _tag_point ──

def test_tag_point_in_weights():
    weights = {"近况稳定": 12}
    assert _tag_point("近况稳定", weights) == 12


def test_tag_point_missing():
    weights = {}
    assert _tag_point("近况稳定", weights) == 0


def test_tag_point_manual_only():
    """试闸/晨操标签始终用手动权重，不受 tuned weights 影响"""
    weights = {"试闸支持": 0, "试闸有表现": 0, "试闸出色": 0, "晨操有支持": 0}
    assert _tag_point("试闸支持", weights) == _BASE_TAG_POINTS["试闸支持"]
    assert _tag_point("试闸出色", weights) == _BASE_TAG_POINTS["试闸出色"]
    assert _tag_point("晨操有支持", weights) == _BASE_TAG_POINTS["晨操有支持"]


# ── analyze_horse ──

def test_analyze_basic():
    """基本马匹分析，验证返回结构。"""
    race = _make_race()
    horse = _make_horse()
    analysis = analyze_horse(race, horse)
    assert isinstance(analysis, HorseAnalysis)
    assert analysis.horse_no == 1
    assert analysis.horse_name == "Test Horse"
    assert 1 <= analysis.win_score <= 100
    assert 1 <= analysis.place_score <= 100
    assert analysis.positive_tags or analysis.risk_tags  # 至少有一些评分因子生效
    assert analysis.short_reason  # 有理由


def test_strong_form():
    """近绩稳定 (3+前四) 应得分较高。"""
    race = _make_race()
    horse = _make_horse(recent_runs=["1", "2", "3", "4", "7", "8"])
    analysis = analyze_horse(race, horse)
    assert analysis.win_score >= 50  # 基线 45 + 近况稳定 +10
    assert "近况稳定" in analysis.positive_tags


def test_weak_form():
    """近绩差应扣分。"""
    race = _make_race()
    horse = _make_horse(recent_runs=["9", "10", "11", "12"])
    analysis = analyze_horse(race, horse)
    assert analysis.win_score < 48  # 应低于基线
    assert any("近绩未算硬净" in t for t in analysis.risk_tags)


def test_heavy_weight():
    """负磅偏重应扣分。"""
    race = _make_race()
    horse = _make_horse(weight=135, recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "负磅偏重" in analysis.risk_tags


def test_light_weight():
    """轻磅应加分。"""
    race = _make_race()
    horse = _make_horse(weight=115, recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "负磅有利" in analysis.positive_tags


def test_course_distance_record():
    """同场同程往绩正面应触发加分。"""
    race = _make_race(venue="跑马地", surface="草地", distance=1200)
    horse = _make_horse(
        course_distance_record="跑马地草地1200: 3战1冠1入位",
        recent_runs=["1", "2", "3", "4"],
    )
    analysis = analyze_horse(race, horse)
    assert "同场同程有根据" in analysis.positive_tags
    assert analysis.win_score >= 56  # 45 + 10 + 11 = 66, but weight penalty may lower


def test_vet_record():
    """有兽医记录应标记风险。"""
    race = _make_race()
    horse = _make_horse(vet_record="2026-10-01 lame left fore", recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "有兽医或伤患记录" in analysis.risk_tags


def test_hv_leader_bonus():
    """跑马地放头马应获得加分。"""
    race = _make_race(venue="跑马地")
    horse = _make_horse(running_style="放头", recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "HV放头有利" in analysis.positive_tags


def test_trackwork_score():
    """试闸评分高应加分。"""
    race = _make_race()
    horse = _make_horse(
        barrier_trials="2026-11-10 沙田1000m P1/6",
        recent_runs=["1", "2", "3", "4"],
    )
    horse._trackwork_score = 5  # set after construction, as enrichment does
    analysis = analyze_horse(race, horse)
    assert "试闸出色" in analysis.positive_tags or "试闸支持" in analysis.positive_tags


# ── _draw_adjustment ──

def test_draw_none():
    race = _make_race()
    horse = _make_horse(draw=None)
    assert _draw_adjustment(race, horse) == 0


def test_hv_inside_draw():
    """跑马地短途内档应有加分。"""
    race = _make_race(venue="跑马地", distance=1200)
    horse = _make_horse(draw=2, running_style="跟前")
    result = _draw_adjustment(race, horse)
    assert result > 0


def test_hv_wide_draw_leader():
    """跑马地大外档放头马应扣分。"""
    race = _make_race(venue="跑马地", distance=1000)
    horse = _make_horse(draw=12, running_style="放头")
    result = _draw_adjustment(race, horse)
    assert result < 0


# ── class change ──

def test_drop_in_class():
    race = _make_race()
    horse = _make_horse(class_change="降班", recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "降班反弹" in analysis.positive_tags


def test_rise_in_class():
    race = _make_race()
    horse = _make_horse(class_change="升班", recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "升班压力" in analysis.risk_tags


# ── distance change ──

def test_distance_switch_good():
    race = _make_race()
    horse = _make_horse(distance_change="回", recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "回师合适路程" in analysis.positive_tags


def test_distance_switch_bad():
    race = _make_race()
    horse = _make_horse(distance_change="增程疑问", recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "路程疑问" in analysis.risk_tags


# ── age ──

def test_young_horse():
    race = _make_race()
    horse = _make_horse(age=3, recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "年轻有进" in analysis.positive_tags


def test_old_horse():
    race = _make_race()
    horse = _make_horse(age=9, recent_runs=["1", "2", "3", "4"])
    analysis = analyze_horse(race, horse)
    assert "年长马" in analysis.risk_tags