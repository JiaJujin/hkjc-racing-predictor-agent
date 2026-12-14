"""Tests for advanced_stats.py — weight change, jockey/trainer rolling win rates."""
from __future__ import annotations

import pytest
from src.hkjc_agent.advanced_stats import build_stats


class TestBuildStats:
    """Test per-race stat building from Tianxi race data."""

    def _row(self, date, race_no, horse_no, name, jockey="J", trainer="T", weight=1200, place=None):
        return {
            "date": date,
            "race_no": race_no,
            "horse_no": horse_no,
            "horse_name": name,
            "jockey": jockey,
            "trainer": trainer,
            "weight": weight,
            "place": place,
        }

    def test_empty(self):
        result = build_stats([])
        assert result == {}

    def test_first_race_no_history(self):
        """First race for a horse has no weight change or rolling rates."""
        rows = [self._row("2024-01-01", 1, 1, "HorseA")]
        result = build_stats(rows)
        key = "2024-01-01_1_1"
        assert key in result
        assert result[key]["weight_change"] is None  # no previous weight
        assert result[key]["jockey_win_rate_14d"] is None  # < 3 rides
        assert result[key]["trainer_win_rate_14d"] is None

    def test_weight_change(self):
        """Second race should detect weight change from first race."""
        rows = [
            self._row("2024-01-01", 1, 1, "HorseA", weight=1200, place=1),
            self._row("2024-01-15", 2, 1, "HorseA", weight=1195, place=2),
        ]
        result = build_stats(rows)
        key2 = "2024-01-15_2_1"
        assert result[key2]["weight_change"] == -5

    def test_jockey_rolling_rate(self):
        """After 3+ rides in 14 days, jockey rate appears on the 4th ride."""
        rows = [
            self._row("2024-01-01", 1, 1, "H1", "J1", "T1", place=1),
            self._row("2024-01-02", 2, 2, "H2", "J1", "T1", place=2),
            self._row("2024-01-03", 3, 3, "H3", "J1", "T1", place=1),
            self._row("2024-01-04", 4, 4, "H4", "J1", "T1", place=3),
        ]
        result = build_stats(rows)
        # Row 4: J1 has 4 rides in 14d (including current), 2 wins → 0.5
        key = "2024-01-04_4_4"
        assert result[key]["jockey_win_rate_14d"] == 0.5

    def test_trainer_rolling_rate(self):
        rows = [
            self._row("2024-01-01", 1, 1, "H1", "J1", "T1", place=1),
            self._row("2024-01-02", 2, 2, "H2", "J1", "T1", place=2),
            self._row("2024-01-05", 3, 3, "H3", "J2", "T1", place=1),
            self._row("2024-01-06", 4, 4, "H4", "J2", "T1", place=1),
        ]
        result = build_stats(rows)
        key = "2024-01-06_4_4"
        assert result[key]["trainer_win_rate_14d"] is not None

    def test_invalid_horse_no_skipped(self):
        """Non-digit horse_no should be skipped (handled by load_all_races)."""
        # build_stats doesn't filter — that's in load_all_races
        # So we test that build_stats handles data as passed
        rows = [self._row("2024-01-01", 1, 0, "H0")]
        result = build_stats(rows)
        assert "2024-01-01_1_0" in result

    def test_weight_none(self):
        rows = [
            self._row("2024-01-01", 1, 1, "H1", weight=None),
            self._row("2024-01-15", 2, 1, "H1", weight=1200),
        ]
        result = build_stats(rows)
        key2 = "2024-01-15_2_1"
        assert result[key2]["weight_change"] is None  # no previous weight to compare

    def test_below_threshold_rates(self):
        """When < 3 rides in 14 days, rates should be None."""
        rows = [
            self._row("2024-01-01", 1, 1, "H1", "J1", "T1", place=1),
            self._row("2024-01-15", 2, 2, "H2", "J1", "T1", place=2),  # 14 days later — outside window
        ]
        result = build_stats(rows)
        key2 = "2024-01-15_2_2"
        # J1: on 01-15, only 01-15 ride in 14 days → 1 ride → < 3 → None
        assert result[key2]["jockey_win_rate_14d"] is None