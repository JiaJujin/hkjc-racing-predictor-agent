from __future__ import annotations

import re
import time
from html import unescape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request

from ..http_retry import http_get_text

BASE_URL = "https://racing.hkjc.com/en-us/local/information/localresults"
RESULTS_CACHE_DIR = Path("data") / "cache" / "results"


def fetch_results(
    race_date: str,
    course: str,
    race_no: int,
    refresh: bool = False,
) -> tuple[list[dict], str]:
    """抓取赛果，带缓存三层 fallback。

    Returns:
        (results, source_status)
    """
    url = build_results_url(race_date, course, race_no)
    cache_path = _results_cache_path(race_date, course, race_no)
    html_from_cache = False

    # Layer 1: disk cache
    if cache_path and not refresh:
        cached_html = _read_text_cache(cache_path)
        if cached_html:
            try:
                results = parse_results_html(cached_html)
                if results:
                    return results, "已使用该场本地赛果缓存；点刷新全部可尝试更新 HKJC 官网"
            except Exception:
                pass

    # Layer 2: network
    try:
        html = _fetch_html(url)
    except Exception as exc:
        # Layer 3: fallback to cache
        cached = _read_text_cache(cache_path) if cache_path else ""
        if not cached:
            raise RuntimeError(
                f"HKJC 赛果抓取失败且无本地缓存：{exc.__class__.__name__}"
            ) from exc
        html_from_cache = True
        html = cached
        source_status = f"HKJC 赛果读取失败，已使用该场上次成功缓存：{exc.__class__.__name__}"
    else:
        _write_text_cache(cache_path, html)
        source_status = "已从 HKJC Results 读取最新赛果"

    results = parse_results_html(html)
    if not results:
        if not html_from_cache:
            cached = _read_text_cache(cache_path) if cache_path else ""
            if cached:
                results = parse_results_html(cached)
                source_status = "HKJC 赛果解析失败（可能尚未派彩），已使用本地缓存"
            else:
                raise ValueError("未能从 HKJC Results 解析赛果，可能尚未派彩或官方页面结构已变化。")
        else:
            raise ValueError("未能从 HKJC Results 缓存中解析赛果，缓存可能已损坏。")
    return results, source_status


def _fetch_html(url: str) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Connection": "keep-alive",
        },
    )
    return http_get_text(request, timeout=45, retries=3, label="HKJC Results")


def _results_cache_path(race_date: str, course: str, race_no: int) -> Path | None:
    if not race_date or not course or not race_no:
        return None
    safe = "".join(
        ch if ch.isalnum() or ch in {"-", "_"} else "-"
        for ch in f"{race_date}_{course.upper()}_R{race_no}"
    )
    return RESULTS_CACHE_DIR / f"{safe}.html"


def _read_text_cache(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    return text if "performance" in text.lower() or "Result" in text else ""


def _write_text_cache(path: Path | None, text: str) -> None:
    if path is None or not text:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError:
        return


def build_results_url(race_date: str, course: str, race_no: int) -> str:
    query = urlencode(
        {
            "racedate": race_date.replace("-", "/"),
            "Racecourse": course.upper(),
            "RaceNo": str(race_no),
        }
    )
    return f"{BASE_URL}?{query}"


def parse_results_html(html: str) -> list[dict]:
    match = re.search(r'<div class="performance">\s*<table.*?</table>', html, flags=re.S | re.I)
    if not match:
        return []
    table = match.group(0)
    rows = re.findall(r"<tr(?:\s[^>]*)?>\s*(.*?)\s*</tr>", table, flags=re.S | re.I)
    results: list[dict] = []
    for row in rows:
        cells = [_clean_cell(cell) for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, flags=re.S | re.I)]
        if len(cells) < 12:
            continue
        placing = _to_int(cells[0])
        horse_no = _to_int(cells[1])
        if placing is None or horse_no is None:
            continue
        results.append(
            {
                "placing": placing,
                "horse_no": horse_no,
                "horse_name": _clean_horse_name(cells[2]),
                "jockey": cells[3],
                "trainer": cells[4],
                "draw": _to_int(cells[7]),
                "lbw": cells[8],
                "finish_time": cells[10],
                "win_odds": _to_float(cells[11]),
            }
        )
    return sorted(results, key=lambda item: item["placing"])


def _clean_cell(cell: str) -> str:
    cell = re.sub(r"<br\s*/?>", " ", cell, flags=re.I)
    cell = re.sub(r"<[^>]+>", " ", cell)
    cell = unescape(cell)
    return re.sub(r"\s+", " ", cell).strip()


def _clean_horse_name(value: str) -> str:
    return re.sub(r"\s*\([A-Z]\d+\)\s*$", "", value).strip()


def _to_int(value: str) -> int | None:
    value = value.strip()
    if re.fullmatch(r"\d+", value):
        return int(value)
    return None


def _to_float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
