"""Tests for history_analyzer.py — jockey/trainer/combo statistics."""
from __future__ import annotations

import pytest
from src.hkjc_agent.history_analyzer import combo_key, build_stats


class TestComboKey:
    def test_basic(self):
        assert combo_key("潘顿", "蔡约翰") == "潘顿|蔡约翰"

    def test_empty(self):
        assert combo_key("", "") == "|"


class TestBuildStats:
    def test_empty(self):
        result = build_stats([])
        assert result["source"] == "0 races from data/reviews/"
        assert result["combos"] == {}
        assert result["jockeys"] == {}
        assert result["trainers"] == {}

    def test_single_race(self):
        data = [{
            "race": {"venue": "沙田", "distance": 1200},
            "results": [
                {"jockey": "潘顿", "trainer": "蔡约翰", "placing": 1},
                {"jockey": "莫雷拉", "trainer": "蔡约翰", "placing": 2},
            ],
        }]
        result = build_stats(data)

        # Combo: 潘顿|蔡约翰 has 1 race (need >= 2)
        assert "潘顿|蔡约翰" not in result["combos"]

        # Jockey: 潘顿 has 1 race (need >= 3)
        assert "潘顿" not in result["jockeys"]

        # Trainer: 蔡约翰 has 2 races (need >= 3)
        assert "蔡约翰" not in result["trainers"]

    def test_multiple_races(self):
        """Build up stats across multiple races."""
        data = []
        for i in range(5):
            data.append({
                "race": {"venue": "沙田", "distance": 1200},
                "results": [
                    {"jockey": "潘顿", "trainer": "蔡约翰", "placing": 1 if i < 3 else 2},
                    {"jockey": "莫雷拉", "trainer": "吕健威", "placing": 2},
                ],
            })
        result = build_stats(data)

        # Combo: 潘顿|蔡约翰 has 5 races, 3 wins
        combo = result["combos"]["潘顿|蔡约翰"]
        assert combo["races"] == 5
        assert combo["win_rate"] == 0.6
        assert combo["place_rate"] == 1.0  # always in top 3 (placing 1 or 2)

        # Jockey: 潘顿 has 5 races (>= 3)
        jockey = result["jockeys"]["潘顿"]
        assert jockey["races"] == 5
        assert jockey["win_rate"] == 0.6

        # Trainer: 蔡约翰 has 5 races
        trainer = result["trainers"]["蔡约翰"]
        assert trainer["races"] == 5
        assert trainer["win_rate"] == 0.6

    def test_jockey_course_stats(self):
        data = []
        for i in range(4):
            data.append({
                "race": {"venue": "沙田", "distance": 1200},
                "results": [
                    {"jockey": "潘顿", "trainer": "蔡约翰", "placing": 1},
                ],
            })
        result = build_stats(data)
        jockey = result["jockeys"]["潘顿"]
        assert jockey["courses"] is not None
        course_key = "沙田|1200"
        assert course_key in jockey["courses"]
        assert jockey["courses"][course_key]["win_rate"] == 1.0

    def test_skip_empty_jockey_trainer(self):
        data = [{
            "race": {"venue": "沙田", "distance": 1200},
            "results": [
                {"jockey": "", "trainer": "蔡约翰", "placing": 1},
                {"jockey": "潘顿", "trainer": "", "placing": 2},
            ],
        }] * 5
        result = build_stats(data)
        assert len(result["jockeys"]) == 0  # empty jockey skipped
        assert len(result["trainers"]) == 0  # empty trainer skipped

    def test_place_counting(self):
        data = []
        for i in range(4):
            data.append({
                "race": {"venue": "沙田", "distance": 1200},
                "results": [
                    {"jockey": "潘顿", "trainer": "蔡约翰", "placing": i + 1},
                ],
            })
        result = build_stats(data)
        trainer = result["trainers"]["蔡约翰"]
        assert trainer["races"] == 4
        assert trainer["win_rate"] == pytest.approx(0.25)  # i=0 won, rest didn't
        assert trainer["place_rate"] == pytest.approx(0.75)  # i=0,1,2 placed