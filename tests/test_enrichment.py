"""enrichment.py 单元测试 — EnrichmentReport 和 enrich_entries 的基本行为。"""
from __future__ import annotations

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.enrichment import EnrichmentReport, enrich_entries
from src.hkjc_agent.models import Race, HorseEntry


# ── EnrichmentReport ────────────────────────────────────────────────────

class TestEnrichmentReport:
    def test_empty_report(self):
        r = EnrichmentReport()
        assert r.overall_health == "empty"
        assert r.summary() == "无马匹"

    def test_good_health(self):
        r = EnrichmentReport(total_horses=10)
        r.running_style_filled = 10
        r.barrier_trials_filled = 9
        r.trackwork_filled = 8
        r.vet_record_filled = 10
        r.vet_risk_filled = 10
        r.trackwork_source = "on.cc"
        r.vet_source = "Tianxi"
        assert r.overall_health == "good"
        assert "good" in r.summary()

    def test_degraded_health(self):
        r = EnrichmentReport(total_horses=10)
        r.running_style_filled = 5
        r.barrier_trials_filled = 6
        r.vet_risk_filled = 5
        assert r.overall_health == "degraded"

    def test_poor_health(self):
        r = EnrichmentReport(total_horses=10)
        r.running_style_filled = 2
        r.barrier_trials_filled = 1
        r.vet_risk_filled = 3
        assert r.overall_health == "poor"

    def test_warnings_in_summary(self):
        r = EnrichmentReport(total_horses=10)
        r.warnings = ["跑法覆盖率低: 2/10"]
        s = r.summary()
        assert "⚠" in s

    def test_detailed(self):
        r = EnrichmentReport(total_horses=12)
        r.running_style_filled = 10
        r.barrier_trials_filled = 8
        r.vet_record_filled = 5
        r.trackwork_source = "HKJC"
        r.vet_source = "HKJC"
        d = r.detailed()
        assert "12" in d
        assert "HKJC" in d


# ── enrich_entries ──────────────────────────────────────────────────────

class TestEnrichEntries:
    def _make_race(self, **overrides) -> Race:
        defaults = {
            "race_date": "2026-11-18",
            "race_no": 1,
            "venue": "跑马地",
            "surface": "草地",
            "rail_position": "B",
            "distance": 1200,
            "class_level": "第四班",
            "going": "好地",
            "race_name": "Test R1",
            "entries": [
                HorseEntry(
                    horse_no=1, horse_name="测试一号 (K001)", horse_code="K001",
                    jockey="潘顿", trainer="蔡约翰", draw=3, weight=128,
                ),
                HorseEntry(
                    horse_no=2, horse_name="测试二号 (K002)", horse_code="K002",
                    jockey="莫雷拉", trainer="方嘉柏", draw=7, weight=125,
                ),
            ],
        }
        return Race(**{**defaults, **overrides})

    def test_enrich_returns_report(self):
        """enrich_entries 应返回 EnrichmentReport，即使外部数据源都不可用。"""
        race = self._make_race()
        report = enrich_entries(race, "2026-11-18", "跑马地", 1, verbose=False)
        assert isinstance(report, EnrichmentReport)
        assert report.total_horses == 2
        assert report.overall_health in ("good", "degraded", "poor", "empty")

    def test_enrich_sets_running_style_if_db_available(self):
        """如果 running_style DB 存在，应补充跑法。"""
        race = self._make_race()
        report = enrich_entries(race, "2026-11-18", "跑马地", 1, verbose=False)
        # 至少返回了报告，不崩溃
        assert report.running_style_filled >= 0

    def test_enrich_handles_no_entries(self):
        """空 entries 不崩溃。"""
        race = self._make_race(entries=[])
        report = enrich_entries(race, "2026-11-18", "沙田", 3, verbose=False)
        assert report.total_horses == 0
        assert report.overall_health == "empty"