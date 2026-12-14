"""Tests for chatbot.py — intent detection, context building, local answers."""
from __future__ import annotations

import pytest
from src.hkjc_agent.chatbot import (
    _detect_intent,
    _compact_context,
    _local_answer,
    _race_header,
    _tag_summary,
    _top4_lines,
    _betting_lines,
    _odds_lines,
    _longshot_lines,
    _hot_risk_lines,
    _review_lines,
    _explain_top_lines,
    _horse_name,
)


class TestDetectIntent:
    """Intent detection from user messages."""

    def test_betting_intent_chinese(self):
        assert _detect_intent("这场怎么投注") == "betting"
        assert _detect_intent("位置Q推荐") == "betting"
        assert _detect_intent("单T怎么买") == "betting"
        assert _detect_intent("三重彩") == "betting"
        assert _detect_intent("连赢组合") == "betting"

    def test_odds_intent(self):
        assert _detect_intent("赔率怎么样") == "odds"
        assert _detect_intent("热门是谁") == "odds"
        assert _detect_intent("值博吗") == "odds"
        assert _detect_intent("落飞了") == "odds"
        assert _detect_intent("过热") == "odds"

    def test_longshot_intent(self):
        assert _detect_intent("冷门有吗") == "longshot"
        assert _detect_intent("爆冷可能") == "longshot"
        assert _detect_intent("防守拖脚") == "longshot"

    def test_top4_intent(self):
        assert _detect_intent("前四排序") == "top4"
        assert _detect_intent("四名") == "top4"
        assert _detect_intent("排名") == "top4"
        assert _detect_intent("top4") == "top4"

    def test_hot_risk_intent(self):
        assert _detect_intent("不宜追捧") == "hot_risk"
        assert _detect_intent("风险") == "hot_risk"
        assert _detect_intent("名气大于实力") == "hot_risk"
        assert _detect_intent("大热风险") == "hot_risk"

    def test_review_intent(self):
        assert _detect_intent("复盘一下") == "review"
        assert _detect_intent("上次错了") == "review"
        assert _detect_intent("命中率") == "review"
        assert _detect_intent("赛果") == "review"

    def test_explain_default(self):
        assert _detect_intent("3号怎么样") == "explain"
        assert _detect_intent("分析一下") == "explain"
        assert _detect_intent("hello") == "explain"

    def test_empty_message(self):
        assert _detect_intent("") == "explain"


class TestHorseName:
    def test_basic(self):
        assert _horse_name({"horse_no": 1, "horse_name": "金钻贵人"}) == "1号 金钻贵人"

    def test_missing_name(self):
        assert "1号" in _horse_name({"horse_no": 1, "horse_name": None})


class TestTagSummary:
    def test_with_tags(self):
        item = {"positive_tags": ["近况稳定", "同场同程"], "risk_tags": ["档位有隐患"]}
        result = _tag_summary(item)
        assert "近况稳定" in result
        assert "同场同程" in result
        assert "档位有隐患" in result

    def test_no_tags(self):
        item = {"positive_tags": [], "risk_tags": []}
        result = _tag_summary(item)
        assert "标签不足" in result


class TestRaceHeader:
    def test_basic(self):
        race = {"race_date": "2024-11-24", "race_no": 3, "race_name": "精英杯"}
        top = [
            {"horse_no": 1, "horse_name": "金钻贵人"},
            {"horse_no": 2, "horse_name": "速递奇兵"},
        ]
        lines = _race_header(race, top)
        assert "2024-11-24" in lines[0]
        assert "第3场" in lines[0]
        assert "精英杯" in lines[0]
        assert "1号 金钻贵人" in lines[1]


class TestTop4Lines:
    def test_full_top4(self):
        top = [
            {"horse_no": 1, "horse_name": "A", "win_score": 90, "place_score": 80, "value_score": 70},
            {"horse_no": 2, "horse_name": "B", "win_score": 85, "place_score": 75, "value_score": 65},
            {"horse_no": 3, "horse_name": "C", "win_score": 80, "place_score": 70, "value_score": 60},
            {"horse_no": 4, "horse_name": "D", "win_score": 75, "place_score": 65, "value_score": 55},
        ]
        lines = _top4_lines(top)
        assert "前四排序" in lines[0]
        assert len(lines) == 5  # header + 4 horses


class TestBettingLines:
    def test_basic(self):
        top = [
            {"horse_no": 1, "horse_name": "A"},
            {"horse_no": 2, "horse_name": "B"},
            {"horse_no": 3, "horse_name": "C"},
            {"horse_no": 4, "horse_name": "D"},
        ]
        scores = top + [{"horse_no": 5, "horse_name": "E", "value_score": 90}]
        lines = _betting_lines(top, scores)
        assert "保守" in lines[0]
        assert "平衡" in lines[1]
        assert "进取" in lines[2]
        assert "理性投注" in lines[3]


class TestOddsLines:
    def test_basic(self):
        race = {"odds_status": "正常"}
        scores = [
            {"horse_no": 1, "horse_name": "A", "value_score": 80, "risk_score": 20},
            {"horse_no": 2, "horse_name": "B", "value_score": 70, "risk_score": 30},
            {"horse_no": 3, "horse_name": "C", "value_score": 60, "risk_score": 40},
        ]
        lines = _odds_lines(race, scores)
        assert "值博靠前" in lines[1]
        assert "风险靠前" in lines[2]


class TestLongshotLines:
    def test_basic(self):
        scores = [
            {"horse_no": 1, "horse_name": "A", "value_score": 50},
            {"horse_no": 2, "horse_name": "B", "value_score": 45},
            {"horse_no": 3, "horse_name": "C", "value_score": 40},
            {"horse_no": 4, "horse_name": "D", "value_score": 80},
            {"horse_no": 5, "horse_name": "E", "value_score": 75},
        ]
        top = [
            {"horse_no": 1, "horse_name": "A", "value_score": 50},
            {"horse_no": 2, "horse_name": "B", "value_score": 45},
            {"horse_no": 3, "horse_name": "C", "value_score": 40},
            {"horse_no": 4, "horse_name": "D", "value_score": 80},
        ]
        lines = _longshot_lines(scores, top)
        assert "冷门" in lines[0]
        assert len(lines) == 3


class TestHotRiskLines:
    def test_basic(self):
        scores = [
            {"horse_no": 1, "horse_name": "A", "risk_score": 80},
            {"horse_no": 2, "horse_name": "B", "risk_score": 60},
            {"horse_no": 3, "horse_name": "C", "risk_score": 40},
        ]
        lines = _hot_risk_lines(scores)
        assert "不宜高追" in lines[0]
        assert "风险靠前" in lines[1]


class TestReviewLines:
    def test_basic(self):
        context = {"review_stats": {"total_reviews": 100, "first_win_rate": 25, "first_top4_rate": 65, "avg_top4_hit_count": 2.1}}
        lines = _review_lines(context)
        assert "100场" in lines[0]
        assert "25" in lines[1]


class TestExplainTopLines:
    def test_basic(self):
        item = {"horse_no": 1, "horse_name": "金钻贵人", "win_score": 90, "place_score": 80, "value_score": 70}
        race = {"venue": "沙田", "distance": 1200}
        lines = _explain_top_lines(item, race)
        assert "首选" in lines[0]
        assert "金钻贵人" in lines[0]
        assert "沙田" in lines[2]


class TestCompactContext:
    def test_basic(self):
        context = {
            "race": {
                "race_date": "2024-11-24",
                "race_no": 3,
                "venue": "沙田",
                "entries": [
                    {"horse_no": 1, "horse_name": "A", "win_odds": 3.5, "place_odds": 1.5},
                    {"horse_no": 2, "horse_name": "B", "win_odds": 5.0, "place_odds": 2.0},
                ],
            },
            "analysis": {
                "scores": [],
                "missing_fields": [],
                "report": "test report",
            },
            "review_stats": {},
        }
        result = _compact_context(context)
        assert result["race"]["race_date"] == "2024-11-24"
        assert "1" in result["odds"]
        assert result["odds"]["1"]["horse_name"] == "A"


class TestLocalAnswer:
    def test_no_scores(self):
        context = {"analysis": {}, "race": {}}
        result = _local_answer("hello", context)
        assert "还没有分析结果" in result

    def test_with_scores(self):
        context = {
            "race": {"race_date": "2024-11-24", "race_no": 3, "race_name": "测试赛", "venue": "沙田", "distance": 1200, "odds_status": "正常"},
            "analysis": {
                "scores": [
                    {"horse_no": 1, "horse_name": "A", "win_score": 90, "place_score": 80, "value_score": 70, "positive_tags": [], "risk_tags": []},
                    {"horse_no": 2, "horse_name": "B", "win_score": 85, "place_score": 75, "value_score": 65, "positive_tags": [], "risk_tags": []},
                    {"horse_no": 3, "horse_name": "C", "win_score": 80, "place_score": 70, "value_score": 60, "positive_tags": [], "risk_tags": []},
                    {"horse_no": 4, "horse_name": "D", "win_score": 75, "place_score": 65, "value_score": 55, "positive_tags": [], "risk_tags": []},
                ],
                "missing_fields": [],
            },
        }
        result = _local_answer("分析一下", context)
        assert "第3场" in result
        assert "系统前四" in result

    def test_betting_intent_routing(self):
        context = {
            "race": {"race_date": "2024-11-24", "race_no": 3, "race_name": "测试赛", "venue": "沙田", "distance": 1200, "odds_status": "正常"},
            "analysis": {
                "scores": [
                    {"horse_no": 1, "horse_name": "A", "win_score": 90, "place_score": 80, "value_score": 70, "positive_tags": [], "risk_tags": []},
                    {"horse_no": 2, "horse_name": "B", "win_score": 85, "place_score": 75, "value_score": 65, "positive_tags": [], "risk_tags": []},
                    {"horse_no": 3, "horse_name": "C", "win_score": 80, "place_score": 70, "value_score": 60, "positive_tags": [], "risk_tags": []},
                    {"horse_no": 4, "horse_name": "D", "win_score": 75, "place_score": 65, "value_score": 55, "positive_tags": [], "risk_tags": []},
                ],
                "missing_fields": [],
            },
        }
        result = _local_answer("怎么投注", context)
        assert "保守" in result
        assert "理性投注" in result