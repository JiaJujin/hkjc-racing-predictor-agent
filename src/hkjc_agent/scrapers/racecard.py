from __future__ import annotations

import re
import time
import json
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlencode
from urllib.request import Request

from ..http_retry import http_get_text
from ..models import HorseEntry, Race


BASE_URL = "https://racing.hkjc.com/en-us/local/information/racecard"
RACE_LIST_CACHE_SECONDS = 300
RACE_LIST_CACHE_PATH = Path("data") / "cache" / "race_list_latest.json"
RACE_LIST_BY_MEETING_DIR = Path("data") / "cache" / "race_lists"
RACECARD_HTML_CACHE_PATH = Path("data") / "cache" / "racecard_latest.html"
RACECARD_DETAIL_CACHE_DIR = Path("data") / "cache" / "racecards"
_RACE_LIST_CACHE: tuple[float, dict[str, object]] | None = None


def fetch_racecard(
    race_date: str | None = None,
    course: str | None = None,
    race_no: int | None = None,
    refresh: bool = False,
) -> Race:
    url = build_racecard_url(race_date, course, race_no)
    cache_path = _racecard_detail_cache_path(race_date, course, race_no)
    html_from_cache = False
    if cache_path and not refresh:
        cached_html = _read_text_cache(cache_path)
        if cached_html:
            race = parse_racecard_html(cached_html, source_url=url)
            setattr(race, "source_status", "已使用该场本地缓存；点刷新全部可尝试更新官网资料")
            setattr(race, "cached", True)
            return race
    try:
        html = _fetch_html(url)
    except Exception as exc:
        html = _read_text_cache(cache_path) if cache_path else ""
        if not html:
            raise RuntimeError(f"官方连接被重置，且本地没有该场缓存：{exc.__class__.__name__}") from exc
        html_from_cache = True
        source_status = f"最新排位表读取失败，已使用该场上次成功缓存：{exc.__class__.__name__}"
    else:
        _write_text_cache(cache_path, html)
        source_status = "已从 HKJC Race Card 读取最新排位表"

    race = parse_racecard_html(html, source_url=url)
    setattr(race, "source_status", source_status)
    setattr(race, "cached", html_from_cache)
    return race


def fetch_race_list(
    refresh: bool = False,
    race_date: str | None = None,
    course: str | None = None,
) -> dict[str, object]:
    global _RACE_LIST_CACHE
    now = time.time()
    if race_date and course:
        if not refresh:
            cached_meeting = _read_meeting_cache(race_date, course)
            if cached_meeting:
                cached_meeting["cached"] = True
                cached_meeting["source_status"] = "已显示该赛日本地缓存；点刷新全部可尝试更新 HKJC 官网"
                return cached_meeting
        try:
            html = _fetch_html(build_racecard_url(race_date, course, 1))
            result = _race_list_from_html(html, html_from_cache=False)
            _write_racecard_html_cache(html)
            _write_race_list_cache(result)
            return result
        except Exception as exc:
            cached_meeting = _read_meeting_cache(race_date, course)
            if cached_meeting:
                cached_meeting["cached"] = True
                cached_meeting["source_status"] = f"该赛日官网读取失败，已显示本地缓存：{exc.__class__.__name__}"
                return cached_meeting
            raise

    if not refresh and _RACE_LIST_CACHE and now - _RACE_LIST_CACHE[0] < RACE_LIST_CACHE_SECONDS:
        cached = _hydrate_race_list_from_detail_cache(dict(_RACE_LIST_CACHE[1]))
        cached["cached"] = True
        return cached
    if not refresh:
        discovered = discover_race_meetings(refresh=False)
        if discovered.get("meetings"):
            latest = discovered["meetings"][0]
            cached = _read_meeting_cache(str(latest.get("race_date") or ""), str(latest.get("course") or ""))
        else:
            cached = _read_race_list_cache()
        if cached:
            cached["cached"] = True
            cached["source_status"] = "已显示本地缓存；点刷新全部可尝试更新 HKJC 官网"
            _RACE_LIST_CACHE = (now, cached)
            return cached

    html_from_cache = False
    try:
        html = _fetch_html(BASE_URL)
    except Exception as exc:
        cached = _read_race_list_cache()
        if cached:
            cached["cached"] = True
            cached["source_status"] = f"\u6700\u65b0\u8d5b\u4e8b\u8bfb\u53d6\u5931\u8d25\uff0c\u5df2\u663e\u793a\u4e0a\u6b21\u6210\u529f\u7f13\u5b58\uff1a{exc.__class__.__name__}"
            _RACE_LIST_CACHE = (now, cached)
            return cached
        cached_html = _read_racecard_html_cache()
        if cached_html:
            html = cached_html
            html_from_cache = True
        else:
            raise
    else:
        _write_racecard_html_cache(html)
    result = _race_list_from_html(html, html_from_cache=html_from_cache)
    _RACE_LIST_CACHE = (now, result)
    if not html_from_cache:
        _write_race_list_cache(result)
    return result


def race_cache_status(race_date: str | None = None, course: str | None = None) -> dict[str, object]:
    data = fetch_race_list(refresh=False, race_date=race_date, course=course)
    meetings = data.get("meetings") or []
    total = 0
    cached = 0
    available = 0
    missing: list[dict[str, object]] = []
    for meeting in meetings:
        if not isinstance(meeting, dict):
            continue
        for race in meeting.get("races") or []:
            if not isinstance(race, dict):
                continue
            total += 1
            entries_count = int(race.get("entries_count") or 0)
            if entries_count > 0:
                available += 1
            if race.get("cached"):
                cached += 1
            if entries_count <= 0:
                missing.append(
                    {
                        "race_date": race.get("race_date") or meeting.get("race_date"),
                        "course": race.get("course") or meeting.get("course"),
                        "race_no": race.get("race_no"),
                    }
                )
    return {
        "total": total,
        "available": available,
        "cached": cached,
        "missing": missing,
        "source_status": data.get("source_status"),
        "updated_at": time.strftime("%H:%M:%S"),
    }


def discover_race_meetings(refresh: bool = False, days_ahead: int = 10) -> dict[str, object]:
    meetings: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    today = date.today()
    if not refresh:
        cached_meetings = _cached_meeting_summaries()
        future = [
            item
            for item in cached_meetings
            if str(item.get("race_date") or "") >= today.isoformat()
        ]
        meetings = sorted(future or cached_meetings, key=lambda item: str(item.get("race_date") or ""), reverse=not bool(future))
        if meetings:
            return {
                "meetings": meetings,
                "source_status": "已从本地缓存发现赛日",
                "cached": True,
            }

    for offset in range(days_ahead + 1):
        target_date = (today + timedelta(days=offset)).isoformat()
        for target_course in ("HV", "ST"):
            try:
                data = fetch_race_list(refresh=refresh, race_date=target_date, course=target_course)
            except Exception:
                continue
            for meeting in data.get("meetings") or []:
                if not isinstance(meeting, dict):
                    continue
                key = (str(meeting.get("race_date") or ""), str(meeting.get("course") or ""))
                if key[0] and key[1] and key not in seen:
                    seen.add(key)
                    meetings.append(_meeting_summary(meeting, data))
        if meetings:
            break

    if not meetings:
        cached = _cached_meeting_summaries()
        meetings = sorted(cached, key=lambda item: str(item.get("race_date") or ""), reverse=True)[:5]
        return {
            "meetings": meetings,
            "source_status": "未发现未来赛日，已显示最近缓存赛日",
            "cached": True,
        }

    return {
        "meetings": sorted(meetings, key=lambda item: str(item.get("race_date") or "")),
        "source_status": "已发现最近可用赛日",
        "cached": False,
    }


def _read_race_list_cache() -> dict[str, object] | None:
    try:
        data = json.loads(RACE_LIST_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or not data.get("meetings"):
        return None
    return _hydrate_race_list_from_detail_cache(data)


def _write_race_list_cache(data: dict[str, object]) -> None:
    try:
        RACE_LIST_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(data)
        payload["saved_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        RACE_LIST_CACHE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        for meeting in payload.get("meetings") or []:
            if isinstance(meeting, dict):
                _write_meeting_cache({"meetings": [meeting], "source_status": payload.get("source_status"), "cached": payload.get("cached")})
    except OSError:
        return


def _read_meeting_cache(race_date: str, course: str) -> dict[str, object] | None:
    path = _meeting_cache_path(race_date, course)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = _read_race_list_cache()
        if not data:
            return None
        matches = [
            meeting
            for meeting in data.get("meetings") or []
            if isinstance(meeting, dict)
            and str(meeting.get("race_date") or "") == race_date
            and str(meeting.get("course") or "").upper() == course.upper()
        ]
        if not matches:
            return None
        data = dict(data)
        data["meetings"] = matches
    if not isinstance(data, dict) or not data.get("meetings"):
        return None
    return _hydrate_race_list_from_detail_cache(data)


def _write_meeting_cache(data: dict[str, object]) -> None:
    for meeting in data.get("meetings") or []:
        if not isinstance(meeting, dict):
            continue
        race_date = str(meeting.get("race_date") or "")
        course = str(meeting.get("course") or "")
        if not race_date or not course:
            continue
        payload = dict(data)
        payload["meetings"] = [meeting]
        payload["saved_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            path = _meeting_cache_path(race_date, course)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            continue


def _meeting_cache_path(race_date: str, course: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{race_date}_{course.upper()}")
    return RACE_LIST_BY_MEETING_DIR / f"{safe}.json"


def _cached_meeting_summaries() -> list[dict[str, object]]:
    summaries: list[dict[str, object]] = []
    latest = _read_race_list_cache()
    if latest:
        for meeting in latest.get("meetings") or []:
            if isinstance(meeting, dict):
                summaries.append(_meeting_summary(meeting, latest))
    for path in RACE_LIST_BY_MEETING_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for meeting in data.get("meetings") or []:
            if isinstance(meeting, dict):
                summaries.append(_meeting_summary(meeting, data))
    unique: dict[tuple[str, str], dict[str, object]] = {}
    for item in summaries:
        key = (str(item.get("race_date") or ""), str(item.get("course") or ""))
        unique[key] = item
    return list(unique.values())


def _meeting_summary(meeting: dict[str, object], data: dict[str, object] | None = None) -> dict[str, object]:
    races = meeting.get("races") or []
    available = sum(1 for race in races if isinstance(race, dict) and int(race.get("entries_count") or 0) > 0)
    return {
        "race_date": meeting.get("race_date"),
        "course": meeting.get("course"),
        "venue": meeting.get("venue"),
        "races_count": len(races),
        "available_count": available,
        "cached": bool((data or {}).get("cached", True)),
        "saved_at": (data or {}).get("saved_at"),
    }


def _race_list_from_html(html: str, html_from_cache: bool = False) -> dict[str, object]:
    candidates = _parse_race_candidates(html)
    if not candidates:
        race = parse_racecard_html(html, source_url=BASE_URL)
        course = _course_from_venue_name(race.venue)
        if race.race_date and course and race.race_no:
            candidates = [{"date": race.race_date, "course": course, "race_no": race.race_no}]

    seen: set[tuple[str, str, int]] = set()
    unique_keys: list[tuple[str, str, int]] = []
    for candidate in candidates:
        key = (str(candidate["date"]), str(candidate["course"]), int(candidate["race_no"]))
        if key in seen:
            continue
        seen.add(key)
        unique_keys.append(key)

    races: list[dict[str, object]] = []
    latest_no = _parse_race_title(html)[0]
    for target_date, target_course, target_race_no in unique_keys:
        races.append(_race_summary(target_date, target_course, target_race_no, html if target_race_no == latest_no else None))
        if target_race_no != latest_no:
            time.sleep(0.25)

    meetings: list[dict[str, object]] = []
    for race in sorted(races, key=lambda item: (str(item.get("race_date") or ""), str(item.get("course") or ""), int(item.get("race_no") or 0))):
        meeting = next(
            (
                item
                for item in meetings
                if item["race_date"] == race.get("race_date") and item["course"] == race.get("course")
            ),
            None,
        )
        if meeting is None:
            meeting = {
                "race_date": race.get("race_date"),
                "course": race.get("course"),
                "venue": race.get("venue"),
                "races": [],
            }
            meetings.append(meeting)
        meeting["races"].append(race)

    return {
        "meetings": meetings,
        "source_status": "已使用本地 Race Card 缓存显示赛事" if html_from_cache else "已从 HKJC Race Card 读取最新可用赛事",
        "cached": html_from_cache,
    }


def _hydrate_race_list_from_detail_cache(data: dict[str, object]) -> dict[str, object]:
    hydrated = dict(data)
    meetings: list[dict[str, object]] = []
    for meeting in data.get("meetings") or []:
        if not isinstance(meeting, dict):
            continue
        next_meeting = dict(meeting)
        races: list[dict[str, object]] = []
        for race in meeting.get("races") or []:
            if not isinstance(race, dict):
                continue
            race_date = str(race.get("race_date") or meeting.get("race_date") or "")
            course = str(race.get("course") or meeting.get("course") or "")
            race_no = _to_int(str(race.get("race_no") or ""))
            if race_no is None:
                races.append(race)
                continue
            cached_html = _read_text_cache(_racecard_detail_cache_path(race_date, course, race_no))
            if cached_html:
                try:
                    summary = _race_summary_from_html(cached_html, race_date, course, race_no, cached=True)
                    summary["detail_status"] = "已显示该场本地缓存"
                    races.append(summary)
                    continue
                except Exception:
                    pass
            races.append(race)
        next_meeting["races"] = races
        meetings.append(next_meeting)
    hydrated["meetings"] = meetings
    return hydrated


def _read_racecard_html_cache() -> str:
    for path in (RACECARD_HTML_CACHE_PATH, Path("data") / "cache_latest_racecard_debug.html"):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if "racedate=" in text and "RaceNo" in text:
            return text
    return ""


def _write_racecard_html_cache(html: str) -> None:
    try:
        RACECARD_HTML_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        RACECARD_HTML_CACHE_PATH.write_text(html, encoding="utf-8")
    except OSError:
        return


def _racecard_detail_cache_path(race_date: str | None, course: str | None, race_no: int | None) -> Path | None:
    if not race_date or not course or not race_no:
        return None
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{race_date}_{course.upper()}_R{race_no}")
    return RACECARD_DETAIL_CACHE_DIR / f"{safe}.html"


def _read_text_cache(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    return text if "RaceNo" in text or "Race Card" in text else ""


def _write_text_cache(path: Path | None, text: str) -> None:
    if path is None or not text:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError:
        return


def build_racecard_url(race_date: str | None, course: str | None, race_no: int | None) -> str:
    if not race_date or not course or not race_no:
        return BASE_URL
    date = race_date.replace("-", "/")
    query = urlencode({"racedate": date, "Racecourse": course.upper(), "RaceNo": str(race_no)})
    return f"{BASE_URL}?{query}"


def _parse_race_candidates(html: str) -> list[dict[str, object]]:
    candidates: list[dict[str, object]] = []
    current_no, _ = _parse_race_title(html)
    race_date, venue, _race_time = _parse_date_venue_time(html)
    course = _course_from_venue_name(venue)
    if race_date and course and current_no:
        candidates.append({"date": race_date, "course": course, "race_no": current_no})

    for query in re.findall(r'href="\?([^"]*racedate=[^"]*RaceNo=\d+[^"]*)"', html, flags=re.I):
        params = parse_qs(unescape(query).replace("&amp;", "&"))
        date_raw = _first_query(params, "racedate")
        course_raw = _first_query(params, "Racecourse")
        race_no = _to_int(_first_query(params, "RaceNo") or "")
        if not date_raw or not course_raw or race_no is None:
            continue
        candidates.append(
            {
                "date": date_raw.replace("/", "-"),
                "course": course_raw.upper(),
                "race_no": race_no,
            }
        )
    return candidates


def _race_summary(race_date: str, course: str, race_no: int, latest_html: str | None = None) -> dict[str, object]:
    last_error: Exception | None = None
    try:
        html = latest_html or _fetch_html(build_racecard_url(race_date, course, race_no))
        _write_text_cache(_racecard_detail_cache_path(race_date, course, race_no), html)
        return _race_summary_from_html(html, race_date, course, race_no, cached=False)
    except Exception as exc:
        last_error = exc
    if latest_html is None:
        try:
            time.sleep(0.4)
            html = _fetch_html(build_racecard_url(race_date, course, race_no))
            _write_text_cache(_racecard_detail_cache_path(race_date, course, race_no), html)
            return _race_summary_from_html(html, race_date, course, race_no, cached=False)
        except Exception as exc:
            last_error = exc
    cached_html = _read_text_cache(_racecard_detail_cache_path(race_date, course, race_no))
    if cached_html:
        try:
            result = _race_summary_from_html(cached_html, race_date, course, race_no, cached=True)
            result["detail_status"] = f"最新详情读取失败，已显示该场缓存：{last_error.__class__.__name__ if last_error else 'Unknown'}"
            return result
        except Exception:
            pass
    return {
        "race_id": f"{race_date}_{course}_R{race_no}",
        "race_date": race_date,
        "course": course,
        "race_no": race_no,
        "venue": _venue_from_course(course),
        "race_time": None,
        "race_name": f"\u7b2c{race_no}\u573a",
        "surface": "",
        "rail_position": "",
        "distance": 0,
        "class_level": "",
        "entries_count": 0,
        "is_available": True,
        "needs_detail_fetch": True,
        "error": last_error.__class__.__name__ if last_error else "Unknown",
    }


def _race_summary_from_html(html: str, race_date: str, course: str, race_no: int, cached: bool = False) -> dict[str, object]:
    race = parse_racecard_html(html, BASE_URL)
    _date, _venue, race_time = _parse_date_venue_time(html)
    return {
        "race_id": f"{race.race_date or race_date}_{course}_R{race.race_no or race_no}",
        "race_date": race.race_date or race_date,
        "course": course,
        "race_no": race.race_no or race_no,
        "venue": race.venue,
        "race_time": race_time,
        "race_name": race.race_name,
        "surface": race.surface,
        "rail_position": race.rail_position,
        "distance": race.distance,
        "class_level": race.class_level,
        "entries_count": len(race.entries),
        "is_available": True,
        "cached": cached,
    }


def _first_query(params: dict[str, list[str]], key: str) -> str | None:
    values = params.get(key) or params.get(key.lower()) or params.get(key.upper())
    return values[0] if values else None


def _course_from_venue_name(value: str) -> str | None:
    if value in {"Happy Valley", "\u8dd1\u9a6c\u5730"}:
        return "HV"
    if value in {"Sha Tin", "\u6c99\u7530"}:
        return "ST"
    return None


def _venue_from_course(value: str) -> str:
    if value == "HV":
        return "\u8dd1\u9a6c\u5730"
    if value == "ST":
        return "\u6c99\u7530"
    return value


def _fetch_html(url: str) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml",
            "Connection": "keep-alive",
        },
    )
    return http_get_text(request, timeout=45, retries=3, label="HKJC Race Card")


def parse_racecard_html(html: str, source_url: str = BASE_URL) -> Race:
    race_no, race_name = _parse_race_title(html)
    race_date, venue, race_time = _parse_date_venue_time(html)
    surface, rail_position, distance, going = _parse_surface_course_distance(html)
    class_level = _parse_class_level(html)
    entries = _parse_entries(html)

    if not entries:
        raise ValueError("未能从 HKJC Race Card 解析参赛马列表，可能页面结构已改变或当天未有排位表。")

    return Race(
        race_date=race_date,
        race_no=race_no,
        venue=venue,
        surface=surface,
        rail_position=rail_position,
        distance=distance,
        class_level=class_level,
        going=going,
        race_name=race_name,
        entries=entries,
    )


def _parse_race_title(html: str) -> tuple[int, str]:
    text = _page_text(html)
    match = re.search(r"Race\s+(\d+)\s*-\s*([^\n]+)", text)
    if not match:
        return 1, "HKJC Race Card"
    return int(match.group(1)), match.group(2).strip()


def _parse_date_venue_time(html: str) -> tuple[str, str, str | None]:
    text = _page_text(html)
    match = re.search(
        r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+([A-Za-z]+\s+\d{2},\s+\d{4}),\s+([^,\n]+),\s+(\d{2}:\d{2})",
        text,
    )
    if not match:
        date_match = re.search(r"racedate=(\d{4})/(\d{2})/(\d{2})", html)
        date = f"{date_match.group(1)}-{date_match.group(2)}-{date_match.group(3)}" if date_match else ""
        return date, "未知马场", None
    race_date = _english_date_to_iso(match.group(2))
    return race_date, _venue_to_chinese(match.group(3).strip()), match.group(4)


def _parse_surface_course_distance(html: str) -> tuple[str, str, int, str]:
    """Returns (surface, rail_position, distance, going)."""
    text = _page_text(html)
    # Pattern: "Turf, "B+2" Course, 1000M, Good to Firm" or "All Weather Track, 1200M, Good"
    match = re.search(r"(Turf|All Weather Track),\s+\"?([A-Z](?:\+\d+)?)\"?\s+Course,\s+(\d+)M,\s+(Good(?:\s+[Tt]o\s+(?:Firm|Yielding|Soft))?|Yielding|Soft|Heavy|Firm)", text)
    if match:
        surface = "草地" if match.group(1) == "Turf" else "全天候泥地"
        going = match.group(4)
        return surface, match.group(2), int(match.group(3)), _going_to_chinese(going)
    # Simpler: no rail position
    match2 = re.search(r"(Turf|All Weather Track),\s+(\d+)M,\s+(Good(?:\s+to\s+(?:Firm|Yielding|Soft))?|Yielding|Soft|Heavy|Firm)", text)
    if match2:
        surface = "草地" if match2.group(1) == "Turf" else "全天候泥地"
        return surface, "", int(match2.group(2)), _going_to_chinese(match2.group(3))
    # Fallback: no going
    match3 = re.search(r"(Turf|All Weather Track),\s+\"?([A-Z](?:\+\d+)?)\"?\s+Course,\s+(\d+)M", text)
    if match3:
        surface = "草地" if match3.group(1) == "Turf" else "全天候泥地"
        return surface, match3.group(2), int(match3.group(3)), "官方页面未提供"
    match4 = re.search(r"(Turf|All Weather Track),\s+(\d+)M", text)
    if match4:
        surface = "草地" if match4.group(1) == "Turf" else "全天候泥地"
        return surface, "", int(match4.group(2)), "官方页面未提供"
    return "未知场地", "", 0, "未知"


def _going_to_chinese(going: str) -> str:
    m = {
        "Good to Firm": "好至快地",
        "Good To Firm": "好至快地",
        "Good": "好地",
        "Good to Yielding": "好至黏地",
        "Yielding": "黏地",
        "Soft": "软地",
        "Heavy": "大烂地",
        "Firm": "快地",
    }
    return m.get(going, going)


def _parse_class_level(html: str) -> str:
    text = _page_text(html)
    # Regular class first (most common, most reliable)
    match = re.search(r"Class\s+(\d+)", text)
    if match:
        mapping = {"1": "第一班", "2": "第二班", "3": "第三班", "4": "第四班", "5": "第五班"}
        return mapping.get(match.group(1), f"Class {match.group(1)}")
    # Group races (only if "Handicap" or "Stakes" nearby)
    match = re.search(r"Group\s+(\d+)(?:\s+(?:Handicap|Stakes|Cup))?", text, re.I)
    if match:
        mapping = {"1": "一级赛", "2": "二级赛", "3": "三级赛"}
        return mapping.get(match.group(1), f"Group {match.group(1)}")
    return "未知班次"


def _parse_entries(html: str) -> list[HorseEntry]:
    rows = re.findall(r'<tr class="f_tac f_fs13">\s*(.*?)\s*</tr>', html, flags=re.S)
    entries: list[HorseEntry] = []
    for row in rows:
        cells = [_clean_cell(cell) for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, flags=re.S)]
        if len(cells) < 14 or not cells[0].isdigit():
            continue
        # Cell layout from HKJC racecard table:
        # 0:HorseNo 1:Last6Runs 2:Colour 3:HorseName 4:BrandNo
        # 5:Wt 6:Jockey 7:OverWt 8:Draw 9:Trainer
        # 10:IntlRtg 11:Rtg 12:Rtg+/- 13:HorseWt 14:Wt+/-
        # 15:BestTime 16:Age 17:WFA 18:Sex 19:SeasonStakes
        # 20:Priority 21:DaysSinceLR 22:Gear
        entries.append(
            HorseEntry(
                horse_no=_to_int(cells[0]) or 0,
                horse_name=cells[3],
                horse_code=cells[4] if len(cells) > 4 and cells[4] else None,
                draw=_to_int(cells[8]),
                rating=_to_int(cells[11]),
                rating_change=_to_int(cells[12]) if len(cells) > 12 else None,
                weight=_to_int(cells[5]),
                overweight=_to_int(cells[7]) if len(cells) > 7 else None,
                jockey=cells[6] or None,
                trainer=cells[9] or None,
                recent_runs=[part for part in cells[1].split("/") if part],
                body_weight=_to_int(cells[13]),
                body_weight_change=_to_int(cells[14]) if len(cells) > 14 else None,
                best_time=cells[15] if len(cells) > 15 and cells[15] else None,
                age=_to_int(cells[16]) if len(cells) > 16 else None,
                sex=cells[18] if len(cells) > 18 and cells[18] else None,
                days_since_run=_to_int(cells[21]) if len(cells) > 21 else None,
                season_stakes=cells[19] if len(cells) > 19 and cells[19] else None,
                equipment_change=cells[22] if len(cells) > 22 and cells[22] else None,
            )
        )
    return entries


def _page_text(html: str) -> str:
    text = re.sub(r"<script\b.*?</script>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    return re.sub(r"[ \t\r\f\v]+", " ", text)


def _clean_cell(cell: str) -> str:
    cell = re.sub(r"<script\b.*?</script>", "", cell, flags=re.S | re.I)
    cell = re.sub(r"<style\b.*?</style>", "", cell, flags=re.S | re.I)
    cell = re.sub(r"<[^>]+>", " ", cell)
    cell = unescape(cell)
    return re.sub(r"\s+", " ", cell).strip()


def _english_date_to_iso(value: str) -> str:
    months = {
        "January": "01",
        "February": "02",
        "March": "03",
        "April": "04",
        "May": "05",
        "June": "06",
        "July": "07",
        "August": "08",
        "September": "09",
        "October": "10",
        "November": "11",
        "December": "12",
    }
    match = re.match(r"([A-Za-z]+)\s+(\d{2}),\s+(\d{4})", value)
    if not match:
        return value
    return f"{match.group(3)}-{months.get(match.group(1), '01')}-{match.group(2)}"


def _venue_to_chinese(value: str) -> str:
    if value == "Happy Valley":
        return "跑马地"
    if value == "Sha Tin":
        return "沙田"
    return value


def _to_int(value: str) -> int | None:
    value = value.replace(",", "").strip()
    if re.fullmatch(r"[-+]?\d+", value):
        return int(value)
    return None
