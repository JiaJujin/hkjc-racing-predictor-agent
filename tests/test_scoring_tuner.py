"""Tests for scoring_tuner.py — weight tuning from review data."""
from __future__ import annotations

import pytest
from src.hkjc_agent.scoring_tuner import scenario_key, tag_performance, generate_weights


class TestScenarioKey:
    def test_basic(self):
        race = {"venue": "沙田", "surface": "草地", "distance": 1200, "class_level": "G1"}
        assert scenario_key(race) == "沙田|草地|1200|G1"

    def test_missing_fields(self):
        race = {"venue": "沙田"}
        assert scenario_key(race) == "沙田|?|?|?"


class TestTagPerformance:
    def test_empty(self):
        assert tag_performance([]) == {}

    def test_single_review(self):
        reviews = [{
            "race": {"venue": "沙田", "surface": "草地", "distance": 1200, "class_level": "G1"},
            "analysis": {
                "scores": [
                    {"horse_no": 1, "positive_tags": ["近况稳定"], "risk_tags": []},
                    {"horse_no": 2, "positive_tags": ["同场同程有根据"], "risk_tags": []},
                ]
            },
            "results": [
                {"horse_no": 1, "placing": 1},
                {"horse_no": 2, "placing": 5},
            ],
            "review": {"diagnosis": []},
        }]
        stats = tag_performance(reviews)
        key = "沙田|草地|1200|G1"
        assert key in stats
        assert "近况稳定" in stats[key]
        assert stats[key]["近况稳定"]["in_top4"] == 1
        assert stats[key]["同场同程有根据"]["in_top4"] == 0

    def test_risk_tags_count_as_anti_tags(self):
        """Risk tags: non-top4 = hit."""
        reviews = [{
            "race": {"venue": "沙田", "surface": "草地", "distance": 1200, "class_level": "G1"},
            "analysis": {
                "scores": [
                    {"horse_no": 1, "positive_tags": [], "risk_tags": ["路程疑问"]},
                    {"horse_no": 2, "positive_tags": [], "risk_tags": ["档位有隐患"]},
                ]
            },
            "results": [
                {"horse_no": 1, "placing": 5},  # not top4 → risk tag hit = +1
                {"horse_no": 2, "placing": 1},  # top4 → risk tag miss
            ],
            "review": {"diagnosis": []},
        }] * 4
        stats = tag_performance(reviews)
        key = "沙田|草地|1200|G1"
        assert stats[key]["路程疑问"]["in_top4"] == 4  # always non-top4
        assert stats[key]["档位有隐患"]["in_top4"] == 0  # always top4

    def test_multiple_reviews_accumulate(self):
        reviews = []
        for i in range(5):
            reviews.append({
                "race": {"venue": "沙田", "surface": "草地", "distance": 1200, "class_level": "G1"},
                "analysis": {
                    "scores": [{"horse_no": 1, "positive_tags": ["近况稳定"], "risk_tags": []}],
                },
                "results": [{"horse_no": 1, "placing": 1}],
                "review": {"diagnosis": []},
            })
        stats = tag_performance(reviews)
        key = "沙田|草地|1200|G1"
        assert stats[key]["近况稳定"]["tagged"] == 5
        assert stats[key]["近况稳定"]["in_top4"] == 5
        assert stats[key]["近况稳定"]["hit_rate"] == 1.0


class TestGenerateWeights:
    def test_empty(self):
        assert generate_weights({}) == {}

    def test_positive_tag_working(self):
        """Tag with high hit rate should get bumped up."""
        stats = {
            "沙田|草地|1200|G1": {
                "近况稳定": {"tagged": 10, "in_top4": 9, "hit_rate": 0.9},
            }
        }
        weights = generate_weights(stats)
        assert "沙田|草地|1200|G1" in weights
        tuned = weights["沙田|草地|1200|G1"]["近况稳定"]
        # base = 10.0, hr=0.9 > 0.55 → factor = 1.0 + (0.9-0.5)*2 = 1.8, tuned = 18.0
        assert tuned == pytest.approx(18.0)

    def test_positive_tag_not_working(self):
        """Tag with low hit rate should be reduced."""
        stats = {
            "沙田|草地|1200|G1": {
                "近况稳定": {"tagged": 10, "in_top4": 2, "hit_rate": 0.2},
            }
        }
        weights = generate_weights(stats)
        tuned = weights["沙田|草地|1200|G1"]["近况稳定"]
        # base = 10.0, hr=0.2 < 0.35 → factor = max(0.3, 0.2/0.35) = 0.571..., tuned = 5.71
        assert tuned == pytest.approx(5.71, rel=0.01)

    def test_risk_tag_reliable(self):
        """Risk tag with high hit rate => stronger penalty."""
        stats = {
            "沙田|草地|1200|G1": {
                "有兽医或伤患记录": {"tagged": 10, "in_top4": 8, "hit_rate": 0.8},
            }
        }
        weights = generate_weights(stats)
        tuned = weights["沙田|草地|1200|G1"]["有兽医或伤患记录"]
        # base = -10.0, hr=0.8 > 0.7 → factor = 1.0 + (0.8-0.7)*2 = 1.2, tuned = -12.0
        assert tuned == pytest.approx(-12.0)

    def test_risk_tag_weak(self):
        """Risk tag with low hit rate => weaker penalty."""
        stats = {
            "沙田|草地|1200|G1": {
                "有兽医或伤患记录": {"tagged": 10, "in_top4": 3, "hit_rate": 0.3},
            }
        }
        weights = generate_weights(stats)
        tuned = weights["沙田|草地|1200|G1"]["有兽医或伤患记录"]
        # base = -10.0, hr=0.3 < 0.5 → factor = max(0.3, 0.3/0.5) = 0.6, tuned = -6.0
        assert tuned == pytest.approx(-6.0, rel=0.01)

    def test_too_few_samples_skipped(self):
        stats = {
            "沙田|草地|1200|G1": {
                "近况稳定": {"tagged": 2, "in_top4": 2, "hit_rate": 1.0},
            }
        }
        weights = generate_weights(stats)
        assert "近况稳定" not in weights.get("沙田|草地|1200|G1", {})

    def test_tag_not_in_base_points(self):
        """Unknown tag should get base 0 and be skipped."""
        stats = {
            "沙田|草地|1200|G1": {
                "unknown_tag": {"tagged": 10, "in_top4": 5, "hit_rate": 0.5},
            }
        }
        weights = generate_weights(stats)
        # Base = 0 (not in TAG_POINTS), hr=0.5 — none of the conditions match
        # So adjustments = base = 0, but 0 means no real adjustment
        # The code checks: if base>0..., elif base>0..., elif base<0..., elif base<0..., else adjustments[tag]=base
        # base=0 → adjustments["unknown_tag"] = 0
        assert "沙田|草地|1200|G1" in weights
        assert weights["沙田|草地|1200|G1"]["unknown_tag"] == 0