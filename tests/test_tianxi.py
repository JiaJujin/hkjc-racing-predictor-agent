"""Tests for tianxi_client.py and tianxi_vet.py — CSV parsing, risk classification."""
from __future__ import annotations

import pytest
from src.hkjc_agent.tianxi_client import _parse_csv
from src.hkjc_agent.tianxi_vet import (
    _classify_risk,
    _is_vet_scratch,
    _strip_html,
    _extract_vet_issues,
    vet_risk_score_from_profile,
    vet_record_text,
)


class TestParseCsv:
    """Test CSV parsing with BOM and embedded content."""

    def test_simple_csv(self):
        text = "col_a,col_b\nval1,val2\nval3,val4"
        rows = _parse_csv(text)
        assert len(rows) == 2
        assert rows[0]["col_a"] == "val1"
        assert rows[0]["col_b"] == "val2"

    def test_with_bom(self):
        text = "\ufeffcol_a,col_b\nval1,val2"
        rows = _parse_csv(text)
        assert len(rows) == 1
        assert rows[0]["col_a"] == "val1"

    def test_horse_racing_cols(self):
        text = "race_date,horse_name,horse_no\n2024-01-01,金钻贵人,1\n2024-01-01,速递奇兵,2"
        rows = _parse_csv(text)
        assert len(rows) == 2
        assert rows[0]["horse_name"] == "金钻贵人"
        assert rows[0]["horse_no"] == "1"

    def test_empty(self):
        text = "col_a,col_b\n"
        rows = _parse_csv(text)
        assert rows == []

    def test_quoted_fields(self):
        text = 'col_a,col_b\n"hello, world",simple\nbye,"normal"'
        rows = _parse_csv(text)
        assert len(rows) == 2
        assert rows[0]["col_a"] == "hello, world"


class TestClassifyRisk:
    """Veterinary risk classification from text."""

    def test_high_risk(self):
        assert _classify_risk("不良於行，退出比赛") == "high"
        assert _classify_risk("lame 跛行") == "high"
        assert _classify_risk("骨折 fracture") == "high"
        assert _classify_risk("肌腱 injury") == "high"
        assert _classify_risk("气管内有血") == "high"
        assert _classify_risk("heart irregular 心率不正") == "high"
        assert _classify_risk("因健康理由退出") == "high"
        assert _classify_risk("unfit veterinary advice") == "high"

    def test_medium_risk(self):
        assert _classify_risk("表现令人失望") == "medium"
        assert _classify_risk("poor performance 表现欠佳") == "medium"
        assert _classify_risk("发烧后恢复") == "medium"
        assert _classify_risk("castration 阉割") == "medium"
        assert _classify_risk("喘鸣") == "medium"

    def test_none_risk(self):
        assert _classify_risk("正常出赛") == "none"
        assert _classify_risk("running well") == "none"
        assert _classify_risk("") == "none"

    def test_high_takes_priority(self):
        """High-risk keywords should take priority over medium."""
        # "poor performance" is medium, "bleeding" is high
        assert _classify_risk("poor performance, bleeding") == "high"


class TestIsVetScratch:
    """Detect if a scratch reason is vet-related."""

    def test_vet_reasons(self):
        assert _is_vet_scratch("兽医检查后退出") is True
        assert _is_vet_scratch("不适宜出赛") is True
        assert _is_vet_scratch("veterinary advice, withdrawn") is True
        assert _is_vet_scratch("不良於行") is True

    def test_non_vet_reasons(self):
        assert _is_vet_scratch("骑师更换") is False
        assert _is_vet_scratch("马主决定退出") is False
        assert _is_vet_scratch("") is False


class TestStripHtml:
    def test_basic(self):
        assert _strip_html("<p>hello</p>") == "hello"
        assert _strip_html("<br/>text") == "text"
        assert _strip_html("no html") == "no html"

    def test_nested(self):
        assert _strip_html("<div><span>text</span></div>") == "text"


class TestExtractVetIssues:
    def test_vet_note_takes_priority(self):
        incidents = [
            {
                "race_date": "2024-01-01",
                "veterinary_note": "不良於行，兽医检查",
                "incident_text": "irrelevant",
                "race_no": "1",
                "venue": "沙田",
                "horse_no": "1",
            }
        ]
        issues = _extract_vet_issues(incidents)
        assert len(issues) == 1
        assert issues[0]["risk_level"] == "high"
        assert issues[0]["date"] == "2024-01-01"

    def test_incident_text_fallback(self):
        incidents = [
            {
                "race_date": "2024-01-02",
                "veterinary_note": "",
                "incident_text": "兽医检查后，表现令人失望",
                "race_no": "2",
                "venue": "跑马地",
                "horse_no": "2",
            }
        ]
        issues = _extract_vet_issues(incidents)
        assert len(issues) == 1

    def test_no_vet_content_skipped(self):
        incidents = [
            {
                "race_date": "2024-01-01",
                "veterinary_note": "",
                "incident_text": "ran well, no issues",
                "race_no": "1",
                "venue": "沙田",
                "horse_no": "1",
            }
        ]
        issues = _extract_vet_issues(incidents)
        assert len(issues) == 0

    def test_sorted_by_date_desc(self):
        incidents = [
            {"race_date": "2024-01-01", "veterinary_note": "兽医检查", "incident_text": "", "race_no": "1", "venue": "沙田", "horse_no": "1"},
            {"race_date": "2024-03-15", "veterinary_note": "兽医检查", "incident_text": "", "race_no": "2", "venue": "沙田", "horse_no": "1"},
        ]
        issues = _extract_vet_issues(incidents)
        assert issues[0]["date"] == "2024-03-15"


class TestVetRiskScore:
    def test_none_profile(self):
        assert vet_risk_score_from_profile(None) == 0

    def test_with_score(self):
        profile = {"risk_score": 8}
        assert vet_risk_score_from_profile(profile) == 8

    def test_no_score_key(self):
        profile = {"risk_level": "high"}
        assert vet_risk_score_from_profile(profile) == 0


class TestVetRecordText:
    def test_none(self):
        assert vet_record_text(None) is None

    def test_scratch(self):
        profile = {"scratch": True, "scratch_reason": "兽医检查后退出", "vet_scratch": True}
        result = vet_record_text(profile)
        assert "退赛" in result
        assert "兽医" in result

    def test_last_check(self):
        profile = {"scratch": False, "last_vet_check": "2024-01-01", "last_vet_result": "通过检查"}
        result = vet_record_text(profile)
        assert "上次检查" in result

    def test_bare_profile(self):
        profile = {"scratch": False, "risk_level": "medium", "issue_count": 3}
        result = vet_record_text(profile)
        assert "3条历史记录" in result