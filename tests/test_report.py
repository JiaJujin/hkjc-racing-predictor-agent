"""report.py 测试 — 验证六段结构、空值容错、编码输出。"""
from __future__ import annotations

import pytest
from src.hkjc_agent.models import HorseAnalysis, HorseEntry, Race, RaceAnalysis
from src.hkjc_agent.report import generate_report, _names, _rank_line, _combo, _collect_tagged


# ── helpers ────────────────────────────────────────────────────────

def _make_horse(no: int, name: str, win: float = 60, place: float = 55,
                value: float = 50, risk: float = 30,
                positive: list[str] | None = None,
                risk_tags: list[str] | None = None,
                reason: str = "") -> HorseAnalysis:
    return HorseAnalysis(
        horse_no=no,
        horse_name=name,
        win_score=win,
        place_score=place,
        value_score=value,
        risk_score=risk,
        positive_tags=positive or [],
        risk_tags=risk_tags or [],
        short_reason=reason,
    )


def _make_race(entries: list[HorseEntry] | None = None) -> Race:
    return Race(
        race_date="2026-11-29",
        race_no=1,
        venue="沙田",
        surface="草地",
        rail_position="A",
        distance=1400,
        class_level="第四班",
        going="好地",
        race_name="测试杯",
        entries=entries or [],
    )


def _make_entry(no: int, name: str) -> HorseEntry:
    return HorseEntry(horse_no=no, horse_name=name)


# ── _names ──────────────────────────────────────────────────────────

def test_names_with_items():
    assert _names(["马A", "马B"]) == "马A、马B"


def test_names_empty():
    assert _names([]) == "未有明显对象"


# ── _rank_line ──────────────────────────────────────────────────────

def test_rank_line_none():
    assert _rank_line(None) == "暂无"


def test_rank_line_normal():
    h = _make_horse(3, "测试马", win=65, place=60, value=55)
    line = _rank_line(h)
    assert "3号 测试马" in line
    assert "胜出65" in line
    assert "位置60" in line
    assert "值博55" in line


# ── _combo ──────────────────────────────────────────────────────────

def test_combo_all_some():
    a = _make_horse(1, "马一")
    b = _make_horse(2, "马二")
    c = _make_horse(3, "马三")
    assert "1号马一" in _combo(a, b, c)
    assert "3号马三" in _combo(a, b, c)


def test_combo_with_none():
    a = _make_horse(1, "马一")
    result = _combo(a, None, None)
    assert result == "1号马一"


def test_combo_all_none():
    assert _combo(None, None, None) == "暂无"


def test_combo_dedup():
    a = _make_horse(1, "马一")
    assert _combo(a, a, a) == "1号马一"


# ── _collect_tagged ─────────────────────────────────────────────────

def test_collect_tagged():
    h1 = _make_horse(1, "A", positive=["换强配", "试闸支持"])
    h2 = _make_horse(2, "B", positive=["晨操有支持"])
    h3 = _make_horse(3, "C", positive=["无标签"])
    analysis = RaceAnalysis(
        race=_make_race(),
        missing_fields=[],
        race_context="测试",
        key_factors=["速度"],
        pace_summary="步速正常",
        pace_beneficiaries=[],
        pace_risks=[],
        horse_analyses=[h1, h2, h3],
    )
    result = _collect_tagged(analysis, ("换强配", "试闸支持", "晨操有支持", "降班反弹"))
    assert "A" in result
    assert "B" in result
    assert "C" not in result


def test_collect_tagged_empty():
    h = _make_horse(1, "A")
    analysis = RaceAnalysis(
        race=_make_race(),
        missing_fields=[],
        race_context="",
        key_factors=[],
        pace_summary="",
        pace_beneficiaries=[],
        pace_risks=[],
        horse_analyses=[h],
    )
    assert _collect_tagged(analysis, ("换强配",)) == ""


# ── generate_report: 结构验证 ───────────────────────────────────────

def test_report_all_six_sections():
    entries = [_make_entry(i, f"马{i}") for i in range(1, 9)]
    analyses = [
        _make_horse(i, f"马{i}", win=70 - i * 5, place=65 - i * 5,
                     value=60 - i * 3, reason=f"马{i}原因")
        for i in range(1, 9)
    ]
    # 第8匹标为过热
    analyses[7].risk_tags = ["赔率偏热"]
    analyses[7].value_score = 30

    analysis = RaceAnalysis(
        race=_make_race(entries),
        missing_fields=["试闸资料"],
        race_context="沙田中距离测试",
        key_factors=["速度", "档位"],
        pace_summary="步速偏快，放头马多",
        pace_beneficiaries=["马3", "马5"],
        pace_risks=["马1"],
        horse_analyses=analyses,
    )

    report = generate_report(analysis)

    # 六个段落标题
    assert "【1. 赛事底】" in report
    assert "【2. 初筛马匹】" in report
    assert "【3. 形势判断】" in report
    assert "【4. 骑师马房加减分】" in report
    assert "【5. 最终排序】" in report
    assert "【6. 投注思路】" in report

    # 赛事底内容
    assert "测试杯" in report
    assert "沙田" in report
    assert "1400米" in report
    assert "试闸资料" in report
    assert "不作武断判断" in report

    # 步速
    assert "步速偏快" in report
    assert "马3" in report

    # 排序行
    assert "首选：" in report
    assert "次选：" in report
    assert "三选：" in report
    assert "四选：" in report
    assert "冷门：" in report
    assert "不宜高追热门：" in report

    # 投注思路
    assert "风险提示" in report
    assert "理性投注" in report


def test_report_no_horses():
    """没有马匹时不应崩溃。"""
    entries = [_make_entry(1, "唯一马")]
    h = _make_horse(1, "唯一马", win=60, place=55, value=50)
    analysis = RaceAnalysis(
        race=_make_race(entries),
        missing_fields=[],
        race_context="",
        key_factors=[],
        pace_summary="步速正常",
        pace_beneficiaries=[],
        pace_risks=[],
        horse_analyses=[h],
    )
    report = generate_report(analysis)
    assert "【6. 投注思路】" in report


def test_report_no_longshot_no_overbet():
    """无冷门无过热时，_rank_line(None) 返回 '暂无'，不应崩溃。"""
    entries = [_make_entry(i, f"马{i}") for i in range(1, 4)]
    analyses = [
        _make_horse(1, "马1", win=60, place=55, value=50),
        _make_horse(2, "马2", win=55, place=50, value=48),
        _make_horse(3, "马3", win=50, place=45, value=46),
    ]
    analysis = RaceAnalysis(
        race=_make_race(entries),
        missing_fields=[],
        race_context="",
        key_factors=[],
        pace_summary="步速正常",
        pace_beneficiaries=[],
        pace_risks=[],
        horse_analyses=analyses,
    )
    report = generate_report(analysis)
    # 关键：没有 None.horse_no 的 AttributeError
    assert "暂无" in report
    # 投注思路不应崩溃
    assert "风险提示" in report


def test_report_missing_all_fields():
    entries = [_make_entry(i, f"马{i}") for i in range(1, 4)]
    analyses = [_make_horse(i, f"马{i}") for i in range(1, 4)]
    analysis = RaceAnalysis(
        race=_make_race(entries),
        missing_fields=["试闸资料", "晨操资料", "兽医报告", "部分独赢赔率", "部分位置赔率"],
        race_context="",
        key_factors=[],
        pace_summary="步速正常",
        pace_beneficiaries=[],
        pace_risks=[],
        horse_analyses=analyses,
    )
    report = generate_report(analysis)
    assert "试闸资料" in report
    assert "晨操资料" in report
    assert "不作武断判断" in report


def test_report_utf8_output():
    """报告应该包含有效的中文内容。"""
    entries = [_make_entry(1, "金钻贵人"), _make_entry(2, "浪漫勇士")]
    analyses = [
        _make_horse(1, "金钻贵人", win=70, place=65, value=55),
        _make_horse(2, "浪漫勇士", win=68, place=62, value=52),
    ]
    analysis = RaceAnalysis(
        race=_make_race(entries),
        missing_fields=[],
        race_context="泥地赛优先看泥地经验",
        key_factors=["前速"],
        pace_summary="步速偏快",
        pace_beneficiaries=["金钻贵人"],
        pace_risks=[],
        horse_analyses=analyses,
    )
    report = generate_report(analysis)
    assert "金钻贵人" in report
    assert "浪漫勇士" in report
    # 不应有乱码
    assert "\ufffd" not in report


def test_report_overheat_section():
    """有过热马时显示马名。"""
    entries = [_make_entry(i, f"马{i}") for i in range(1, 3)]
    h1 = _make_horse(1, "热马", win=75, place=70, value=35,
                      risk_tags=["赔率偏热"])
    h2 = _make_horse(2, "冷马", win=55, place=50, value=60)
    analysis = RaceAnalysis(
        race=_make_race(entries),
        missing_fields=[],
        race_context="",
        key_factors=[],
        pace_summary="步速正常",
        pace_beneficiaries=[],
        pace_risks=[],
        horse_analyses=[h1, h2],
    )
    report = generate_report(analysis)
    assert "热马" in report
    assert "降温看待" in report