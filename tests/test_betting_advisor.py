"""Tests for betting_advisor.py — comprehensive wagering recommendations."""
from __future__ import annotations

import pytest
from src.hkjc_agent.betting_advisor import recommend_bets
from src.hkjc_agent.models import HorseAnalysis, HorseEntry, Race


class TestRecommendBets:
    def _entry(self, no, name, win_odds=None, place_odds=None):
        return HorseEntry(horse_no=no, horse_name=name, win_odds=win_odds, place_odds=place_odds)

    def _analysis(self, no, name, win_score, place_score=50, value_score=50, risk_score=30):
        return HorseAnalysis(horse_no=no, horse_name=name, win_score=win_score,
                             place_score=place_score, value_score=value_score, risk_score=risk_score)

    def _race(self, entries):
        r = Race(race_date="2024-01-01", race_no=3, venue="沙田", surface="草地",
                 distance=1200, class_level="G1", rail_position="A", going="好地")
        r.entries = entries
        return r

    def test_empty(self):
        race = self._race([])
        result = recommend_bets([], race)
        # has_odds is False but tierce/triple_trio boxes still generated
        assert result["has_odds"] is False
        assert result["tierce"] is not None
        assert result["triple_trio"] is not None

    def test_no_odds_data(self):
        entries = [self._entry(1, "A"), self._entry(2, "B")]
        race = self._race(entries)
        analyses = [self._analysis(1, "A", 90), self._analysis(2, "B", 80)]
        result = recommend_bets(analyses, race)
        assert result["has_odds"] is False

    def test_with_odds(self):
        entries = [
            self._entry(1, "A", win_odds=3.5, place_odds=1.5),
            self._entry(2, "B", win_odds=5.0, place_odds=2.0),
            self._entry(3, "C", win_odds=10.0, place_odds=3.0),
            self._entry(4, "D", win_odds=3.0, place_odds=1.3),
        ]
        race = self._race(entries)
        analyses = [
            self._analysis(1, "A", 90, 80, 70),
            self._analysis(2, "B", 85, 75, 65),
            self._analysis(3, "C", 80, 70, 60),
            self._analysis(4, "D", 75, 65, 55),
        ]
        result = recommend_bets(analyses, race)
        assert "summary" in result
        assert "allocation" in result
        assert result["bankroll"] == 1000.0
        alloc = result["allocation"]
        assert "win" in alloc
        assert "place" in alloc
        assert "qp" in alloc
        assert "tierce" in alloc
        assert "triple_trio" in alloc
        assert "total" in alloc

    def test_tierce_and_triple_trio_always(self):
        entries = [
            self._entry(1, "A", win_odds=3.5, place_odds=1.5),
            self._entry(2, "B", win_odds=5.0, place_odds=2.0),
            self._entry(3, "C", win_odds=10.0, place_odds=3.0),
            self._entry(4, "D", win_odds=15.0, place_odds=4.0),
        ]
        race = self._race(entries)
        analyses = [
            self._analysis(1, "A", 90, 80, 70),
            self._analysis(2, "B", 85, 75, 65),
            self._analysis(3, "C", 80, 70, 60),
            self._analysis(4, "D", 75, 65, 55),
        ]
        result = recommend_bets(analyses, race)
        assert result["tierce"] is not None
        assert result["triple_trio"] is not None
        assert len(result["tierce"]["horses"]) == 3
        assert len(result["triple_trio"]["horses"]) == 4

    def test_qp_combos(self):
        entries = [
            self._entry(1, "A", win_odds=3.5, place_odds=1.5),
            self._entry(2, "B", win_odds=5.0, place_odds=2.0),
            self._entry(3, "C", win_odds=10.0, place_odds=3.0),
            self._entry(4, "D", win_odds=6.0, place_odds=2.5),
            self._entry(5, "E", win_odds=8.0, place_odds=3.5),
        ]
        race = self._race(entries)
        analyses = [
            self._analysis(1, "A", 90, 80, 70),
            self._analysis(2, "B", 85, 75, 65),
            self._analysis(3, "C", 80, 70, 60),
            self._analysis(4, "D", 75, 65, 55),
            self._analysis(5, "E", 70, 60, 50),
        ]
        result = recommend_bets(analyses, race)
        assert len(result["qp_combos"]) > 0

    def test_custom_bankroll(self):
        entries = [
            self._entry(1, "A", win_odds=3.5, place_odds=1.5),
            self._entry(2, "B", win_odds=5.0, place_odds=2.0),
        ]
        race = self._race(entries)
        analyses = [self._analysis(1, "A", 90), self._analysis(2, "B", 80)]
        result = recommend_bets(analyses, race, bankroll=500.0)
        assert result["bankroll"] == 500.0