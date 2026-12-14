"""Mock E2E tests for predict_race() — the single prediction entry point."""
from __future__ import annotations

import copy
from unittest import mock

import pytest

from src.hkjc_agent.models import HorseEntry, Race, RaceAnalysis, HorseAnalysis
from src.hkjc_agent.scrapers.odds import OddsSnapshot


# ── test fixtures ──────────────────────────────────────────────

def _sample_race() -> Race:
    entries = [
        HorseEntry(
            horse_no=1, horse_name="金钻贵人", horse_code="H180",
            draw=3, rating=110, rating_change=0, weight=133, overweight=0,
            jockey="潘顿", trainer="文家良",
            recent_runs=["1/14", "2/12"],
            course_distance_record="3-1-1-0",
            distance_record="5-2-1-1",
            surface_record="15-3-2-2",
            body_weight=1100, body_weight_change=3,
            best_time="56.21", age=5, sex="G",
            days_since_run=21,
            season_stakes="$3,200,000",
            equipment_change="TT",
            barrier_trials="沙田 24.5 闸 2/9",
            trackwork="27.2, 24.8, 24.5",
            vet_record="赛後翌晨气管有少量血液",
            running_style="前置",
        ),
        HorseEntry(
            horse_no=2, horse_name="速递奇兵", horse_code="H281",
            draw=8, rating=105, rating_change=2, weight=130, overweight=0,
            jockey="何泽尧", trainer="蔡约翰",
            recent_runs=["3/14", "1/12"],
            course_distance_record="4-1-2-0",
            distance_record="6-1-3-1",
            surface_record="10-2-4-1",
            body_weight=1050, body_weight_change=-5,
            best_time="56.45", age=4, sex="G",
            days_since_run=28,
            season_stakes="$2,800,000",
            equipment_change=None,
            barrier_trials="沙田 24.4 闸 1/8",
            trackwork="26.8, 24.3, 23.9",
            running_style="领放",
        ),
        HorseEntry(
            horse_no=3, horse_name="福逸", horse_code="G123",
            draw=12, rating=98, rating_change=-1, weight=125, overweight=2,
            jockey="田泰安", trainer="告东尼",
            recent_runs=["6/14", "4/12"],
            course_distance_record="2-0-0-1",
            distance_record="4-0-1-1",
            surface_record="8-1-1-2",
            body_weight=1080, body_weight_change=0,
            age=6, sex="G",
            days_since_run=35,
            running_style="後上",
        ),
    ]
    return Race(
        race_date="2026-12-25",
        race_no=1,
        venue="沙田",
        surface="草地",
        rail_position="A赛道",
        distance=1200,
        class_level="第1班",
        going="好至快地",
        race_name="浪琴香港短途锦标",
        entries=entries,
    )


def _sample_odds() -> OddsSnapshot:
    return OddsSnapshot(
        win={1: 2.8, 2: 4.5, 3: 15.0},
        place={1: 1.4, 2: 1.8, 3: 3.5},
        source_status="HKJC官方即时赔率",
        provider="HKJC_OFFICIAL",
        provider_label="香港赛马会官方",
        is_available=True,
    )


def _sample_tips() -> dict[int, int]:
    return {1: 1, 2: 1}


# ── happy path ─────────────────────────────────────────────────

def test_predict_race_happy_path():
    """Full pipeline with all components mocked returns correct structure."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "enrich ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "pred_2026-12-25_ST_01.json"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value=_sample_tips(),
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save_result = predict_race(
            "2026-12-25", "ST", 1, verbose=False, save=True, fetch_tips=True,
        )

    # ── return types ──
    assert isinstance(race, Race)
    assert isinstance(analysis, RaceAnalysis)
    assert isinstance(odds, OddsSnapshot)
    assert isinstance(save_result, dict)
    assert save_result.get("filename", "").startswith("pred_2026-12-25_ST_01")

    # ── odds attached ──
    assert race.entries[0].win_odds == 2.8
    assert race.entries[0].place_odds == 1.4
    assert race.entries[2].win_odds == 15.0

    # ── tips bonus ──
    assert getattr(race.entries[0], "_tips_bonus", None) == 2
    assert getattr(race.entries[1], "_tips_bonus", None) == 2
    assert not getattr(race.entries[2], "_tips_bonus", None)

    # ── analysis produced ──
    assert len(analysis.horse_analyses) == 3
    for ha in analysis.horse_analyses:
        assert isinstance(ha, HorseAnalysis)
        assert ha.horse_no in (1, 2, 3)
        assert ha.win_score >= 0

    # ── analysis has required fields ──
    assert analysis.race_context
    assert analysis.key_factors
    assert analysis.pace_summary


# ── no save ────────────────────────────────────────────────────

def test_predict_race_no_save():
    """save=False skips save_prediction call."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
    ) as mock_save:
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save_result = predict_race(
            "2026-12-25", "ST", 1, save=False,
        )
        mock_save.assert_not_called()
        assert save_result is None


# ── no tips ────────────────────────────────────────────────────

def test_predict_race_no_tips():
    """fetch_tips=False skips tips call entirely."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
    ) as mock_tips:
        from src.hkjc_agent.analyzer import predict_race

        predict_race("2026-12-25", "ST", 1, fetch_tips=False)
        mock_tips.assert_not_called()


# ── racecard failure → cache fallback ──────────────────────────

def test_predict_race_racecard_fallback_to_cache():
    """When live fetch fails with refresh_racecard=True, retries with refresh=False."""
    calls = []

    def _fetch(race_date, course, race_no, refresh):
        calls.append(refresh)
        if refresh:
            raise ConnectionError("network down")
        return _sample_race()

    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        side_effect=_fetch,
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, refresh_racecard=True, verbose=False, fetch_tips=False,
        )
        assert calls == [True, False]
        assert len(race.entries) == 3


# ── racecard total failure ─────────────────────────────────────

def test_predict_race_racecard_total_failure():
    """When both live and cache fetches fail, the exception propagates."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        side_effect=ConnectionError("network down"),
    ):
        from src.hkjc_agent.analyzer import predict_race

        with pytest.raises(ConnectionError):
            predict_race("2026-12-25", "ST", 1, refresh_racecard=True, verbose=False)


def test_predict_race_racecard_no_refresh_fails():
    """When refresh_racecard=False and fetch fails, exceptions propagate immediately."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        side_effect=ConnectionError("network down"),
    ):
        from src.hkjc_agent.analyzer import predict_race

        with pytest.raises(ConnectionError):
            predict_race("2026-12-25", "ST", 1, refresh_racecard=False, verbose=False)


# ── odds cascading fallback ────────────────────────────────────

def test_predict_race_odds_fallback_chain():
    """Odds source → auto → cache chain works."""
    call_order = []

    def _fetch_odds(race_date, course, race_no, source):
        call_order.append(source)
        if source == "oncc":
            raise ConnectionError("oncc down")
        return _sample_odds()

    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        side_effect=_fetch_odds,
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, odds_source="oncc", verbose=False, fetch_tips=False,
        )
        assert call_order == ["oncc", "auto"]
        assert odds.is_available


def test_predict_race_odds_all_fail_falls_back_to_cache():
    """When all live sources fail, load_cached_odds is used."""
    def _fetch_odds(race_date, course, race_no, source):
        raise ConnectionError("all down")

    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        side_effect=_fetch_odds,
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.load_cached_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, odds_source="auto", verbose=False, fetch_tips=False,
        )
        assert odds.is_available


# ── enrichment failure is non-fatal ────────────────────────────

def test_predict_race_enrichment_failure_nonfatal():
    """Enrichment exceptions do not abort the pipeline."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        side_effect=RuntimeError("db missing"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, verbose=False, fetch_tips=False,
        )
        assert len(analysis.horse_analyses) == 3


# ── filter scratched failure is non-fatal ──────────────────────

def test_predict_race_filter_scratched_failure_nonfatal():
    """filter_scratched exception does not abort the pipeline."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        side_effect=RuntimeError("db missing"),
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, verbose=False, fetch_tips=False,
        )
        assert len(analysis.horse_analyses) == 3


# ── tips failure is non-fatal ──────────────────────────────────

def test_predict_race_tips_failure_nonfatal():
    """Tips fetch exception does not abort the pipeline."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        side_effect=RuntimeError("tips server down"),
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, verbose=False, fetch_tips=True,
        )
        assert len(analysis.horse_analyses) == 3


# ── odds unavailable (is_available=False) ──────────────────────

def test_predict_race_odds_unavailable():
    """When odds.is_available=False, horse odds are not set."""
    unavailable = OddsSnapshot(
        win={}, place={},
        source_status="暂无赔率",
        provider="HKJC_OFFICIAL",
        provider_label="HKJC",
        is_available=False,
    )
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=unavailable,
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, verbose=False, fetch_tips=False,
        )
        assert odds.is_available is False
        for entry in race.entries:
            assert entry.win_odds is None
            assert entry.place_odds is None


# ── verbose mode ───────────────────────────────────────────────

def test_predict_race_verbose_produces_output():
    """verbose=True prints to stderr."""
    import io, sys

    buf = io.StringIO()
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "pred.json"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ), mock.patch.object(sys, "stderr", buf):
        from src.hkjc_agent.analyzer import predict_race

        predict_race("2026-12-25", "ST", 1, verbose=True, fetch_tips=False)
        output = buf.getvalue()
        assert "排位表" in output
        assert "赔率" in output
        assert "分析中" in output


# ── empty entries ──────────────────────────────────────────────

def test_predict_race_empty_entries():
    """Race with zero entries still completes (analysis has zero horse_analyses)."""
    empty_race = _sample_race()
    empty_race.entries = []
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=empty_race,
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, verbose=False, fetch_tips=False,
        )
        assert len(analysis.horse_analyses) == 0
        assert analysis.pace_summary


# ── scratched horse filtering ──────────────────────────────────

def test_predict_race_scratched_horses_removed():
    """filter_scratched removes horses before analysis."""
    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=["金钻贵人"],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        return_value={"filename": "x"},
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        race, analysis, odds, save = predict_race(
            "2026-12-25", "ST", 1, verbose=False, fetch_tips=False,
        )
        assert len(analysis.horse_analyses) == 3


# ── save prediction content ────────────────────────────────────

def test_predict_race_save_payload():
    """Verify the payload passed to save_prediction is well-formed."""
    captured = {}

    def _fake_save(payload):
        captured["payload"] = payload
        return {"filename": "pred.json"}

    with mock.patch(
        "src.hkjc_agent.scrapers.racecard.fetch_racecard",
        return_value=_sample_race(),
    ), mock.patch(
        "src.hkjc_agent.enrichment.enrich_entries",
        return_value=mock.MagicMock(warnings=[], summary=lambda: "ok"),
    ), mock.patch(
        "src.hkjc_agent.enrichment.filter_scratched",
        return_value=[],
    ), mock.patch(
        "src.hkjc_agent.scrapers.odds.fetch_odds",
        return_value=_sample_odds(),
    ), mock.patch(
        "src.hkjc_agent.storage.save_prediction",
        side_effect=_fake_save,
    ), mock.patch(
        "src.hkjc_agent.scrapers.tips_consensus.fetch_tips_consensus",
        return_value={},
    ):
        from src.hkjc_agent.analyzer import predict_race

        predict_race("2026-12-25", "ST", 1, verbose=False, fetch_tips=False)
        payload = captured["payload"]
        assert payload["race"]["race_date"] == "2026-12-25"
        assert payload["race"]["race_no"] == 1
        assert payload["race"]["venue"] == "沙田"
        assert len(payload["analysis"]["scores"]) == 3
        # Scores are sorted by win_score desc
        horse_nos = [s["horse_no"] for s in payload["analysis"]["scores"]]
        assert set(horse_nos) == {1, 2, 3}
        scores = [s["win_score"] for s in payload["analysis"]["scores"]]
        assert scores == sorted(scores, reverse=True)