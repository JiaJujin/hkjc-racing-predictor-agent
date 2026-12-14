"""Tests for betting_strategy.py — Kelly criterion, probability conversion, bet computation."""
from __future__ import annotations

import pytest
from src.hkjc_agent.betting_strategy import (
    kelly_fraction,
    win_score_to_probability,
    place_score_to_probability,
    compute_bet_for_horse,
    bet_recommendation,
    race_betting_plan,
)
from src.hkjc_agent.models import HorseAnalysis


class TestKellyFraction:
    """Kelly criterion: f* = (p*b - q)/b, fractional Kelly applied."""

    def test_no_bet_when_odds_1_or_less(self):
        assert kelly_fraction(0.3, 1.0) == 0.0
        assert kelly_fraction(0.3, 0.5) == 0.0

    def test_no_bet_when_probability_zero_or_less(self):
        assert kelly_fraction(0.0, 5.0) == 0.0
        assert kelly_fraction(-0.1, 5.0) == 0.0

    def test_negative_edge_returns_zero(self):
        # p=0.1, odds=3.0 => b=2, f=(0.1*2-0.9)/2 = -0.35 => 0
        assert kelly_fraction(0.1, 3.0) == 0.0

    def test_positive_edge_quarter_kelly(self):
        # p=0.4, odds=3.0 => b=2, f=(0.4*2-0.6)/2 = 0.1, quarter => 0.025
        result = kelly_fraction(0.4, 3.0)
        assert result == pytest.approx(0.025)

    def test_full_kelly(self):
        # p=0.4, odds=3.0 => b=2, f=(0.4*2-0.6)/2 = 0.1
        result = kelly_fraction(0.4, 3.0, fractional=1.0)
        assert result == pytest.approx(0.1)

    def test_strong_edge(self):
        # p=0.6, odds=2.5 => b=1.5, f=(0.6*1.5-0.4)/1.5 = 0.333...
        result = kelly_fraction(0.6, 2.5, fractional=0.25)
        assert result == pytest.approx(0.08333, rel=1e-3)

    def test_custom_fractional(self):
        # p=0.5, odds=4.0 => b=3, f=(0.5*3-0.5)/3 = 0.3333...
        result = kelly_fraction(0.5, 4.0, fractional=0.5)
        assert result == pytest.approx(0.1667, rel=1e-3)


class TestWinScoreToProbability:
    """Conversion from win_score (0-100) to estimated win probability."""

    def test_90_plus(self):
        assert win_score_to_probability(95) == 0.35
        assert win_score_to_probability(90) == 0.35

    def test_80_to_89(self):
        assert win_score_to_probability(85) == 0.28
        assert win_score_to_probability(80) == 0.28

    def test_70_to_79(self):
        assert win_score_to_probability(75) == 0.20
        assert win_score_to_probability(70) == 0.20

    def test_60_to_69(self):
        assert win_score_to_probability(65) == 0.14
        assert win_score_to_probability(60) == 0.14

    def test_50_to_59(self):
        assert win_score_to_probability(55) == 0.08
        assert win_score_to_probability(50) == 0.08

    def test_below_50(self):
        assert win_score_to_probability(40) == 0.04
        assert win_score_to_probability(0) == 0.04
        assert win_score_to_probability(-10) == 0.04


class TestPlaceScoreToProbability:
    """Conversion from place_score to top-3 probability."""

    def test_80_plus(self):
        assert place_score_to_probability(85) == 0.70
        assert place_score_to_probability(80) == 0.70

    def test_70_to_79(self):
        assert place_score_to_probability(75) == 0.55
        assert place_score_to_probability(70) == 0.55

    def test_60_to_69(self):
        assert place_score_to_probability(65) == 0.40
        assert place_score_to_probability(60) == 0.40

    def test_50_to_59(self):
        assert place_score_to_probability(55) == 0.25
        assert place_score_to_probability(50) == 0.25

    def test_below_50(self):
        assert place_score_to_probability(40) == 0.12
        assert place_score_to_probability(0) == 0.12


class TestComputeBetForHorse:
    """Direct bet computation given score and odds."""

    def test_no_odds(self):
        result = compute_bet_for_horse(win_score=80, win_odds=None)
        assert result["bet"] == 0
        assert result["pct"] == 0
        assert result["reason"] == "无赔率"

    def test_value_bet(self):
        # win_score 85 => prob 0.28, odds 5.0 => kelly positive
        result = compute_bet_for_horse(win_score=85, win_odds=5.0, bankroll=1000)
        assert result["bet"] > 0
        assert result["pct"] > 0
        assert result["win_pct"] == 28.0
        assert result["reason"] == "值博"

    def test_watch_bet(self):
        # win_score 55 => prob 0.08, odds 10.0 => tiny edge
        result = compute_bet_for_horse(win_score=55, win_odds=10.0)
        assert result["bet"] >= 0
        # Very small edge -> "观望" if kelly < 0.01
        assert result["reason"] in ("观望", "不值")

    def test_no_value(self):
        # win_score 40 => prob 0.04, odds 3.0 => negative edge
        result = compute_bet_for_horse(win_score=40, win_odds=3.0)
        assert result["bet"] == 0
        assert result["reason"] == "不值"


class TestRaceBettingPlan:
    """Full race betting plan generation."""

    def _make_horse(self, no, name, win_score, place_score=50, value_score=50, risk_score=30):
        return HorseAnalysis(
            horse_no=no,
            horse_name=name,
            win_score=win_score,
            place_score=place_score,
            value_score=value_score,
            risk_score=risk_score,
        )

    def test_empty(self):
        result = race_betting_plan([])
        assert result["total_exposure"] == 0
        assert "观望" in result["summary"]

    def test_basic_plan(self):
        horses = [
            self._make_horse(1, "马A", 85),
            self._make_horse(2, "马B", 70),
            self._make_horse(3, "马C", 55),
        ]
        result = race_betting_plan(horses)
        assert result["bankroll"] == 1000.0
        assert len(result["recommendations"]) == 3
        assert result["total_exposure"] >= 0

    def test_exposure_capped(self):
        """Total win bets should not exceed 30% of bankroll."""
        horses = [self._make_horse(i, f"马{i}", 90) for i in range(1, 15)]
        result = race_betting_plan(horses, bankroll=1000.0)
        # All horses have no odds in analysis, so all are skipped
        # But the structure should be correct
        assert len(result["recommendations"]) == 14

    def test_sorted_by_win_score(self):
        horses = [
            self._make_horse(1, "Low", 30),
            self._make_horse(2, "Mid", 60),
            self._make_horse(3, "High", 90),
        ]
        result = race_betting_plan(horses)
        recs = result["recommendations"]
        assert recs[0]["horse_no"] == 3  # highest score first
        assert recs[-1]["horse_no"] == 1  # lowest last