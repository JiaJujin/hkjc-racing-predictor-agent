"""scraper 解析函数测试 — 只测纯解析，不测网络请求。"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from src.hkjc_agent.scrapers.oncc_odds import parse_oncc_html
from src.hkjc_agent.scrapers.results import parse_results_html
from src.hkjc_agent.scrapers.racecard import (
    _english_date_to_iso,
    _going_to_chinese,
    _parse_class_level,
    _parse_entries,
    _parse_race_title,
    _parse_surface_course_distance,
    _to_int as racecard_to_int,
    _venue_to_chinese,
    parse_racecard_html,
)
from src.hkjc_agent.scrapers.odds import (
    _normalize_odds_map,
    _odds_cache_path,
    _parse_provider_payload,
    _to_float,
    _to_int as odds_to_int,
    OddsSnapshot,
    load_cached_odds,
    save_cached_odds,
)


@pytest.fixture
def _test_tmp():
    """项目本地临时目录，避免 sandbox 限制 pytest 系统 tmp_path。"""
    import uuid
    d = Path("data") / "cache" / ("_test_" + uuid.uuid4().hex[:8])
    d.mkdir(parents=True, exist_ok=True)
    yield d
    import shutil
    shutil.rmtree(d, ignore_errors=True)


# ═══════════════════════════════════════════════════════════════════════
# odds.py — 纯解析函数
# ═══════════════════════════════════════════════════════════════════════

class TestOddsToInt:
    def test_digit(self):
        assert odds_to_int("3") == 3
        assert odds_to_int(3) == 3
        assert odds_to_int("  7  ") == 7

    def test_non_digit(self):
        assert odds_to_int("abc") is None
        assert odds_to_int("12.5") is None
        assert odds_to_int("") is None

    def test_none(self):
        assert odds_to_int(None) is None


class TestOddsToFloat:
    def test_valid(self):
        assert _to_float("3.5") == 3.5
        assert _to_float(3.5) == 3.5
        assert _to_float("  7.0  ") == 7.0

    def test_invalid(self):
        assert _to_float("abc") is None
        assert _to_float("") is None

    def test_none(self):
        assert _to_float(None) is None


class TestNormalizeOddsMap:
    def test_valid(self):
        result = _normalize_odds_map({"1": 3.5, "3": "12.0"})
        assert result == {1: 3.5, 3: 12.0}

    def test_mixed_keys(self):
        result = _normalize_odds_map({1: 5.0, "2": "8.5"})
        assert result == {1: 5.0, 2: 8.5}

    def test_invalid_keys_skipped(self):
        result = _normalize_odds_map({"abc": 5.0, "3": "xyz"})
        assert result == {}

    def test_non_dict(self):
        assert _normalize_odds_map(None) == {}
        assert _normalize_odds_map([]) == {}


class TestParseProviderPayload:
    def test_win_place_top_level(self):
        result = _parse_provider_payload({"win": {"1": 3.5}, "place": {"1": 1.8}})
        win, place = result
        assert win == {1: 3.5}
        assert place == {1: 1.8}

    def test_list_format(self):
        result = _parse_provider_payload([
            {"horse_no": 1, "win": 4.0, "place": 2.0},
            {"horse_no": 3, "win": 12.0, "place": 3.5},
        ])
        win, place = result
        assert win == {1: 4.0, 3: 12.0}
        assert place == {1: 2.0, 3: 3.5}

    def test_alt_field_names(self):
        result = _parse_provider_payload([
            {"horseNo": 2, "winOdds": "6.5", "placeOdds": 2.2},
        ])
        win, place = result
        assert win == {2: 6.5}
        assert place == {2: 2.2}

    def test_empty(self):
        win, place = _parse_provider_payload({})
        assert win == {}
        assert place == {}


class TestOddsCacheRoundTrip:
    def test_save_and_load(self, monkeypatch):
        import shutil
        base = Path("data/cache/_test_odds")
        d = base / "cache" / "odds"
        monkeypatch.setattr("src.hkjc_agent.scrapers.odds.ODDS_CACHE_DIR", d)
        # Clean from any previous failed run
        shutil.rmtree(base, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        try:
            save_cached_odds(
                "2026-12-25", "HV", 3,
                win={1: 3.5, 2: 12.0},
                place={1: 1.8, 2: 3.5},
                provider="HKJC_OFFICIAL",
                provider_label="HKJC",
                source_status="ok",
            )
            files = list(d.glob("*.json"))
            assert len(files) == 1, f"No cache file in {d}"
            data = json.loads(files[0].read_text(encoding="utf-8"))
            assert data["provider"] == "HKJC_OFFICIAL"
            assert data["win"]["1"] == 3.5
            snapshot = load_cached_odds("2026-12-25", "HV", 3)
            assert snapshot.is_available is True
            assert snapshot.win == {1: 3.5, 2: 12.0}
        finally:
            shutil.rmtree(base, ignore_errors=True)

    def test_load_nonexistent(self):
        snapshot = load_cached_odds("2099-01-01", "XX", 99)
        assert snapshot.is_available is False

    def test_save_empty_skips(self, monkeypatch):
        import shutil
        base = Path("data/cache/_test_odds_empty")
        d = base / "cache" / "odds"
        monkeypatch.setattr("src.hkjc_agent.scrapers.odds.ODDS_CACHE_DIR", d)
        shutil.rmtree(base, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        try:
            save_cached_odds("2026-12-25", "HV", 3, win={}, place={})
            assert not list(d.glob("*.json"))
        finally:
            shutil.rmtree(base, ignore_errors=True)


class TestOddsCachePath:
    def test_path_format(self):
        path = _odds_cache_path("2026-11-29", "ST", 5)
        assert "2026-11-29" in str(path)
        assert "ST" in str(path)
        assert "R5" in str(path)
        assert path.suffix == ".json"


# ═══════════════════════════════════════════════════════════════════════
# racecard.py — 纯解析函数
# ═══════════════════════════════════════════════════════════════════════

class TestRacecardToInt:
    def test_valid(self):
        assert racecard_to_int("42") == 42
        assert racecard_to_int("-5") == -5

    def test_with_comma(self):
        assert racecard_to_int("1,200") == 1200

    def test_invalid(self):
        assert racecard_to_int("") is None
        assert racecard_to_int("3.5") is None
        assert racecard_to_int("abc") is None


class TestEnglishDateToIso:
    def test_normal(self):
        assert _english_date_to_iso("November 29, 2026") == "2026-11-29"

    def test_january(self):
        assert _english_date_to_iso("January 01, 2025") == "2025-01-01"

    def test_invalid_returns_original(self):
        assert _english_date_to_iso("garbage") == "garbage"


class TestVenueToChinese:
    def test_hv(self):
        assert _venue_to_chinese("Happy Valley") == "跑马地"

    def test_st(self):
        assert _venue_to_chinese("Sha Tin") == "沙田"

    def test_unknown(self):
        assert _venue_to_chinese("Mong Kok") == "Mong Kok"


class TestGoingToChinese:
    def test_all_mappings(self):
        assert _going_to_chinese("Good to Firm") == "好至快地"
        assert _going_to_chinese("Good") == "好地"
        assert _going_to_chinese("Good to Yielding") == "好至黏地"
        assert _going_to_chinese("Yielding") == "黏地"
        assert _going_to_chinese("Soft") == "软地"
        assert _going_to_chinese("Heavy") == "大烂地"
        assert _going_to_chinese("Firm") == "快地"

    def test_unknown_returns_original(self):
        assert _going_to_chinese("Muddy") == "Muddy"


class TestParseRaceTitle:
    def test_normal(self):
        html = "Race 3 - THE TEST CUP"
        race_no, name = _parse_race_title(html)
        assert race_no == 3
        assert name == "THE TEST CUP"

    def test_fallback(self):
        html = "no race title here"
        race_no, name = _parse_race_title(html)
        assert race_no == 1


class TestParseSurfaceCourseDistance:
    def test_full_fields(self):
        html = 'Turf, "B+2" Course, 1400M, Good to Firm'
        surface, rail, dist, going = _parse_surface_course_distance(html)
        assert surface == "草地"
        assert rail == "B+2"
        assert dist == 1400
        assert going == "好至快地"

    def test_all_weather(self):
        html = "All Weather Track, 1200M, Good"
        surface, rail, dist, going = _parse_surface_course_distance(html)
        assert surface == "全天候泥地"
        assert dist == 1200
        assert going == "好地"

    def test_no_rail(self):
        html = "Turf, 1800M, Good"
        surface, rail, dist, going = _parse_surface_course_distance(html)
        assert surface == "草地"
        assert rail == ""
        assert dist == 1800

    def test_no_going(self):
        html = 'Turf, "A" Course, 1000M'
        surface, rail, dist, going = _parse_surface_course_distance(html)
        assert surface == "草地"
        assert rail == "A"
        assert going == "官方页面未提供"


class TestParseClassLevel:
    def test_class_4(self):
        html = "Class 4 Handicap"
        assert _parse_class_level(html) == "第四班"

    def test_class_1(self):
        html = "Class 1"
        assert _parse_class_level(html) == "第一班"

    def test_group_race(self):
        html = "Group 1 Stakes"
        assert _parse_class_level(html) == "一级赛"

    def test_unknown(self):
        html = "some random text"
        assert _parse_class_level(html) == "未知班次"


class TestParseEntries:
    def test_valid_row(self):
        html = '''
        <tr class="f_tac f_fs13">
        <td>1</td><td>1/2/3/4/5/6</td><td></td><td>HORSE A</td><td>H123</td>
        <td>128</td><td>Z Purton</td><td>0</td><td>5</td><td>P F Yiu</td>
        <td></td><td>60</td><td>+2</td><td>1100</td><td>-5</td>
        <td>1.22.3</td><td>5</td><td></td><td>G</td><td>$500K</td>
        <td></td><td>21</td><td>TT</td>
        </tr>
        '''
        entries = _parse_entries(html)
        assert len(entries) == 1
        e = entries[0]
        assert e.horse_no == 1
        assert e.horse_name == "HORSE A"
        assert e.horse_code == "H123"
        assert e.draw == 5
        assert e.rating == 60
        assert e.rating_change == 2
        assert e.weight == 128
        assert e.overweight == 0
        assert e.jockey == "Z Purton"
        assert e.trainer == "P F Yiu"
        assert e.recent_runs == ["1", "2", "3", "4", "5", "6"]
        assert e.body_weight == 1100
        assert e.body_weight_change == -5
        assert e.best_time == "1.22.3"
        assert e.age == 5
        assert e.sex == "G"
        assert e.days_since_run == 21
        assert e.equipment_change == "TT"

    def test_invalid_row_skipped(self):
        html = '<tr class="f_tac f_fs13"><td>H</td></tr>'
        entries = _parse_entries(html)
        assert entries == []

    def test_too_short_row_skipped(self):
        html = '<tr class="f_tac f_fs13"><td>1</td><td>2</td></tr>'
        entries = _parse_entries(html)
        assert entries == []


# ── 端到端 HTML 解析 ─────────────────────────────────────────────

RACECARD_SAMPLE = """
<html><head><title>Race Card</title></head><body>
<table class="table_bd f_tac f_fs13">
<tr><td colspan="23" class="f_fl">Race 5 - THE JOCKEY CLUB CUP</td></tr>
<tr><td colspan="23" class="f_fl">Sunday, November 29, 2026, Sha Tin, 15:35</td></tr>
<tr><td colspan="23" class="f_fl">Turf, "A" Course, 1600M, Good</td></tr>
<tr><td colspan="23" class="f_fl">Class 2</td></tr>
</table>

<table>
<tr class="f_tac f_fs13">
<td>1</td><td>1/2/3/4/5/6</td><td></td><td>GOLDEN SIXTY</td><td>C238</td>
<td>133</td><td>C Y Ho</td><td>0</td><td>3</td><td>K W Lui</td>
<td></td><td>120</td><td>0</td><td>1100</td><td>0</td>
<td>1.33.5</td><td>7</td><td></td><td>G</td><td>$2.5M</td>
<td></td><td>28</td><td>TT</td>
</tr>
<tr class="f_tac f_fs13">
<td>2</td><td>2/1/1/3/4/2</td><td></td><td>ROMANTIC WARRIOR</td><td>E486</td>
<td>130</td><td>J McDonald</td><td>0</td><td>7</td><td>D J Hall</td>
<td></td><td>118</td><td>+5</td><td>1150</td><td>+10</td>
<td>1.32.8</td><td>6</td><td></td><td>G</td><td>$3.2M</td>
<td></td><td>21</td><td>B</td>
</tr>
</table>
</body></html>
"""


class TestParseRacecardHtml:
    def test_full_parse(self):
        race = parse_racecard_html(RACECARD_SAMPLE, source_url="http://test")
        assert race.race_no == 5
        assert "JOCKEY CLUB CUP" in (race.race_name or "")
        assert race.venue == "沙田"
        assert race.surface == "草地"
        assert race.rail_position == "A"
        assert race.distance == 1600
        assert race.going == "好地"
        assert race.class_level == "第二班"
        assert len(race.entries) == 2
        # 第一匹马
        e1 = race.entries[0]
        assert e1.horse_no == 1
        assert e1.horse_name == "GOLDEN SIXTY"
        assert e1.horse_code == "C238"
        # 第二匹马
        e2 = race.entries[1]
        assert e2.horse_no == 2
        assert e2.horse_name == "ROMANTIC WARRIOR"
        assert e2.rating == 118
        assert e2.rating_change == 5

    def test_no_entries_raises(self):
        html = "<html><body>no table</body></html>"
        with pytest.raises(ValueError, match="未能从 HKJC"):
            parse_racecard_html(html)


# ═══════════════════════════════════════════════════════════════════════
# oncc_odds.py
# ═══════════════════════════════════════════════════════════════════════

ONCC_SAMPLE = """
<html>
<table class="stable">
<tr class="trf"><td>1</td><td><A HREF=...>HORSE ONE</A></td><td><font>3.5</font></td><td><font>1.8</font></td></tr>
<tr class="trs"><td>2</td><td><A HREF=...>HORSE TWO</A></td><td><font>12.0</font></td><td><font>3.2</font></td></tr>
<tr class="trf"><td>3</td><td><A HREF=...>HORSE THREE</A></td><td><font>8.5</font></td><td><font>2.4</font></td></tr>
</table>
</html>
"""


class TestParseOnccHtml:
    def test_basic_parse(self):
        result = parse_oncc_html(ONCC_SAMPLE)
        assert len(result) == 3
        assert result[1] == {"win": 3.5, "place": 1.8}
        assert result[2] == {"win": 12.0, "place": 3.2}
        assert result[3] == {"win": 8.5, "place": 2.4}

    def test_no_table(self):
        result = parse_oncc_html("<html>no table</html>")
        assert result == {}

    def test_invalid_number_skipped(self):
        html = """
        <table class="stable">
        <tr class="trf"><td>H</td><td>A</td><td><font>99</font></td><td><font>99</font></td></tr>
        </table>
        """
        result = parse_oncc_html(html)
        assert result == {}

    def test_odds_invalid_skipped(self):
        html = """
        <table class="stable">
        <tr class="trf"><td>1</td><td>A</td><td><font>SCR</font></td><td><font>---</font></td></tr>
        </table>
        """
        result = parse_oncc_html(html)
        assert result == {}


# ═══════════════════════════════════════════════════════════════════════
# results.py — 纯解析函数
# ═══════════════════════════════════════════════════════════════════════

RESULTS_SAMPLE = """
<html><body>
<div class="performance">
<table>
<tr><td>1</td><td>3</td><td>GOLDEN SIXTY (C238)</td><td>C Y Ho</td><td>K W Lui</td><td></td><td>-</td><td>3</td><td>N</td><td>14</td><td>1:33.20</td><td>4.5</td></tr>
<tr><td>2</td><td>7</td><td>ROMANTIC WARRIOR (E486)</td><td>J McDonald</td><td>D J Hall</td><td></td><td>-</td><td>7</td><td>1.5</td><td>14</td><td>1:33.45</td><td>3.2</td></tr>
<tr><td>3</td><td>1</td><td>CALIFORNIA SPANGLE</td><td>Z Purton</td><td>A S Cruz</td><td></td><td>-</td><td>1</td><td>2.0</td><td>14</td><td>1:33.80</td><td>2.8</td></tr>
</table>
</div>
</body></html>
"""


class TestParseResultsHtml:
    def test_full_parse(self):
        results = parse_results_html(RESULTS_SAMPLE)
        assert len(results) == 3
        assert results[0]["placing"] == 1
        assert results[0]["horse_no"] == 3
        assert results[0]["horse_name"] == "GOLDEN SIXTY"
        assert results[0]["jockey"] == "C Y Ho"
        assert results[0]["draw"] == 3
        assert results[0]["win_odds"] == 4.5

    def test_no_performance_div(self):
        results = parse_results_html("<html>no data</html>")
        assert results == []

    def test_empty_table(self):
        results = parse_results_html('<div class="performance"><table></table></div>')
        assert results == []


class TestCleanHorseName:
    def test_removes_brand(self):
        from src.hkjc_agent.scrapers.results import _clean_horse_name
        assert _clean_horse_name("GOLDEN SIXTY (C238)") == "GOLDEN SIXTY"

    def test_no_brand(self):
        from src.hkjc_agent.scrapers.results import _clean_horse_name
        assert _clean_horse_name("CALIFORNIA SPANGLE") == "CALIFORNIA SPANGLE"


# ═══════════════════════════════════════════════════════════════════════
# comments.py — 纯解析函数
# ═══════════════════════════════════════════════════════════════════════

COMMENTS_SAMPLE = """
<html><body>
<table>
<tr><td></td><td>1</td><td></td><td></td><td></td><td>Began awkwardly, checked near 800M, made some progress in straight. See racing incidents.</td></tr>
<tr><td></td><td>3</td><td></td><td></td><td></td><td>Raced wide throughout, weakened in straight.</td></tr>
<tr><td></td><td>5</td><td></td><td></td><td></td><td>Jumped only fairly, no clear run in straight, ran on well when clear.</td></tr>
</table>
</body></html>
"""


class TestParseCommentsHtml:
    def test_parse(self):
        from src.hkjc_agent.scrapers.comments import parse_comments_html
        comments = parse_comments_html(COMMENTS_SAMPLE)
        assert 1 in comments
        assert "受阻" in comments[1]
        assert "末段追势" in comments[1]
        assert 3 in comments
        assert "外叠" in comments[3]
        assert "末段转弱" in comments[3]
        assert 5 in comments
        assert "慢闸" in comments[5]
        assert "无位" in comments[5]
        assert "末段追势" in comments[5]

    def test_no_rows(self):
        from src.hkjc_agent.scrapers.comments import parse_comments_html
        assert parse_comments_html("<html></html>") == {}


class TestTagsFromComment:
    def test_slowly_away(self):
        from src.hkjc_agent.scrapers.comments import tags_from_comment
        tags = tags_from_comment("Slowly away, raced wide.")
        assert "慢闸" in tags
        assert "外叠" in tags

    def test_checked_bumped(self):
        from src.hkjc_agent.scrapers.comments import tags_from_comment
        tags = tags_from_comment("Checked at 800M, bumped, hung in.")
        assert "受阻" in tags
        assert "内闪/外闪" in tags

    def test_no_run(self):
        from src.hkjc_agent.scrapers.comments import tags_from_comment
        tags = tags_from_comment("Held up for clear running, no clear run.")
        assert "无位" in tags

    def test_weakened(self):
        from src.hkjc_agent.scrapers.comments import tags_from_comment
        tags = tags_from_comment("Led early, weakened in straight, faded.")
        assert "末段转弱" in tags

    def test_roarer(self):
        from src.hkjc_agent.scrapers.comments import tags_from_comment
        tags = tags_from_comment("Roarer. Poor performance.")
        assert "气管声" in tags

    def test_empty_comment(self):
        from src.hkjc_agent.scrapers.comments import tags_from_comment
        assert tags_from_comment("") == []


# ═══════════════════════════════════════════════════════════════════════
# Mock 测试 — fetch 级别（缓存/fallback）
# ═══════════════════════════════════════════════════════════════════════


class TestFetchRacecardFallback:
    """测试 fetch_racecard 的三层 fallback (缓存→网络→缓存兜底)。"""

    def test_cache_hit(self, monkeypatch, _test_tmp):
        """缓存存在时直接返回，不发起网络请求。"""
        from src.hkjc_agent.scrapers import racecard as rc_mod
        import shutil

        d = _test_tmp / "cache" / "test_rc"
        d.mkdir(parents=True)
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in "2026-12-25_ST_R3")
        cache_file = d / f"{safe}.html"
        cache_file.write_text(RACECARD_SAMPLE, encoding="utf-8")

        monkeypatch.setattr(rc_mod, "RACECARD_DETAIL_CACHE_DIR", d)

        called_network = False

        def _fake_fetch(url):
            nonlocal called_network
            called_network = True
            raise RuntimeError("should not be called")

        monkeypatch.setattr(rc_mod, "_fetch_html", _fake_fetch)

        race = rc_mod.fetch_racecard("2026-12-25", "ST", 3, refresh=False)
        assert not called_network
        assert race.race_no == 5
        shutil.rmtree(_test_tmp, ignore_errors=True)

    def test_network_ok_writes_cache(self, monkeypatch, _test_tmp):
        """网络成功时应写入缓存。"""
        from src.hkjc_agent.scrapers import racecard as rc_mod
        import shutil

        d = _test_tmp / "cache" / "test_rc2"
        monkeypatch.setattr(rc_mod, "RACECARD_DETAIL_CACHE_DIR", d)

        def _fake_fetch(url):
            return RACECARD_SAMPLE

        monkeypatch.setattr(rc_mod, "_fetch_html", _fake_fetch)

        race = rc_mod.fetch_racecard("2026-12-25", "ST", 3, refresh=True)
        assert race.race_no == 5

        # 缓存应该被写入
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in "2026-12-25_ST_R3")
        cache_file = d / f"{safe}.html"
        assert cache_file.exists()
        shutil.rmtree(_test_tmp, ignore_errors=True)

    def test_network_fails_cache_fallback(self, monkeypatch, _test_tmp):
        """网络失败但有缓存时，返回缓存数据。"""
        from src.hkjc_agent.scrapers import racecard as rc_mod
        import shutil

        d = _test_tmp / "cache" / "test_rc3"
        d.mkdir(parents=True)
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in "2026-12-25_ST_R3")
        cache_file = d / f"{safe}.html"
        cache_file.write_text(RACECARD_SAMPLE, encoding="utf-8")

        monkeypatch.setattr(rc_mod, "RACECARD_DETAIL_CACHE_DIR", d)

        def _fake_fetch(url):
            raise ConnectionError("HKJC 连接被重置")

        monkeypatch.setattr(rc_mod, "_fetch_html", _fake_fetch)

        race = rc_mod.fetch_racecard("2026-12-25", "ST", 3, refresh=True)
        assert race.race_no == 5
        assert getattr(race, "cached", False) is True
        shutil.rmtree(_test_tmp, ignore_errors=True)

    def test_network_fails_no_cache(self, monkeypatch, _test_tmp):
        """网络失败且无缓存时，抛出 RuntimeError。"""
        import pytest
        from src.hkjc_agent.scrapers import racecard as rc_mod
        import shutil

        d = _test_tmp / "cache" / "test_rc4"
        monkeypatch.setattr(rc_mod, "RACECARD_DETAIL_CACHE_DIR", d)

        def _fake_fetch(url):
            raise ConnectionError("HKJC 连接被重置")

        monkeypatch.setattr(rc_mod, "_fetch_html", _fake_fetch)

        with pytest.raises(RuntimeError, match="官方连接被重置"):
            rc_mod.fetch_racecard("2099-12-25", "ST", 3, refresh=True)
        shutil.rmtree(_test_tmp, ignore_errors=True)


class TestFetchResultsFallback:
    """测试 fetch_results 的缓存 fallback。"""

    def test_cache_hit(self, monkeypatch, _test_tmp):
        """缓存存在且有效时返回缓存。"""
        from src.hkjc_agent.scrapers import results as res_mod
        import shutil

        d = _test_tmp / "cache" / "test_res1"
        d.mkdir(parents=True)
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in "2026-12-25_ST_R3")
        cache_file = d / f"{safe}.html"
        cache_file.write_text(RESULTS_SAMPLE, encoding="utf-8")

        monkeypatch.setattr(res_mod, "RESULTS_CACHE_DIR", d)

        called_network = False

        def _fake_fetch(url):
            nonlocal called_network
            called_network = True
            raise RuntimeError("should not be called")

        monkeypatch.setattr(res_mod, "_fetch_html", _fake_fetch)

        results, status = res_mod.fetch_results("2026-12-25", "ST", 3, refresh=False)
        assert not called_network
        assert len(results) == 3
        assert "缓存" in status
        shutil.rmtree(_test_tmp, ignore_errors=True)

    def test_network_fails_cache_fallback(self, monkeypatch, _test_tmp):
        """网络失败时回退到缓存。"""
        from src.hkjc_agent.scrapers import results as res_mod
        import shutil

        d = _test_tmp / "cache" / "test_res2"
        d.mkdir(parents=True)
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in "2026-12-25_ST_R3")
        cache_file = d / f"{safe}.html"
        cache_file.write_text(RESULTS_SAMPLE, encoding="utf-8")

        monkeypatch.setattr(res_mod, "RESULTS_CACHE_DIR", d)

        def _fake_fetch(url):
            raise ConnectionError("HKJC 挂了")

        monkeypatch.setattr(res_mod, "_fetch_html", _fake_fetch)

        results, status = res_mod.fetch_results("2026-12-25", "ST", 3, refresh=True)
        assert len(results) == 3
        assert "缓存" in status
        shutil.rmtree(_test_tmp, ignore_errors=True)

    def test_network_fails_no_cache(self, monkeypatch, _test_tmp):
        """网络失败且无缓存时抛出 RuntimeError。"""
        import pytest
        from src.hkjc_agent.scrapers import results as res_mod
        import shutil

        d = _test_tmp / "cache" / "test_res3"
        monkeypatch.setattr(res_mod, "RESULTS_CACHE_DIR", d)

        def _fake_fetch(url):
            raise ConnectionError("HKJC 挂了")

        monkeypatch.setattr(res_mod, "_fetch_html", _fake_fetch)

        with pytest.raises(RuntimeError, match="无本地缓存"):
            res_mod.fetch_results("2099-12-25", "ST", 3, refresh=True)
        shutil.rmtree(_test_tmp, ignore_errors=True)


# ═══════════════════════════════════════════════════════════════════════
# stheadline_odds.py — JSON 解析
# ═══════════════════════════════════════════════════════════════════════

STHEADLINE_SAMPLE = {
    "code": 200,
    "success": True,
    "data": {
        "win": {
            "raceOddsList": [
                {"horseNo1": 1, "value": 3.5},
                {"horseNo1": 3, "value": 12.0},
                {"horseNo1": 5, "value": 8.5},
            ],
            "totalInvestment": 5000000,
            "snapshotTime": "2026-12-25 14:30:00",
        },
        "place": {
            "raceOddsList": [
                {"horseNo1": 1, "value": 1.8},
                {"horseNo1": 3, "value": 3.2},
                {"horseNo1": 5, "value": 2.4},
            ],
            "totalInvestment": 2000000,
        },
        "quin": {
            "raceOddsList": [
                {"horseNo1": 1, "horseNo2": 3, "value": 25.0},
            ],
            "totalInvestment": 1000000,
        },
        "place-quin": {
            "raceOddsList": [
                {"horseNo1": 1, "horseNo2": 3, "value": 8.0},
            ],
            "totalInvestment": 800000,
        },
        "race": {
            "name": "第三場",
            "nameEn": "Race 3",
            "distance": "1200",
            "grade": "第四班",
            "raceTrack": "沙田",
            "raceVenue": "ST",
        },
    },
}


class TestStheadlineParse:
    def test_full_parse(self):
        import json
        import src.hkjc_agent.scrapers.stheadline_odds as sth_mod
        from unittest.mock import patch

        with patch.object(sth_mod, "http_get", return_value=json.dumps(STHEADLINE_SAMPLE).encode("utf-8")):
            snapshot = sth_mod._fetch_full(3)
            assert snapshot.is_available is True
            assert snapshot.win == {1: 3.5, 3: 12.0, 5: 8.5}
            assert snapshot.place == {1: 1.8, 3: 3.2, 5: 2.4}
            assert snapshot.quin == {(1, 3): 25.0}
            assert snapshot.quin_place == {(1, 3): 8.0}
            assert snapshot.race_info["name"] == "第三場"
            assert snapshot.pool_sizes["win"] == 5000000

    def test_api_error_code(self):
        import json
        import src.hkjc_agent.scrapers.stheadline_odds as sth_mod
        from unittest.mock import patch

        bad = {"code": 500, "success": False, "data": {}}
        with patch.object(sth_mod, "http_get", return_value=json.dumps(bad).encode("utf-8")):
            snapshot = sth_mod._fetch_full(3)
            assert snapshot.is_available is False
            assert snapshot.win == {}

    def test_http_error(self):
        import src.hkjc_agent.scrapers.stheadline_odds as sth_mod
        from unittest.mock import patch

        with patch.object(sth_mod, "http_get", side_effect=ConnectionError("timeout")):
            snapshot = sth_mod._fetch_full(3)
            assert snapshot.is_available is False
            assert snapshot.win == {}

    def test_fetch_odds_compat(self):
        """fetch_stheadline_odds 返回兼容 ONCC 的格式。"""
        import json
        import src.hkjc_agent.scrapers.stheadline_odds as sth_mod
        from unittest.mock import patch

        with patch.object(sth_mod, "http_get", return_value=json.dumps(STHEADLINE_SAMPLE).encode("utf-8")):
            result = sth_mod.fetch_stheadline_odds(3)
            assert result == {
                1: {"win": 3.5, "place": 1.8},
                3: {"win": 12.0, "place": 3.2},
                5: {"win": 8.5, "place": 2.4},
            }


# ═══════════════════════════════════════════════════════════════════════
# vet_records.py — 解析函数
# ═══════════════════════════════════════════════════════════════════════

VET_SAMPLE = """
<html><body>
<table>
<tr><td>Horse No.</td><td>Horse Name</td><td>Date</td><td>Details</td><td>Passed On</td></tr>
<tr><td>3</td><td>GOLDEN SIXTY</td><td>01/12/2026</td><td>Lame left fore</td><td>15/12/2026</td></tr>
<tr><td></td><td></td><td>05/12/2026</td><td>Fever</td><td>10/12/2026</td></tr>
<tr><td>7</td><td>ROMANTIC WARRIOR</td><td>20/11/2026</td><td>Unacceptable performance</td><td></td></tr>
</table>
</body></html>
"""


class TestVetParse:
    def test_parse_risk_levels(self):
        from src.hkjc_agent.scrapers.vet_records import _parse
        data = _parse(VET_SAMPLE)
        assert 3 in data
        assert data[3]["risk_level"] == "high"  # lame
        assert data[3]["issue_count"] == 1  # only Lame left fore; Fever has no horse_no
        assert 7 in data
        assert data[7]["risk_level"] == "medium"  # unacceptable performance
        assert data[7]["issue_count"] == 1

    def test_empty_html(self):
        from src.hkjc_agent.scrapers.vet_records import _parse
        assert _parse("<html></html>") == {}

    def test_vet_risk_score(self):
        from src.hkjc_agent.scrapers.vet_records import vet_risk_score
        data = {3: {"risk_level": "high", "issue_count": 2}}
        assert vet_risk_score(3, data) == 10  # 8 + 2
        assert vet_risk_score(7, data) == 0  # no data