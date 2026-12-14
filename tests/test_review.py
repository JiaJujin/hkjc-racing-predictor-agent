"""Tests for review.py — post-race prediction review logic."""
from __future__ import annotations

import pytest
from src.hkjc_agent.review import review_prediction


class TestReviewPrediction:
    """Tests for review_prediction(scores, results)."""

    def _score(self, horse_no, win_score):
        return {"horse_no": horse_no, "win_score": win_score}

    def _result(self, horse_no, placing):
        return {"horse_no": horse_no, "placing": placing}

    def test_perfect_prediction(self):
        scores = [
            self._score(1, 90),
            self._score(2, 85),
            self._score(3, 80),
            self._score(4, 75),
        ]
        results = [
            self._result(1, 1),
            self._result(2, 2),
            self._result(3, 3),
            self._result(4, 4),
        ]
        r = review_prediction(scores, results)
        assert r["first_won"] is True
        assert r["first_placed"] is True
        assert r["first_top4"] is True
        assert r["top3_hit_count"] == 3
        assert r["top4_hit_count"] == 4
        assert r["predicted_first"] == 1
        assert r["actual_winner"] == 1
        assert "首选命中头马" in r["summary"]

    def test_first_placed_not_won(self):
        scores = [
            self._score(1, 90),
            self._score(2, 85),
            self._score(3, 80),
            self._score(4, 75),
        ]
        results = [
            self._result(3, 1),
            self._result(1, 2),
            self._result(2, 3),
            self._result(5, 4),
        ]
        r = review_prediction(scores, results)
        assert r["first_won"] is False
        assert r["first_placed"] is True
        assert r["first_top4"] is True
        assert r["top3_hit_count"] == 3  # 1,2 are in actual top3, 3 is actual winner
        assert r["predicted_first"] == 1
        assert r["actual_winner"] == 3
        assert "入位但未赢" in r["summary"]

    def test_first_fourth_place(self):
        scores = [
            self._score(1, 90),
            self._score(2, 85),
            self._score(3, 80),
            self._score(4, 75),
        ]
        results = [
            self._result(5, 1),
            self._result(6, 2),
            self._result(7, 3),
            self._result(1, 4),
        ]
        r = review_prediction(scores, results)
        assert r["first_won"] is False
        assert r["first_placed"] is False
        assert r["first_top4"] is True
        assert r["top3_hit_count"] == 0
        assert r["top4_hit_count"] == 1
        assert "前四但未入三甲" in r["summary"]

    def test_first_missed_top4(self):
        scores = [
            self._score(1, 90),
            self._score(2, 85),
            self._score(3, 80),
            self._score(4, 75),
        ]
        results = [
            self._result(5, 1),
            self._result(6, 2),
            self._result(7, 3),
            self._result(8, 4),
        ]
        r = review_prediction(scores, results)
        assert r["first_won"] is False
        assert r["first_placed"] is False
        assert r["first_top4"] is False
        assert r["top3_hit_count"] == 0
        assert r["top4_hit_count"] == 0
        assert "未入前四" in r["summary"]

    def test_empty_results(self):
        scores = [self._score(1, 90)]
        results = []
        r = review_prediction(scores, results)
        assert r["first_won"] is False
        assert r["predicted_top4"] == [1]
        assert r["actual_top4"] == []
        assert "未取得赛果" in r["summary"]

    def test_partial_overlap(self):
        scores = [
            self._score(1, 90),
            self._score(2, 85),
            self._score(3, 80),
            self._score(4, 75),
            self._score(5, 70),
        ]
        results = [
            self._result(2, 1),
            self._result(3, 2),
            self._result(4, 3),
            self._result(6, 4),
        ]
        r = review_prediction(scores, results)
        # predicted top3: [1,2,3], actual top3: [2,3,4]
        # hit: 2,3 → 2 in top3
        assert r["top3_hit_count"] == 2
        assert r["top3_hits"] == [2, 3]
        # predicted top4: [1,2,3,4], actual top4: [2,3,4,6]
        # hit: 2,3,4 → 3
        assert r["top4_hit_count"] == 3

    def test_hit_top4_not_top3(self):
        scores = [
            self._score(1, 90),
            self._score(2, 85),
            self._score(3, 80),
            self._score(4, 75),
        ]
        results = [
            self._result(4, 1),
            self._result(5, 2),
            self._result(6, 3),
            self._result(2, 4),
        ]
        r = review_prediction(scores, results)
        # top3_hits: from [1,2,3] vs actual [4,5,6] → 0
        assert r["top3_hit_count"] == 0
        # top4_hits: from [1,2,3,4] vs actual [4,5,6,2] → 2 and 4
        assert r["top4_hit_count"] == 2