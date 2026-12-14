"""Tests for report_llm.py — serializers, haiou payload, fallback behavior."""
from __future__ import annotations

import pytest
from src.hkjc_agent.report_llm import (
    _haiou_payload,
    _haiou_system_prompt,
    _serialize_race,
    _serialize_horse,
    _serialize_rank,
)
from src.hkjc_agent.models import Race, RaceAnalysis, HorseAnalysis, HorseEntry


class TestHaiouSystemPrompt:
    def test_contains_key_sections(self):
        prompt = _haiou_system_prompt()
        assert "香港赛马分析师" in prompt
        assert "赛事定性" in prompt
        assert "马匹逐只睇" in prompt
        assert "阿伯心水" in prompt
        assert "投注思路" in prompt
        assert "理性投注" in prompt

    def test_returns_string(self):
        assert isinstance(_haiou_system_prompt(), str)


class TestSerializeRace:
    def test_basic(self):
        race = Race(
            race_date="2024-01-01", race_no=3, race_name="精英杯",
            venue="沙田", surface="草地", distance=1200, class_level="G1",
            rail_position="A+3", going="好地",
        )
        result = _serialize_race(race)
        assert result["race_date"] == "2024-01-01"
        assert result["race_no"] == 3
        assert result["race_name"] == "精英杯"
        assert result["entry_count"] == 0

    def test_entry_count(self):
        race = Race(
            race_date="2024-01-01", race_no=3,
            venue="沙田", surface="草地", distance=1200, class_level="G1",
            rail_position="B", going="好地",
        )
        race.entries = [HorseEntry(horse_no=1, horse_name="A"), HorseEntry(horse_no=2, horse_name="B")]
        assert _serialize_race(race)["entry_count"] == 2


class TestSerializeHorse:
    def test_matching_entry_present(self):
        race = Race(race_date="2024-01-01", race_no=3, venue="沙田", surface="草地",
                    distance=1200, class_level="G1", rail_position="A", going="好地")
        race.entries = [HorseEntry(horse_no=1, horse_name="金钻贵人", draw=5, rating=120, weight=128)]
        analysis = HorseAnalysis(horse_no=1, horse_name="金钻贵人",
                                 win_score=90, place_score=80, value_score=70, risk_score=30,
                                 positive_tags=["近况稳定"], risk_tags=["档位有隐患"])
        result = _serialize_horse(race, analysis)
        assert result["horse_no"] == 1
        assert result["scores"]["win"] == 90
        assert result["positive_tags"] == ["近况稳定"]
        assert result["profile"]["draw"] == 5
        assert result["profile"]["rating"] == 120
        assert result["profile"]["weight"] == 128

    def test_no_matching_entry(self):
        race = Race(race_date="2024-01-01", race_no=3, venue="沙田", surface="草地",
                    distance=1200, class_level="G1", rail_position="A", going="好地")
        race.entries = []
        analysis = HorseAnalysis(horse_no=99, horse_name="Ghost", win_score=50, place_score=40, value_score=30, risk_score=20)
        result = _serialize_horse(race, analysis)
        assert result["horse_no"] == 99
        assert result["profile"]["draw"] is None


class TestSerializeRank:
    def test_basic(self):
        analysis = HorseAnalysis(horse_no=1, horse_name="金钻贵人",
                                 win_score=90, place_score=80, value_score=70, risk_score=30,
                                 positive_tags=["近况稳定"])
        result = _serialize_rank(analysis)
        assert result["horse_no"] == 1
        assert result["scores"]["win"] == 90

    def test_none(self):
        assert _serialize_rank(None) is None


class TestHaiouPayload:
    def test_basic_structure(self):
        race = Race(race_date="2024-01-01", race_no=3, race_name="精英杯",
                    venue="沙田", surface="草地", distance=1200, class_level="G1",
                    rail_position="A+3", going="好地")
        race.entries = [HorseEntry(horse_no=1, horse_name="金钻贵人", win_odds=3.5, place_odds=1.5)]

        h = HorseAnalysis(horse_no=1, horse_name="金钻贵人",
                          win_score=90, place_score=80, value_score=70, risk_score=30,
                          positive_tags=["近况稳定"])
        analysis = RaceAnalysis(
            race=race, horse_analyses=[h],
            missing_fields=[], race_context="精英赛", key_factors=["速度"],
            pace_summary="快步速", pace_beneficiaries=["后上马"], pace_risks=["前领马"],
        )
        payload = _haiou_payload(analysis)
        assert payload["mode"] == "haiou"
        assert "system_prompt" in payload
        data = payload["data"]
        assert data["race"]["race_no"] == 3
        assert data["pace"]["summary"] == "快步速"
        assert data["rankings"]["first"] is not None

    def test_handles_missing_ranks(self):
        race = Race(race_date="2024-01-01", race_no=3, venue="沙田", surface="草地",
                    distance=1200, class_level="G1", rail_position="A", going="好地")
        race.entries = []
        h = HorseAnalysis(horse_no=1, horse_name="Tester", win_score=10, place_score=10, value_score=10, risk_score=10)
        analysis = RaceAnalysis(race=race, horse_analyses=[h], missing_fields=[],
                                race_context="", key_factors=[], pace_summary="",
                                pace_beneficiaries=[], pace_risks=[])
        payload = _haiou_payload(analysis)
        assert payload["mode"] == "haiou"