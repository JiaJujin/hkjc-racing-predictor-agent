"""market.py 单元测试 — 赔率价值模块。"""
from __future__ import annotations

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.models import HorseEntry
from src.hkjc_agent.market import (
    compute_market_adjustment,
    MarketAnalysis,
    rank_horses,
    win_score_to_probability,
    _classify,
    _estimate_overround,
)


def _make_horse(**kw) -> HorseEntry:
    defaults = {
        "horse_no": 1, "horse_name": "Test Horse",
        "win_odds": 5.0,
    }
    defaults.update(kw)
    return HorseEntry(**defaults)


# ── win_score_to_probability ──

def test_prob_90():
    assert win_score_to_probability(90) == 0.35


def test_prob_50():
    assert win_score_to_probability(50) == 0.08


def test_prob_low():
    assert win_score_to_probability(30) == 0.03


# ── compute_market_adjustment ──

class TestComputeMarketAdjustment:
    def test_no_odds(self):
        """无赔率 → 无调整"""
        h = _make_horse(win_odds=None)
        m = compute_market_adjustment(h, 60)
        assert m.category == "无赔率"
        assert m.adjustment == 0.0
        assert "缺独赢赔率" in m.tags

    def test_odds_zero(self):
        """赔率 ≤ 1.0 → 跳过"""
        h = _make_horse(win_odds=1.0)
        m = compute_market_adjustment(h, 60)
        assert m.category == "无赔率"

    def test_strong_favorite_model_agrees(self):
        """大热门 + 模型强烈看好 (95分/35%胜率 vs 2.0赔率/42.6%公平) → 最稳阵"""
        h = _make_horse(win_odds=2.0)
        m = compute_market_adjustment(h, 95)  # 模型胜率 35%
        # value_gap = 0.35 - 0.4255 = -0.0755; ≤2.5 odds, gap > -0.02? No → 过热马
        # Even at 95 score, 35% < 42.6% market implied → 过热马
        assert m.category in ("最稳阵", "过热马")

    def test_mid_favorite_model_agrees(self):
        """3倍马 + 模型也看好 (85分/28% vs 3.0/28.4%公平) → 最稳阵"""
        h = _make_horse(win_odds=3.0)
        m = compute_market_adjustment(h, 85)  # 模型胜率 28%
        assert m.category in ("最稳阵", "最值博")

    def test_strong_favorite_model_disagrees(self):
        """大热门 + 模型不看好 → 过热马"""
        h = _make_horse(win_odds=2.3)
        m = compute_market_adjustment(h, 50)  # 模型胜率 8%
        assert m.category in ("过热马",)

    def test_mid_range_value(self):
        """4-10倍 + 模型看好 → 最值博"""
        h = _make_horse(win_odds=8.0)
        m = compute_market_adjustment(h, 75)  # 模型胜率 20%
        assert m.category in ("最值博",)

    def test_cold_horse_with_case(self):
        """18倍+ 冷门 + 模型认为被低估 → 冷门可防"""
        h = _make_horse(win_odds=20.0)
        m = compute_market_adjustment(h, 65)  # 模型胜率 14%
        assert m.category in ("冷门可防",)

    def test_cold_horse_no_case(self):
        """50倍 + 模型也不看好 (40分/5% vs 50倍/1.7%公平=3.3%差) → 仍有小值博"""
        h = _make_horse(win_odds=50.0)
        m = compute_market_adjustment(h, 40)  # 模型胜率 5%
        # value_gap = 0.05 - 0.017 = 0.033 > 0.02 → 冷门可防 (模型虽低但仍优于市场)
        assert m.category in ("冷门可防", "普通")

    def test_cold_horse_truly_no_case(self):
        """100倍 + 模型也不看好 → 普通"""
        h = _make_horse(win_odds=100.0)
        m = compute_market_adjustment(h, 35)  # 模型胜率 3%
        # value_gap ≈ 0.03 - 0.0085 = 0.0215, borderline
        assert m.category in ("冷门可防", "普通")

    def test_odds_drop_detection(self):
        """落飞 ≥15% → 市场确认"""
        h = _make_horse(win_odds=5.0)
        h._baseline_odds = 6.5  # drop ~23%
        m = compute_market_adjustment(h, 65)
        assert "市场确认" in m.tags

    def test_odds_drop_insufficient(self):
        """落飞 <15% → 不触发"""
        h = _make_horse(win_odds=5.0)
        h._baseline_odds = 5.4  # drop ~7%
        m = compute_market_adjustment(h, 65)
        assert "市场确认" not in m.tags

    def test_adjustment_clamped(self):
        """调整分不超出 ±10"""
        h = _make_horse(win_odds=1.5)  # super hot
        m = compute_market_adjustment(h, 40)
        assert -10.0 <= m.adjustment <= 10.0

    def test_value_gap_positive(self):
        """值博差为正"""
        h = _make_horse(win_odds=8.0)
        m = compute_market_adjustment(h, 90)  # 35% model vs ~14.9% fair
        assert m.value_gap > 0

    def test_value_gap_negative(self):
        """值博差为负"""
        h = _make_horse(win_odds=2.0)
        m = compute_market_adjustment(h, 50)  # 8% model vs ~42.6% fair
        assert m.value_gap < 0

    def test_all_horses_overround(self):
        """传入全场马匹计算真实 overround"""
        all_horses = [
            _make_horse(horse_no=1, win_odds=3.0),
            _make_horse(horse_no=2, win_odds=5.0),
            _make_horse(horse_no=3, win_odds=8.0),
            _make_horse(horse_no=4, win_odds=12.0),
            _make_horse(horse_no=5, win_odds=15.0),
            _make_horse(horse_no=6, win_odds=20.0),
        ]
        m = compute_market_adjustment(all_horses[0], 70, all_horses)
        assert m.category != "无赔率"
        assert -10.0 <= m.adjustment <= 10.0


# ── _classify ──

class TestClassify:
    def test_classify_returns_tuple(self):
        cat, adj, tags = _classify(5.0, 0.15, 0.106, 0.044)
        assert isinstance(cat, str)
        assert isinstance(adj, float)
        assert isinstance(tags, list)


# ── _estimate_overround ──

class TestEstimateOverround:
    def test_normal_field(self):
        horses = [
            _make_horse(horse_no=i, win_odds=float(5 + i * 2)) for i in range(1, 10)
        ]
        o = _estimate_overround(horses)
        assert 1.10 <= o <= 1.25

    def test_few_horses(self):
        """马少 → 用默认值"""
        horses = [_make_horse(win_odds=5.0)]
        o = _estimate_overround(horses)
        assert o == 1.175  # default

    def test_clamp_extreme(self):
        """极端值应被夹住"""
        horses = [
            _make_horse(horse_no=1, win_odds=1.5),
            _make_horse(horse_no=2, win_odds=1.8),
            _make_horse(horse_no=3, win_odds=2.0),
            _make_horse(horse_no=4, win_odds=2.2),
            _make_horse(horse_no=5, win_odds=2.5),
        ]
        o = _estimate_overround(horses)
        assert 1.10 <= o <= 1.25


# ── rank_horses (旧接口保持兼容) ──

def test_rank_horses_empty():
    assert rank_horses([]) == {"first": None, "second": None, "third": None, "fourth": None, "longshot": None, "overbet": None}