"""Tests for win_optimizer.py — win bet signal analysis, overheat detection, QPL banker."""
from __future__ import annotations

import pytest
from src.hkjc_agent.win_optimizer import (
    analyze_win_bet,
    get_win_bet_summary,
    detect_market_overheat,
    analyze_qpl_banker,
    WinBetSignal,
)


class TestAnalyzeWinBet:
    def _top_score(self, no, name, win, place=80, value=70):
        return {"horse_no": no, "horse_name": name, "win_score": win, "place_score": place, "value_score": value}

    def test_empty_scores(self):
        result = analyze_win_bet([], [], {})
        assert result == []

    def test_large_gap_skips_hv(self):
        """跑马地: gap >= 3 → skip."""
        scores = [self._top_score(1, "A", 90), self._top_score(2, "B", 85)]
        odds_map = {1: 5.0}
        result = analyze_win_bet([], scores, odds_map, venue="跑马地")
        assert len(result) == 1
        assert not result[0].should_bet
        assert "分差" in result[0].reason

    def test_large_gap_skips_st(self):
        """沙田: gap >= 2 → skip."""
        scores = [self._top_score(1, "A", 82), self._top_score(2, "B", 80)]
        odds_map = {1: 5.0}
        result = analyze_win_bet([], scores, odds_map, venue="沙田")
        assert len(result) == 1
        assert not result[0].should_bet  # gap=2 >= 2

    def test_small_gap_bets(self):
        """gap < threshold → should bet."""
        scores = [self._top_score(1, "A", 82), self._top_score(2, "B", 81)]
        odds_map = {1: 5.0}
        result = analyze_win_bet([], scores, odds_map, venue="沙田")
        assert result[0].should_bet  # gap=1 < 2
        assert result[0].confidence == "medium"

    def test_high_odds_skips(self):
        """odds >= 20 → skip (gap must be small enough to reach this rule)."""
        scores = [self._top_score(1, "A", 83), self._top_score(2, "B", 82)]  # gap=1 < 2
        odds_map = {1: 25.0}
        result = analyze_win_bet([], scores, odds_map, venue="沙田")
        assert not result[0].should_bet
        assert any(w in result[0].reason for w in ["赔率", "倍"])

    def test_odds_drift_30_pct(self):
        """movement >= 30% → skip; need gap < threshold first."""
        scores = [self._top_score(1, "A", 83), self._top_score(2, "B", 82)]  # gap=1 < 2
        odds_map = {1: 5.0}
        baseline = {1: 3.0}  # 5/3 = +66% drift
        result = analyze_win_bet([], scores, odds_map, baseline, venue="沙田")
        assert not result[0].should_bet
        assert "起飞" in result[0].reason

    def test_odds_steaming_high_confidence(self):
        """落飞 >= 15% → high confidence."""
        scores = [self._top_score(1, "A", 83), self._top_score(2, "B", 82)]
        odds_map = {1: 3.0}
        baseline = {1: 5.0}  # 3/5 = -40% steaming
        result = analyze_win_bet([], scores, odds_map, baseline, venue="沙田")
        assert result[0].should_bet
        assert result[0].confidence == "high"
        assert "落飞" in result[0].reason

    def test_no_baseline_medium(self):
        scores = [self._top_score(1, "A", 83), self._top_score(2, "B", 82)]
        odds_map = {1: 5.0}
        result = analyze_win_bet([], scores, odds_map, venue="沙田")
        assert result[0].should_bet
        assert result[0].confidence == "medium"


class TestGetWinBetSummary:
    def test_no_signals(self):
        assert get_win_bet_summary([]) == "无信号"

    def test_skip_signal(self):
        s = WinBetSignal(horse_no=1, horse_name="A", win_score=90.0, odds=5.0,
                         baseline_odds=3.0, odds_movement=30.0, gap_to_second=5.0,
                         confidence="low", reason="分差太大", should_bet=False, suggested_stake=0)
        summary = get_win_bet_summary([s])
        assert "[SKIP]" in summary
        assert "A" in summary

    def test_bet_signal_high(self):
        s = WinBetSignal(horse_no=1, horse_name="B", win_score=85.0, odds=3.0,
                         baseline_odds=5.0, odds_movement=-40.0, gap_to_second=1.0,
                         confidence="high", reason="落飞", should_bet=True, suggested_stake=20)
        summary = get_win_bet_summary([s])
        assert "[BET:high]" in summary


class TestDetectMarketOverheat:
    def test_empty(self):
        assert detect_market_overheat([], {}) == []

    def test_hot_horse_outside_top4(self):
        scores = [
            self._top_score(1, "A", 90), self._top_score(2, "B", 85),
            self._top_score(3, "C", 80), self._top_score(4, "D", 75),
            self._top_score(5, "E", 50),
        ]
        alerts = detect_market_overheat(scores, {5: 1.8})
        assert len(alerts) == 1
        assert alerts[0]["horse_no"] == 5
        assert "大热" in alerts[0]["warning"]

    def test_hot_in_top4_no_alert(self):
        scores = [
            self._top_score(1, "A", 90), self._top_score(2, "B", 85),
            self._top_score(3, "C", 80), self._top_score(4, "D", 75),
        ]
        assert detect_market_overheat(scores, {1: 1.8}) == []

    def test_sorted_by_odds(self):
        scores = [
            self._top_score(1, "A", 90), self._top_score(2, "B", 85),
            self._top_score(3, "C", 80), self._top_score(4, "D", 75),
        ]
        alerts = detect_market_overheat(scores, {5: 1.5, 6: 2.0})
        assert len(alerts) == 2
        assert alerts[0]["odds"] == 1.5

    def _top_score(self, no, name, win, place=80, value=70):
        return {"horse_no": no, "horse_name": name, "win_score": win, "place_score": place, "value_score": value}


class TestAnalyzeQplBanker:
    def test_insufficient_horses(self):
        scores = [{"horse_no": 1, "horse_name": "A", "win_score": 90, "place_score": 80, "value_score": 70},
                  {"horse_no": 2, "horse_name": "B", "win_score": 85, "place_score": 75, "value_score": 65}]
        assert analyze_qpl_banker(scores) == []

    def test_basic_strategy(self):
        scores = [{"horse_no": 1, "horse_name": "A", "win_score": 90, "place_score": 80, "value_score": 70},
                  {"horse_no": 2, "horse_name": "B", "win_score": 85, "place_score": 75, "value_score": 65},
                  {"horse_no": 3, "horse_name": "C", "win_score": 80, "place_score": 70, "value_score": 60}]
        result = analyze_qpl_banker(scores)
        assert len(result) == 1
        assert result[0]["strategy"] == "胆+脚"
        assert result[0]["banker"]["horse_no"] == 1
        assert len(result[0]["combos"]) == 2
        assert result[0]["total_stake"] == 20