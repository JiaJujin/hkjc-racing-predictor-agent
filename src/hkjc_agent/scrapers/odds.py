from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.request import Request

from ..http_retry import http_get, HttpError


GRAPHQL_URL = "https://info.cld.hkjc.com/graphql/base/"
ODDS_CACHE_DIR = Path("data") / "cache" / "odds"


@dataclass
class OddsSnapshot:
    win: dict[int, float]
    place: dict[int, float]
    source_status: str
    provider: str = "HKJC_OFFICIAL"
    provider_label: str = "\u9999\u6e2f\u8d5b\u9a6c\u4f1a\u5b98\u65b9"
    is_available: bool = False
    baseline_win: dict[int, float] = None  # 初盘独赢赔率


def load_cached_odds(race_date: str, venue_code: str, race_no: int) -> OddsSnapshot:
    path = _odds_cache_path(race_date, venue_code, race_no)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _unavailable_snapshot("LOCAL_CACHE", "本地赔率缓存", "本地暂无赔率缓存")
    win, place = _parse_provider_payload(payload)
    if not win and not place:
        return _unavailable_snapshot("LOCAL_CACHE", "本地赔率缓存", "本地赔率缓存格式无法识别")
    return OddsSnapshot(
        win=win,
        place=place,
        source_status=f"已使用本地赔率缓存：{payload.get('source_status') or payload.get('provider_label') or 'unknown'}",
        provider=str(payload.get("provider") or "LOCAL_CACHE"),
        provider_label=str(payload.get("provider_label") or "本地赔率缓存"),
        is_available=True,
    )


def save_cached_odds(
    race_date: str,
    venue_code: str,
    race_no: int,
    win: dict[int, float],
    place: dict[int, float],
    provider: str = "LOCAL",
    provider_label: str = "本地赔率",
    source_status: str = "赔率已保存",
) -> None:
    if not win and not place:
        return
    payload = {
        "race_date": race_date,
        "course": venue_code,
        "race_no": race_no,
        "provider": provider,
        "provider_label": provider_label,
        "source_status": source_status,
        "saved_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "win": {str(key): value for key, value in win.items()},
        "place": {str(key): value for key, value in place.items()},
    }
    try:
        ODDS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _odds_cache_path(race_date, venue_code, race_no).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        return


def odds_cache_status(race_date: str, venue_code: str, race_no: int) -> dict[str, object]:
    snapshot = load_cached_odds(race_date, venue_code, race_no)
    return {
        "available": snapshot.is_available,
        "matched_count": len(set(snapshot.win) | set(snapshot.place)),
        "source_status": snapshot.source_status,
    }


def odds_sources_status() -> list[dict[str, object]]:
    return [
        {
            "provider": "HKJC_OFFICIAL",
            "label": "\u9999\u6e2f\u8d5b\u9a6c\u4f1a\u5b98\u65b9",
            "configured": True,
            "needs_token": False,
            "status": "\u5df2\u5185\u7f6e\uff0c\u4f46\u53ef\u80fd\u88ab\u5b98\u65b9 GraphQL \u767d\u540d\u5355\u9650\u5236",
        },
        {
            "provider": "ONCC",
            "label": "\u6771\u65b9\u65e5\u5831\u99ac\u7d93 on.cc",
            "configured": True,
            "needs_token": False,
            "status": "\u5df2\u5185\u7f6e\uff0c\u4f5c\u70ba HKJC GraphQL \u5931\u6557\u6642\u7684\u5099\u7528\u4f86\u6e90",
        },
        {
            "provider": "STHEADLINE",
            "label": "\u661f\u5cf6\u982d\u689d stheadline.com",
            "configured": True,
            "needs_token": False,
            "status": "\u5df2\u5167\u7f6e\uff0c\u542b WIN/PLACE/QIN/QPL \u56db\u7a2e\u8ce0\u7387",
        },
        _configured_source_status("ODDSPRO", "OddsPro"),
        _configured_source_status("TIPSME", "Tipsme"),
    ]


def _fetch_oncc_odds(race_no: int) -> OddsSnapshot:
    """Fetch odds from on.cc (東方日報馬經) as a fallback source."""
    try:
        from .oncc_odds import fetch_oncc_odds as _oncc_fetch
    except ImportError:
        return _unavailable_snapshot("ONCC", "東方日報馬經 on.cc", "on.cc 赔率模块未载入")
    try:
        data = _oncc_fetch(race_no)
    except Exception as exc:
        return _unavailable_snapshot("ONCC", "東方日報馬經 on.cc", f"on.cc 抓取失败：{exc.__class__.__name__}")
    if not data:
        return _unavailable_snapshot("ONCC", "東方日報馬經 on.cc", "on.cc 未回报可识别赔率")
    win: dict[int, float] = {}
    place: dict[int, float] = {}
    for hn, entry in data.items():
        if isinstance(entry, dict):
            w = entry.get("win")
            p = entry.get("place")
            if isinstance(w, (int, float)) and w > 1.0:
                win[hn] = float(w)
            if isinstance(p, (int, float)) and p >= 1.0:
                place[hn] = float(p)
    matched = len(set(win) | set(place))
    return OddsSnapshot(
        win=win,
        place=place,
        source_status=f"已从 on.cc 获取 {matched} 匹马赔率",
        provider="ONCC",
        provider_label="東方日報馬經 on.cc",
        is_available=bool(win or place),
    )


def fetch_odds(race_date: str, venue_code: str, race_no: int, source: str = "auto") -> OddsSnapshot:
    normalized = (source or "auto").lower()
    if normalized in {"cache", "cached", "local"}:
        return load_cached_odds(race_date, venue_code, race_no)
    if normalized in {"auto", "hkjc", "hkjc_official"}:
        cached = load_cached_odds(race_date, venue_code, race_no)
        if normalized == "auto" and cached.is_available:
            return cached
        official = fetch_win_place_odds(race_date, venue_code, race_no)
        if official.is_available:
            save_cached_odds(
                race_date,
                venue_code,
                race_no,
                official.win,
                official.place,
                official.provider,
                official.provider_label,
                official.source_status,
            )
            return official
        # ── auto mode: fallback to on.cc ──
        if normalized == "auto":
            oncc = _fetch_oncc_odds(race_no)
            if oncc.is_available:
                save_cached_odds(
                    race_date, venue_code, race_no,
                    oncc.win, oncc.place,
                    oncc.provider, oncc.provider_label, oncc.source_status,
                )
                return oncc
            # ── auto mode: next fallback to stheadline ──
            sth = _fetch_stheadline_odds(race_no)
            if sth.is_available:
                save_cached_odds(
                    race_date, venue_code, race_no,
                    sth.win, sth.place,
                    sth.provider, sth.provider_label, sth.source_status,
                )
                return sth
            return _unavailable_snapshot(
                "AUTO",
                "自动来源",
                f"HKJC GraphQL失败: {official.source_status}; on.cc未获取到赔率; 星島頭條未获取到赔率",
            )
        return official
    if normalized in {"oncc", "on.cc"}:
        oncc = _fetch_oncc_odds(race_no)
        if oncc.is_available:
            save_cached_odds(
                race_date, venue_code, race_no,
                oncc.win, oncc.place,
                oncc.provider, oncc.provider_label, oncc.source_status,
            )
        return oncc
    if normalized in {"stheadline", "stheadline.com", "sth"}:
        sth = _fetch_stheadline_odds(race_no)
        if sth.is_available:
            save_cached_odds(
                race_date, venue_code, race_no,
                sth.win, sth.place,
                sth.provider, sth.provider_label, sth.source_status,
            )
        return sth
    if normalized == "tipsme":
        return _fetch_configured_json_source("TIPSME", "Tipsme", race_date, venue_code, race_no)
    if normalized in {"oddspro", "hkoddspro"}:
        return _fetch_configured_json_source("ODDSPRO", "OddsPro", race_date, venue_code, race_no)
    return _unavailable_snapshot("UNKNOWN", source, f"未支援的赔率来源：{source}")


def fetch_win_place_odds(race_date: str, venue_code: str, race_no: int) -> OddsSnapshot:
    """Fetch WIN/PLA odds when HKJC public GraphQL allows the query.

    HKJC betting odds are exposed through real-time services. Some public calls can
    return WHITELIST_ERROR, so callers should treat failures as unavailable data
    and keep the rest of the racecard workflow usable.
    """

    query = """
    query racing($date: String, $venueCode: String, $oddsTypes: [OddsType], $raceNo: Int) {
      raceMeetings(date: $date, venueCode: $venueCode) {
        pmPools(oddsTypes: $oddsTypes, raceNo: $raceNo) {
          oddsType
          leg { races }
          oddsNodes {
            combString
            oddsValue
          }
        }
      }
    }
    """
    payload = {
        "query": query,
        "variables": {
            "date": race_date,
            "venueCode": venue_code,
            "oddsTypes": ["WIN", "PLA"],
            "raceNo": race_no,
        },
    }
    request = Request(
        GRAPHQL_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 HKJCAnalysisAgent/0.1",
        },
    )
    try:
        raw = http_get(request, timeout=10, retries=2, label="HKJC GraphQL Win/Place")
    except HttpError as exc:
        return _unavailable_snapshot(
            "HKJC_OFFICIAL",
            "\u9999\u6e2f\u8d5b\u9a6c\u4f1a\u5b98\u65b9",
            f"\u8d54\u7387\u6293\u53d6\u5931\u8d25\uff1a{exc.__class__.__name__}",
        )
    try:
        data = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return _unavailable_snapshot(
            "HKJC_OFFICIAL",
            "\u9999\u6e2f\u8d5b\u9a6c\u4f1a\u5b98\u65b9",
            f"\u8d54\u7387\u6293\u53d6\u5931\u8d25\uff1aJSON\u89e3\u6790\u5931\u8d25",
        )

    if data.get("errors"):
        message = data["errors"][0].get("message", "unknown")
        return _unavailable_snapshot(
            "HKJC_OFFICIAL",
            "\u9999\u6e2f\u8d5b\u9a6c\u4f1a\u5b98\u65b9",
            f"\u8d54\u7387\u672a\u63a5\u5165\uff1a{message}",
        )

    win: dict[int, float] = {}
    place: dict[int, float] = {}
    for meeting in data.get("data", {}).get("raceMeetings") or []:
        for pool in meeting.get("pmPools") or []:
            target = win if pool.get("oddsType") == "WIN" else place if pool.get("oddsType") == "PLA" else None
            if target is None:
                continue
            for node in pool.get("oddsNodes") or []:
                horse_no = _to_int(node.get("combString"))
                odds = _to_float(node.get("oddsValue"))
                if horse_no is not None and odds is not None:
                    target[horse_no] = odds

    if win or place:
        return OddsSnapshot(
            win=win,
            place=place,
            source_status="\u8d54\u7387\u5df2\u63a5\u5165",
            is_available=True,
        )
    return _unavailable_snapshot(
        "HKJC_OFFICIAL",
        "\u9999\u6e2f\u8d5b\u9a6c\u4f1a\u5b98\u65b9",
        "\u8d54\u7387\u6682\u65e0\u6570\u636e",
    )


def _fetch_stheadline_odds(race_no: int) -> OddsSnapshot:
    """Fetch odds from 星島頭條 (stheadline.com) as a fallback source."""
    try:
        from .stheadline_odds import fetch_stheadline_odds as _sth_fetch
        from .stheadline_odds import fetch_stheadline_full
    except ImportError:
        return _unavailable_snapshot("STHEADLINE", "星島頭條", "星島頭條赔率模块未载入")
    try:
        data = _sth_fetch(race_no)
        full = fetch_stheadline_full(race_no)  # 拿初盘
    except Exception as exc:
        return _unavailable_snapshot("STHEADLINE", "星島頭條", f"星島頭條抓取失败：{exc.__class__.__name__}")
    if not data:
        return _unavailable_snapshot("STHEADLINE", "星島頭條", "星島頭條未回报可识别赔率")
    win: dict[int, float] = {}
    place: dict[int, float] = {}
    for hn, entry in data.items():
        if isinstance(entry, dict):
            w = entry.get("win")
            p = entry.get("place")
            if isinstance(w, (int, float)) and w > 1.0:
                win[hn] = float(w)
            if isinstance(p, (int, float)) and p >= 1.0:
                place[hn] = float(p)
    matched = len(set(win) | set(place))
    return OddsSnapshot(
        win=win,
        place=place,
        source_status=f"已从星島頭條获取 {matched} 匹马赔率",
        provider="STHEADLINE",
        provider_label="星島頭條 stheadline.com",
        is_available=bool(win or place),
        baseline_win=full.baseline_win if full.is_available else {},
    )


def _unavailable_snapshot(provider: str, provider_label: str, status: str) -> OddsSnapshot:
    return OddsSnapshot(
        win={},
        place={},
        source_status=status,
        provider=provider,
        provider_label=provider_label,
        is_available=False,
    )


def _configured_source_status(provider: str, provider_label: str) -> dict[str, object]:
    url_template = os.getenv(f"HK_ODDS_{provider}_URL", "").strip()
    token = os.getenv(f"HK_ODDS_{provider}_TOKEN", "").strip()
    return {
        "provider": provider,
        "label": provider_label,
        "configured": bool(url_template),
        "needs_token": not bool(token),
        "status": "\u5df2\u914d\u7f6e\u76f4\u8fde URL" if url_template else f"\u672a\u914d\u7f6e HK_ODDS_{provider}_URL",
    }


def _fetch_configured_json_source(
    provider: str,
    provider_label: str,
    race_date: str,
    venue_code: str,
    race_no: int,
) -> OddsSnapshot:
    url_template = os.getenv(f"HK_ODDS_{provider}_URL", "").strip()
    token = os.getenv(f"HK_ODDS_{provider}_TOKEN", "").strip()
    if not url_template:
        return _unavailable_snapshot(
            provider,
            provider_label,
            f"{provider_label} \u76f4\u8fde\u6765\u6e90\u672a\u914d\u7f6e\uff1a\u8bf7\u8bbe\u7f6e HK_ODDS_{provider}_URL",
        )

    url = url_template.format(date=race_date, course=venue_code, race=race_no)
    try:
        if url.startswith("file://"):
            payload = json.loads(Path(url.removeprefix("file://")).read_text(encoding="utf-8"))
        else:
            headers = {
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0 HKJCAnalysisAgent/0.1",
            }
            if token:
                headers["Authorization"] = f"Bearer {token}"
            request = Request(url, headers=headers)
            data = http_get(request, timeout=15, retries=2, label=f"{provider_label} Direct")
            payload = json.loads(data.decode("utf-8"))
    except Exception as exc:
        return _unavailable_snapshot(
            provider,
            provider_label,
            f"{provider_label} \u76f4\u8fde\u5931\u8d25\uff1a{exc.__class__.__name__}",
        )

    win, place = _parse_provider_payload(payload)
    if not win and not place:
        return _unavailable_snapshot(provider, provider_label, f"{provider_label} \u672a\u8fd4\u56de\u53ef\u8bc6\u522b\u8d54\u7387")
    snapshot = OddsSnapshot(
        win=win,
        place=place,
        source_status="\u8d54\u7387\u5df2\u63a5\u5165",
        provider=provider,
        provider_label=provider_label,
        is_available=True,
    )
    save_cached_odds(race_date, venue_code, race_no, win, place, provider, provider_label, snapshot.source_status)
    return snapshot


def _parse_provider_payload(payload: object) -> tuple[dict[int, float], dict[int, float]]:
    if isinstance(payload, dict) and ("win" in payload or "place" in payload):
        return _normalize_odds_map(payload.get("win")), _normalize_odds_map(payload.get("place"))

    rows: list[object]
    if isinstance(payload, dict):
        rows = payload.get("odds") or payload.get("entries") or payload.get("data") or []
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []

    win: dict[int, float] = {}
    place: dict[int, float] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        horse_no = _to_int(row.get("horse_no") or row.get("horseNo") or row.get("no") or row.get("number"))
        if horse_no is None:
            continue
        win_odds = _to_float(row.get("win_odds") or row.get("winOdds") or row.get("win"))
        place_odds = _to_float(row.get("place_odds") or row.get("placeOdds") or row.get("place"))
        if win_odds is not None:
            win[horse_no] = win_odds
        if place_odds is not None:
            place[horse_no] = place_odds
    return win, place


def _normalize_odds_map(value: object) -> dict[int, float]:
    if not isinstance(value, dict):
        return {}
    result: dict[int, float] = {}
    for horse_no_raw, odds_raw in value.items():
        horse_no = _to_int(horse_no_raw)
        odds = _to_float(odds_raw)
        if horse_no is not None and odds is not None:
            result[horse_no] = odds
    return result


def _odds_cache_path(race_date: str, venue_code: str, race_no: int) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in f"{race_date}_{venue_code}_R{race_no}")
    return ODDS_CACHE_DIR / f"{safe}.json"


def _to_int(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _to_float(value: object) -> float | None:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None
