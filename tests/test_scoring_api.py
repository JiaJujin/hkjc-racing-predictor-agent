"""Tests for scoring_api.py — FastAPI endpoints (without running a server)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from src.hkjc_agent.scoring_api import app

client = TestClient(app)


class TestHealth:
    def test_health_ok(self):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["engine"] == "direct"
        assert data["version"] == "4.0"


class TestAnalyzeScores:
    def test_basic_race(self):
        race_dict = {
            "race_date": "2024-01-01", "race_no": 3, "race_name": "精英杯",
            "venue": "沙田", "surface": "草地", "rail_position": "A", "going": "好地",
            "distance": 1200, "class_level": "G1",
            "entries": [
                {"horse_no": 1, "horse_name": "金钻贵人", "jockey": "潘顿", "trainer": "蔡约翰",
                 "draw": 5, "rating": 120, "weight": 128, "recent_runs": []},
                {"horse_no": 2, "horse_name": "速递奇兵", "jockey": "莫雷拉", "trainer": "吕健威",
                 "draw": 3, "rating": 118, "weight": 126, "recent_runs": []},
            ],
        }
        response = client.post("/analyze/scores", json=race_dict)
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 2
        assert len(data["scores"]) == 2
        for s in data["scores"]:
            assert "horse_no" in s
            assert "win_score" in s
            assert "place_score" in s
            assert "value_score" in s
            assert "risk_score" in s

    def test_returns_all_horses(self):
        """Scores preserve entry order (not sorted by horse_no)."""
        race_dict = {
            "race_date": "2024-01-01", "race_no": 3, "venue": "沙田", "surface": "草地",
            "rail_position": "A", "going": "好地", "distance": 1200, "class_level": "G1",
            "entries": [
                {"horse_no": 3, "horse_name": "C", "jockey": "A", "trainer": "B",
                 "draw": 1, "rating": 100, "weight": 120, "recent_runs": []},
                {"horse_no": 1, "horse_name": "A", "jockey": "A", "trainer": "B",
                 "draw": 1, "rating": 100, "weight": 120, "recent_runs": []},
            ],
        }
        response = client.post("/analyze/scores", json=race_dict)
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 2
        assert {s["horse_no"] for s in data["scores"]} == {1, 3}

    def test_empty_entries(self):
        race_dict = {
            "race_date": "2024-01-01", "race_no": 3, "venue": "沙田", "surface": "草地",
            "rail_position": "A", "going": "好地", "distance": 1200, "class_level": "G1",
            "entries": [],
        }
        response = client.post("/analyze/scores", json=race_dict)
        assert response.status_code == 200
        assert response.json()["count"] == 0


class TestAnalyzeValue:
    def test_basic(self):
        """value_only uses embedded body: {race_dict: ..., scores: [...]}"""
        race_dict = {
            "race_date": "2024-01-01", "race_no": 3, "venue": "沙田", "surface": "草地",
            "rail_position": "A", "going": "好地", "distance": 1200, "class_level": "G1",
            "entries": [],
        }
        scores = [
            {"horse_no": 1, "horse_name": "A", "win_score": 90, "place_score": 80, "value_score": 30, "risk_score": 30},
            {"horse_no": 2, "horse_name": "B", "win_score": 80, "place_score": 70, "value_score": 80, "risk_score": 30},
            {"horse_no": 3, "horse_name": "C", "win_score": 70, "place_score": 60, "value_score": 50, "risk_score": 30},
        ]
        response = client.post("/analyze/value", json={"race_dict": race_dict, "scores": scores})
        data = response.json()
        assert "undervalued" in data
        assert "overvalued" in data


class TestAnalyzeBets:
    def test_basic(self):
        race_dict = {
            "race_date": "2024-01-01", "race_no": 3, "venue": "沙田", "surface": "草地",
            "rail_position": "A", "going": "好地", "distance": 1200, "class_level": "G1",
            "entries": [],
        }
        scores = [
            {"horse_no": 1, "horse_name": "A", "win_score": 90, "place_score": 80, "value_score": 70, "risk_score": 30},
            {"horse_no": 2, "horse_name": "B", "win_score": 80, "place_score": 70, "value_score": 60, "risk_score": 30},
        ]
        response = client.post("/analyze/bets", json={"race_dict": race_dict, "scores": scores})
        assert response.status_code == 200
        data = response.json()
        assert "summary" in data
        assert "bankroll" in data


class TestFullAnalyze:
    def test_full_analyze_endpoint(self):
        race_dict = {
            "race_date": "2024-01-01", "race_no": 3, "venue": "沙田", "surface": "草地",
            "rail_position": "A", "going": "好地", "distance": 1200, "class_level": "G1",
            "entries": [
                {"horse_no": 1, "horse_name": "金钻贵人", "jockey": "潘顿", "trainer": "蔡约翰",
                 "draw": 5, "rating": 120, "weight": 128},
            ],
        }
        response = client.post("/analyze", json=race_dict)
        assert response.status_code == 200
        data = response.json()
        assert "scores" in data
        assert "report" in data