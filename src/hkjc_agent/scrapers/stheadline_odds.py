"""星島頭條 (stheadline.com) 即時賠率抓取。

API: https://racing.stheadline.com/api/raceOdds/latest
      ?raceNo=N&type=win,place,quin,place-quin&rev=2

返回 JSON，包含 win/place/quin/place-quin 四种赔率。
本模块提取 WIN/PLACE 为 OddsSnapshot，QIN/QPL 留作扩展。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.request import Request

from ..http_retry import http_get

ODDS_API = "https://racing.stheadline.com/api/raceOdds/latest"
ENTRY_API = "https://racing.stheadline.com/api/raceEntry"


@dataclass
class StHeadlineOdds:
    """星島頭條完整賠率快照"""
    win: dict[int, float]       # 獨贏
    place: dict[int, float]     # 位置
    quin: dict[tuple[int, int], float]   # 連贏
    quin_place: dict[tuple[int, int], float]  # 位置連贏
    race_info: dict[str, Any]   # 賽事基本資訊
    pool_sizes: dict[str, int]  # 彩池金額
    snapshot_time: str          # 賠率更新時間
    baseline_win: dict[int, float]   # 初盘独赢
    baseline_place: dict[int, float] # 初盘位置
    is_available: bool


def fetch_stheadline_odds(race_no: int) -> dict[int, dict]:
    """抓取星島頭條 WIN/PLACE 賠率 (兼容 ONCC 接口格式)

    返回 {horse_no: {"win": float, "place": float}}
    """
    snapshot = _fetch_full(race_no)
    result: dict[int, dict] = {}
    if not snapshot.is_available:
        return result
    all_nos = set(snapshot.win) | set(snapshot.place)
    for hn in sorted(all_nos):
        entry: dict[str, float] = {}
        if hn in snapshot.win:
            entry["win"] = snapshot.win[hn]
        if hn in snapshot.place:
            entry["place"] = snapshot.place[hn]
        if entry:
            result[hn] = entry
    return result


def fetch_stheadline_full(race_no: int) -> StHeadlineOdds:
    """抓取星島頭條完整賠率 (WIN/PLACE/QIN/QPL)"""
    return _fetch_full(race_no)


def _fetch_full(race_no: int) -> StHeadlineOdds:
    """内部：抓取并解析星岛头条 API"""
    url = f"{ODDS_API}?raceNo={race_no}&type=win,place,quin,place-quin&rev=2"
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 HKJCAnalysisAgent/0.1",
        "Accept": "application/json",
        "Referer": "https://racing.stheadline.com/",
    })

    try:
        data = http_get(req, timeout=15, retries=2, label="stheadline Full Odds")
        raw = json.loads(data.decode("utf-8"))
    except Exception as exc:
        return StHeadlineOdds(
            win={}, place={}, quin={}, quin_place={},
            race_info={}, pool_sizes={}, snapshot_time="",
            baseline_win={}, baseline_place={},
            is_available=False,
        )

    if raw.get("code") != 200 or not raw.get("success"):
        return StHeadlineOdds(
            win={}, place={}, quin={}, quin_place={},
            race_info={}, pool_sizes={}, snapshot_time="",
            baseline_win={}, baseline_place={},
            is_available=False,
        )

    data = raw.get("data", {})

    # ── 解析 WIN ──
    win_data = data.get("win", {})
    win: dict[int, float] = {}
    for item in win_data.get("raceOddsList", []):
        hn = item.get("horseNo1")
        val = item.get("value")
        if isinstance(hn, int) and isinstance(val, (int, float)) and val > 0:
            win[hn] = float(val)

    # ── 解析 PLACE ──
    place_data = data.get("place", {})
    place: dict[int, float] = {}
    for item in place_data.get("raceOddsList", []):
        hn = item.get("horseNo1")
        val = item.get("value")
        if isinstance(hn, int) and isinstance(val, (int, float)) and val > 0:
            place[hn] = float(val)

    # ── 解析 QIN ──
    quin_data = data.get("quin", {})
    quin: dict[tuple[int, int], float] = {}
    for item in quin_data.get("raceOddsList", []):
        h1 = item.get("horseNo1")
        h2 = item.get("horseNo2")
        val = item.get("value")
        if isinstance(h1, int) and isinstance(h2, int) and isinstance(val, (int, float)) and val > 0:
            key = (min(h1, h2), max(h1, h2))
            quin[key] = float(val)

    # ── 解析 QPL (位置連贏) ──
    qp_data = data.get("place-quin", {})
    quin_place: dict[tuple[int, int], float] = {}
    for item in qp_data.get("raceOddsList", []):
        h1 = item.get("horseNo1")
        h2 = item.get("horseNo2")
        val = item.get("value")
        if isinstance(h1, int) and isinstance(h2, int) and isinstance(val, (int, float)) and val > 0:
            key = (min(h1, h2), max(h1, h2))
            quin_place[key] = float(val)

    # ── 賽事資訊 ──
    race_info: dict[str, Any] = {}
    race_meta = data.get("race", {})
    if race_meta:
        race_info = {
            "name": race_meta.get("name", ""),
            "nameEn": race_meta.get("nameEn", ""),
            "distance": race_meta.get("distance", ""),
            "grade": race_meta.get("grade", ""),
            "raceTrack": race_meta.get("raceTrack", ""),
            "raceVenue": race_meta.get("raceVenue", ""),
            "startTime": race_meta.get("startTime", ""),
        }

    # ── 彩池金額 ──
    pool_sizes = {
        "win": win_data.get("totalInvestment", 0) or 0,
        "place": place_data.get("totalInvestment", 0) or 0,
        "quin": quin_data.get("totalInvestment", 0) or 0,
        "place_quin": qp_data.get("totalInvestment", 0) or 0,
    }

    # ── 更新時間 ──
    snapshot_time = win_data.get("snapshotTime", "") or ""

    # ── 初盘赔率 (baseline) ──
    baseline_win: dict[int, float] = {}
    baseline_place: dict[int, float] = {}
    win_baseline = win_data.get("baseline", {})
    if win_baseline:
        for item in win_baseline.get("raceOddsList", []):
            hn = item.get("horseNo1")
            val = item.get("value")
            if isinstance(hn, int) and isinstance(val, (int, float)) and val > 0:
                baseline_win[hn] = float(val)
    place_baseline = place_data.get("baseline", {})
    if place_baseline:
        for item in place_baseline.get("raceOddsList", []):
            hn = item.get("horseNo1")
            val = item.get("value")
            if isinstance(hn, int) and isinstance(val, (int, float)) and val > 0:
                baseline_place[hn] = float(val)

    matched = len(set(win) | set(place))
    return StHeadlineOdds(
        win=win,
        place=place,
        quin=quin,
        quin_place=quin_place,
        race_info=race_info,
        pool_sizes=pool_sizes,
        snapshot_time=snapshot_time,
        baseline_win=baseline_win,
        baseline_place=baseline_place,
        is_available=matched > 0,
    )


def fetch_stheadline_race_entries(race_no: int, race_date: str = "2026-10-01") -> list[dict]:
    """抓取星島頭條參賽馬匹資訊"""
    url = f"{ENTRY_API}?raceNo={race_no}&date={race_date}&rev=2"
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 HKJCAnalysisAgent/0.1",
        "Accept": "application/json",
        "Referer": "https://racing.stheadline.com/",
    })
    try:
        data = http_get(req, timeout=15, retries=2, label="stheadline Odds")
        raw = json.loads(data.decode("utf-8"))
    except Exception:
        return []
    if raw.get("code") != 200 or not raw.get("success"):
        return []
    data = raw.get("data", {})
    entries = data.get("raceEntries", [])
    result = []
    for e in entries:
        horse = e.get("horse", {})
        jockey = e.get("jockey", {})
        trainer = e.get("trainer", {})
        result.append({
            "horseNo": e.get("horseNo"),
            "horseName": horse.get("name", ""),
            "horseNameEn": horse.get("nameEn", ""),
            "stallNumber": e.get("stallNumber", ""),
            "handicapWeight": e.get("handicapWeight", 0),
            "rating": e.get("rating", 0),
            "jockey": jockey.get("name", ""),
            "jockeyShort": jockey.get("shortName", ""),
            "trainer": trainer.get("name", ""),
            "age": horse.get("age", 0),
            "gear": e.get("gear", ""),
        })
    return result


if __name__ == "__main__":
    import sys
    rn = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    print(f"=== 星島頭條 R{rn} WIN/PLACE ===")
    odds = fetch_stheadline_odds(rn)
    for k in sorted(odds):
        w = odds[k].get("win", "-")
        p = odds[k].get("place", "-")
        print(f"  #{k:2d}: W={w}  P={p}")
    print()

    full = fetch_stheadline_full(rn)
    print(f"賽事: {full.race_info.get('name', '?')} "
          f"({full.race_info.get('nameEn', '?')})")
    print(f"彩池: W=${full.pool_sizes['win']:,} "
          f"P=${full.pool_sizes['place']:,} "
          f"Q=${full.pool_sizes['quin']:,} "
          f"QP=${full.pool_sizes['place_quin']:,}")
    print(f"更新: {full.snapshot_time}")
    print(f"連贏組合數: {len(full.quin)}, 位置連贏組合數: {len(full.quin_place)}")