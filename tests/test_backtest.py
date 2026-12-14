"""Tests for backtest.py — race metrics computation and report building."""
from __future__ import annotations

import pytest
from src.hkjc_agent.backtest import (
    RaceMetrics,
    compute_race_metrics,
    build_report,
    _layer_stats,
    distance_bucket,
)


class TestDistanceBucket:
    def test_short(self):
        assert "短途" in distance_bucket(1000)
        assert "短途" in distance_bucket(1200)

    def test_mid(self):
        assert "中途" in distance_bucket(1400)
        assert "中途" in distance_bucket(1650)

    def test_long(self):
        assert "长途" in distance_bucket(1800)
        assert "长途" in distance_bucket(2400)


class TestLayerStats:
    def test_empty(self):
        result = _layer_stats([])
        assert result == {"count": 0}

    def test_perfect(self):
        m1 = RaceMetrics(
            race_date="2024-01-01",
            race_no=1,
            venue="沙田",
            surface="草地",
            distance=1200,
            class_level="G1",
            total_horses=14,
            first_won=True,
            first_in_top3=True,
            first_in_top4=True,
            top3_hit_count=3,
            top4_hit_count=4,
        )
        result = _layer_stats([m1])
        assert result["count"] == 1
        assert result["first_won_rate"] == 100.0
        assert result["first_top3_rate"] == 100.0
        assert result["avg_top3_hit"] == 3.0

    def test_mixed(self):
        m_good = RaceMetrics(race_date="x", race_no=1, venue="x", surface="x", distance=1000, class_level="x", total_horses=10, first_won=True, first_in_top3=True, first_in_top4=True, top3_hit_count=2, top4_hit_count=3)
        m_bad = RaceMetrics(race_date="y", race_no=2, venue="y", surface="y", distance=1000, class_level="y", total_horses=10, first_won=False, first_in_top3=False, first_in_top4=False, top3_hit_count=0, top4_hit_count=0)
        result = _layer_stats([m_good, m_bad])
        assert result["count"] == 2
        assert result["first_won_rate"] == 50.0
        assert result["first_top3_rate"] == 50.0
        assert result["avg_top3_hit"] == 1.0


class TestComputeRaceMetrics:
    """Test compute_race_metrics from review JSON data."""

    def _make_review(self, scores, results, race_meta=None):
        return {
            "race": race_meta or {"race_date": "2024-01-01", "race_no": 1, "venue": "沙田", "surface": "草地", "distance": 1200, "class_level": "G1"},
            "analysis": {"scores": scores},
            "results": results,
            "review": {"diagnosis": []},
        }

    def test_perfect_prediction(self):
        scores = [
            {"horse_no": 1, "horse_name": "A", "win_score": 90},
            {"horse_no": 2, "horse_name": "B", "win_score": 85},
            {"horse_no": 3, "horse_name": "C", "win_score": 80},
            {"horse_no": 4, "horse_name": "D", "win_score": 75},
        ]
        results = [
            {"horse_no": 1, "placing": 1, "win_odds": 3.5, "horse_name": "A"},
            {"horse_no": 2, "placing": 2, "win_odds": 5.0, "horse_name": "B"},
            {"horse_no": 3, "placing": 3, "win_odds": 8.0, "horse_name": "C"},
            {"horse_no": 4, "placing": 4, "win_odds": 10.0, "horse_name": "D"},
        ]
        m = compute_race_metrics(self._make_review(scores, results))
        assert m.first_won is True
        assert m.first_in_top3 is True
        assert m.first_in_top4 is True
        assert m.top3_hit_count == 3
        assert m.top4_hit_count == 4
        assert m.winner_odds == 3.5
        assert m.predicted_first_horse == "A"
        assert m.actual_winner == "A"

    def test_prediction_missed(self):
        scores = [
            {"horse_no": 1, "horse_name": "A", "win_score": 90},
            {"horse_no": 2, "horse_name": "B", "win_score": 85},
            {"horse_no": 3, "horse_name": "C", "win_score": 80},
            {"horse_no": 4, "horse_name": "D", "win_score": 75},
        ]
        results = [
            {"horse_no": 5, "placing": 1, "horse_name": "E"},
            {"horse_no": 6, "placing": 2, "horse_name": "F"},
            {"horse_no": 7, "placing": 3, "horse_name": "G"},
            {"horse_no": 8, "placing": 4, "horse_name": "H"},
        ]
        m = compute_race_metrics(self._make_review(scores, results))
        assert m.first_won is False
        assert m.first_in_top3 is False
        assert m.top3_hit_count == 0
        assert m.top4_hit_count == 0

    def test_score_place_pairs(self):
        scores = [
            {"horse_no": 1, "horse_name": "A", "win_score": 90},
            {"horse_no": 2, "horse_name": "B", "win_score": 50},
        ]
        results = [
            {"horse_no": 1, "placing": 1},
            {"horse_no": 2, "placing": 5},
        ]
        m = compute_race_metrics(self._make_review(scores, results))
        assert len(m.score_place_pairs) == 2
        assert m.score_place_pairs[0] == (90, 1)


class TestBuildReport:
    def test_empty(self):
        report = build_report([])
        assert report.total_races == 0

    def test_single_race(self):
        scores = [
            {"horse_no": 1, "horse_name": "A", "win_score": 90},
            {"horse_no": 2, "horse_name": "B", "win_score": 85},
            {"horse_no": 3, "horse_name": "C", "win_score": 80},
            {"horse_no": 4, "horse_name": "D", "win_score": 75},
        ]
        results = [
            {"horse_no": 1, "placing": 1},
            {"horse_no": 2, "placing": 2},
            {"horse_no": 3, "placing": 3},
            {"horse_no": 4, "placing": 4},
        ]
        review = {
            "race": {"race_date": "2024-01-01", "race_no": 1, "venue": "沙田", "surface": "草地", "distance": 1200, "class_level": "G1"},
            "analysis": {"scores": scores},
            "results": results,
            "review": {"diagnosis": ["test diagnosis"]},
        }
        report = build_report([review])
        assert report.total_races == 1
        assert report.first_won_rate == 100.0
        assert report.first_top3_rate == 100.0
        assert report.avg_top3_hit == 3.0
        assert "沙田" in report.by_venue
        assert report.top_diagnoses[0] == ("test diagnosis", 1)

    def test_multiple_races(self):
        reviews = []
        for i in range(5):
            reviews.append({
                "race": {"race_date": f"2024-01-0{i+1}", "race_no": 1, "venue": "沙田" if i % 2 == 0 else "跑马地", "surface": "草地", "distance": 1200, "class_level": "G1"},
                "analysis": {"scores": [{"horse_no": 1, "horse_name": "A", "win_score": 90}, {"horse_no": 2, "horse_name": "B", "win_score": 85}]},
                "results": [{"horse_no": 1, "placing": 1}, {"horse_no": 2, "placing": 2}],
                "review": {"diagnosis": []},
            })
        report = build_report(reviews)
        assert report.total_races == 5
        assert report.date_range == "2024-01-01 ~ 2024-01-05"