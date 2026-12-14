from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import quote
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..http_retry import http_get_text, http_get


CACHE_DIR = Path("data") / "cache" / "ai_odds"
RENDER_SCRIPT = Path("tools") / "render_page_text.mjs"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_AI_ODDS_URLS = [
    "https://bet.hkjc.com/en/racing/wp/{date}/{course}/{race}?dv=local",
    "https://bet.hkjc.com/ch/racing/wp/{date}/{course}/{race}?dv=local",
    "https://bet.hkjc.com/racing/pages/odds_wp.aspx?dv=local&lang=en",
    "https://bet.hkjc.com/racing/pages/odds_wp.aspx?dv=local&lang=ch",
    "https://bet.hkjc.com/racing/pages/odds_wp.aspx?lang=en&dv=local",
    "https://bet.hkjc.com/racing/pages/odds_wp.aspx?lang=ch&dv=local",
    "https://bet.hkjc.com/racing/pages/odds_wp.aspx?lang=en&dv=local&date={date}&venue={course}&raceno={race}",
    "https://bet.hkjc.com/racing/pages/odds_wp.aspx?lang=ch&dv=local&date={date}&venue={course}&raceno={race}",
]
RUNTIME_CONFIG: dict[str, str] = {}


@dataclass
class AiOddsResult:
    win: dict[int, float]
    place: dict[int, float]
    source_status: str
    sources_checked: list[str]
    cached: bool = False
    tokens_used: int = 0


def ai_odds_config_status() -> dict[str, object]:
    templates = _candidate_url_templates()
    return {
        "has_api_key": bool(_config_value("OPENAI_API_KEY")),
        "base_url": _config_value("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL),
        "model": _config_value("OPENAI_ODDS_MODEL", "gpt-5.2"),
        "api_mode": _config_value("OPENAI_ODDS_API_MODE", "auto").lower() or "auto",
        "has_candidate_urls": bool(templates),
        "using_default_candidate_urls": not bool(_config_value("HK_AI_ODDS_URLS")),
        "candidate_url_count": len(templates),
        "candidate_urls": templates,
        "cache_minutes": int(_config_value("HK_AI_ODDS_CACHE_MINUTES", "5") or "5"),
    }


def update_ai_odds_config(payload: dict[str, object]) -> dict[str, object]:
    mapping = {
        "api_key": "OPENAI_API_KEY",
        "base_url": "OPENAI_BASE_URL",
        "model": "OPENAI_ODDS_MODEL",
        "api_mode": "OPENAI_ODDS_API_MODE",
        "candidate_urls": "HK_AI_ODDS_URLS",
        "cache_minutes": "HK_AI_ODDS_CACHE_MINUTES",
    }
    if payload.get("clear_api_key"):
        RUNTIME_CONFIG.pop("OPENAI_API_KEY", None)
    for field, env_key in mapping.items():
        if field not in payload:
            continue
        value = str(payload.get(field) or "").strip()
        if field == "api_key" and not value:
            continue
        if value:
            RUNTIME_CONFIG[env_key] = value
        elif env_key != "OPENAI_API_KEY":
            RUNTIME_CONFIG.pop(env_key, None)
    return ai_odds_config_status()


def find_odds_with_ai(
    race_date: str,
    venue_code: str,
    race_no: int,
    refresh: bool = False,
    allow_ai: bool = True,
) -> AiOddsResult:
    cache_path = _cache_path(race_date, venue_code, race_no)
    if not refresh:
        cached = _read_cache(cache_path)
        if cached is not None:
            return AiOddsResult(
                win={int(key): float(value) for key, value in (cached.get("win") or {}).items()},
                place={int(key): float(value) for key, value in (cached.get("place") or {}).items()},
                source_status=cached.get("source_status") or "\u5df2\u8bfb\u53d6 AI \u7f13\u5b58\u8d54\u7387",
                sources_checked=cached.get("sources_checked") or [],
                cached=True,
                tokens_used=int(cached.get("tokens_used") or 0),
            )

    urls = _candidate_urls(race_date, venue_code, race_no)
    if not urls:
        return AiOddsResult(
            win={},
            place={},
            source_status="\u672a\u914d\u7f6e AI \u5019\u9009\u8d54\u7387\u7f51\u9875\uff1a\u8bf7\u8bbe\u7f6e HK_AI_ODDS_URLS",
            sources_checked=[],
        )

    pages: list[dict[str, str]] = []
    readable_pages: list[dict[str, str]] = []
    for url in urls:
        page = _fetch_page(url)
        if _needs_render(page):
            page = _fetch_rendered_page(url, page)
        pages.append(page)
        if page.get("text"):
            readable_pages.append(page)
            parsed = _parse_hkjc_win_place_text(race_date, venue_code, race_no, [page])
            if parsed:
                win, place = parsed
                result = AiOddsResult(
                    win=win,
                    place=place,
                    source_status="\u8d54\u7387\u5df2\u7531 HKJC \u6e32\u67d3\u9875\u672c\u5730\u89e3\u6790",
                    sources_checked=[url],
                    tokens_used=0,
                )
                _write_cache(cache_path, result)
                return result
    if not readable_pages:
        return AiOddsResult(
            win={},
            place={},
            source_status=_unreadable_pages_status(pages),
            sources_checked=urls,
        )

    parsed = _parse_hkjc_win_place_text(race_date, venue_code, race_no, readable_pages)
    if parsed:
        win, place = parsed
        result = AiOddsResult(
            win=win,
            place=place,
            source_status="\u8d54\u7387\u5df2\u7531 HKJC \u6e32\u67d3\u9875\u672c\u5730\u89e3\u6790",
            sources_checked=urls,
            tokens_used=0,
        )
        _write_cache(cache_path, result)
        return result

    if not allow_ai:
        return AiOddsResult(
            win={},
            place={},
            source_status="\u672c\u5730 HKJC \u8d54\u7387\u9875\u672a\u80fd\u89e3\u6790\uff0c\u6279\u91cf\u6a21\u5f0f\u5df2\u8df3\u8fc7 AI \u8c03\u7528",
            sources_checked=urls,
        )

    api_key = _config_value("OPENAI_API_KEY")
    if not api_key:
        return AiOddsResult(
            win={},
            place={},
            source_status="\u672a\u8bbe\u7f6e OPENAI_API_KEY\uff0c\u5df2\u6293\u5019\u9009\u7f51\u9875\u4f46\u672a\u8c03\u7528 AI",
            sources_checked=urls,
        )

    try:
        payload = _call_openai_extract(api_key, race_date, venue_code, race_no, readable_pages)
    except HTTPError as exc:
        detail = _http_error_detail(exc)
        return AiOddsResult(
            win={},
            place={},
            source_status=f"AI \u8c03\u7528\u5931\u8d25\uff1aHTTP {exc.code}{detail}\uff0c\u8bf7\u68c0\u67e5 API Key / Base URL / \u6a21\u578b",
            sources_checked=urls,
        )
    except (URLError, TimeoutError) as exc:
        return AiOddsResult(
            win={},
            place={},
            source_status=f"AI \u8c03\u7528\u5931\u8d25\uff1a{exc.__class__.__name__}\uff0c\u8bf7\u68c0\u67e5\u4e2d\u8f6c\u7ad9\u8fde\u63a5",
            sources_checked=urls,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        return AiOddsResult(
            win={},
            place={},
            source_status=f"AI \u8fd4\u56de\u683c\u5f0f\u65e0\u6cd5\u89e3\u6790\uff1a{exc.__class__.__name__}",
            sources_checked=urls,
        )
    win, place = _parse_ai_payload(payload)
    tokens_used = int(payload.get("_tokens_used") or 0) if isinstance(payload, dict) else 0
    status = _status_from_pages(readable_pages, bool(win or place))
    result = AiOddsResult(win=win, place=place, source_status=status, sources_checked=urls, tokens_used=tokens_used)
    _write_cache(cache_path, result)
    return result


def _candidate_urls(race_date: str, venue_code: str, race_no: int) -> list[str]:
    templates = _candidate_url_templates()
    urls: list[str] = []
    for template in templates:
        template = template.strip()
        if not template:
            continue
        urls.append(
            template.format(
                date=race_date,
                date_compact=race_date.replace("-", ""),
                date_dmy=_date_dmy(race_date),
                course=venue_code,
                race=race_no,
                q_date=quote(race_date),
                q_date_dmy=quote(_date_dmy(race_date)),
                q_course=quote(venue_code),
                q_race=quote(str(race_no)),
            )
        )
    return urls


def _candidate_url_templates() -> list[str]:
    raw = _config_value("HK_AI_ODDS_URLS")
    if raw:
        return [item.strip() for item in re.split(r"[\n,]+", raw) if item.strip()]
    return DEFAULT_AI_ODDS_URLS


def _date_dmy(race_date: str) -> str:
    parts = race_date.split("-")
    if len(parts) == 3:
        return f"{parts[2]}-{parts[1]}-{parts[0]}"
    return race_date


def _fetch_page(url: str) -> dict[str, str]:
    try:
        request = Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 HKJCAnalysisAgent/0.2",
                "Accept": "text/html,application/xhtml+xml,text/plain",
            },
        )
        html = http_get_text(request, timeout=20, retries=2, label="AI Odds Page")
        return {"url": url, "text": _html_to_text(html)[:12000]}
    except Exception as exc:
        return {"url": url, "text": "", "error": exc.__class__.__name__}


def _needs_render(page: dict[str, str]) -> bool:
    text = (page.get("text") or "").lower()
    if not text:
        return True
    return "enable javascript" in text or len(text) < 200


def _fetch_rendered_page(url: str, fallback: dict[str, str]) -> dict[str, str]:
    node = shutil.which("node.exe") or shutil.which("node")
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if not node and not npx:
        fallback["error"] = f"{fallback.get('error') or ''}; render_unavailable_no_node".strip("; ")
        return fallback
    script = RENDER_SCRIPT.resolve()
    if not script.exists():
        fallback["error"] = f"{fallback.get('error') or ''}; render_script_missing".strip("; ")
        return fallback
    command = [node, str(script), url] if node else [npx, "--yes", "--package", "playwright", "node", str(script), url]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=55,
            check=False,
        )
    except Exception as exc:
        fallback["error"] = f"{fallback.get('error') or ''}; render_failed_{exc.__class__.__name__}".strip("; ")
        return fallback

    if completed.returncode != 0:
        detail = _render_error_detail(completed.stderr)
        fallback["error"] = f"{fallback.get('error') or ''}; render_failed{detail}".strip("; ")
        return fallback
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        fallback["error"] = f"{fallback.get('error') or ''}; render_json_decode_failed".strip("; ")
        return fallback
    text = str(payload.get("text") or "").strip()
    if not text:
        fallback["error"] = f"{fallback.get('error') or ''}; rendered_empty".strip("; ")
        return fallback
    return {
        "url": str(payload.get("url") or url),
        "title": str(payload.get("title") or ""),
        "text": text[:20000],
        "rendered": "true",
    }


def _render_error_detail(stderr: str) -> str:
    if not stderr:
        return ""
    try:
        payload = json.loads(stderr.strip().splitlines()[-1])
        message = payload.get("message") or payload.get("error") or ""
    except (json.JSONDecodeError, IndexError, AttributeError):
        message = stderr
    message = re.sub(r"\s+", " ", str(message)).strip()
    return f":{message[:180]}" if message else ""


def _call_openai_extract(
    api_key: str,
    race_date: str,
    venue_code: str,
    race_no: int,
    pages: list[dict[str, str]],
) -> dict:
    mode = _config_value("OPENAI_ODDS_API_MODE", "auto").lower() or "auto"
    if mode == "responses":
        return _call_openai_responses(api_key, race_date, venue_code, race_no, pages)
    if mode in {"chat", "chat_completions", "chat-completions"}:
        return _call_openai_chat(api_key, race_date, venue_code, race_no, pages)
    try:
        return _call_openai_responses(api_key, race_date, venue_code, race_no, pages)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, ValueError):
        return _call_openai_chat(api_key, race_date, venue_code, race_no, pages)


def _call_openai_responses(
    api_key: str,
    race_date: str,
    venue_code: str,
    race_no: int,
    pages: list[dict[str, str]],
) -> dict:
    model = _config_value("OPENAI_ODDS_MODEL", "gpt-5.2")
    request_body = {
        "model": model,
        "input": _odds_prompt(race_date, venue_code, race_no, pages),
        "text": {"format": {"type": "json_object"}},
    }
    request = Request(
        _openai_endpoint("responses"),
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urlopen(request, timeout=60) as response:
        data = json.loads(response.read().decode("utf-8"))
    output_text = _extract_output_text(data)
    payload = json.loads(output_text) if output_text else {"win": {}, "place": {}, "notes": "empty output"}
    usage = data.get("usage") or {}
    if isinstance(payload, dict):
        payload["_tokens_used"] = int(usage.get("total_tokens") or 0)
    return payload


def _call_openai_chat(
    api_key: str,
    race_date: str,
    venue_code: str,
    race_no: int,
    pages: list[dict[str, str]],
) -> dict:
    model = _config_value("OPENAI_ODDS_MODEL", "gpt-5.2")
    request_body = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You extract Hong Kong horse racing odds. Return strict JSON only with keys "
                    "win, place, notes. Do not guess. Only include odds explicitly present in the text."
                ),
            },
            {"role": "user", "content": _odds_prompt(race_date, venue_code, race_no, pages)},
        ],
        "response_format": {"type": "json_object"},
    }
    request = Request(
        _openai_endpoint("chat/completions"),
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urlopen(request, timeout=60) as response:
        data = json.loads(response.read().decode("utf-8"))
    output_text = (
        (data.get("choices") or [{}])[0]
        .get("message", {})
        .get("content", "")
    )
    payload = json.loads(output_text) if output_text else {"win": {}, "place": {}, "notes": "empty output"}
    usage = data.get("usage") or {}
    if isinstance(payload, dict):
        payload["_tokens_used"] = int(usage.get("total_tokens") or 0)
    return payload


def _odds_prompt(race_date: str, venue_code: str, race_no: int, pages: list[dict[str, str]]) -> str:
    return json.dumps(
        {
            "race_date": race_date,
            "venue_code": venue_code,
            "race_no": race_no,
            "task": "Extract WIN and PLACE odds from the page text. Return valid JSON only. First verify the page is for the requested race date, venue/course, and race number. If the page shows another meeting, overseas race, wrong date, or ambiguous race, return empty win/place with notes. Return only odds explicitly present in the text. Do not infer missing odds.",
            "output_schema": {
                "win": {"horse_no": "decimal win odds"},
                "place": {"horse_no": "decimal place odds"},
                "notes": "short explanation or missing-data reason",
            },
            "pages": pages,
        },
        ensure_ascii=False,
    )


def _status_from_pages(pages: list[dict[str, str]], has_odds: bool) -> str:
    rendered = any(item.get("rendered") == "true" for item in pages)
    if has_odds and rendered:
        return "\u8d54\u7387\u5df2\u7531 AI \u6e32\u67d3\u7f51\u9875\u62bd\u53d6"
    if has_odds:
        return "\u8d54\u7387\u5df2\u7531 AI \u7f51\u9875\u62bd\u53d6"
    if rendered:
        return "\u9875\u9762\u5df2\u6e32\u67d3\u8bfb\u53d6\uff0cAI \u672a\u627e\u5230\u4e0e\u9009\u5b9a\u573a\u6b21\u5339\u914d\u7684\u53ef\u6821\u9a8c\u8d54\u7387"
    errors = [item.get("error") for item in pages if item.get("error")]
    if errors:
        return f"\u9875\u9762\u5df2\u8bfb\u53d6\uff0c\u4f46\u672a\u6e32\u67d3\u6216\u672a\u627e\u5230\u8d54\u7387\uff1a{'; '.join(errors)[:180]}"
    return "\u9875\u9762\u5df2\u8bfb\u53d6\uff0cAI \u672a\u627e\u5230\u53ef\u6821\u9a8c\u8d54\u7387"


def _unreadable_pages_status(pages: list[dict[str, str]]) -> str:
    errors = [f"{item.get('url', '')}: {item.get('error', 'empty')}" for item in pages[:4]]
    detail = "; ".join(errors)
    if detail:
        return f"\u5019\u9009\u7f51\u9875\u90fd\u672a\u8fd4\u56de\u53ef\u8bfb\u5185\u5bb9\uff1a{detail[:240]}"
    return "\u5019\u9009\u7f51\u9875\u90fd\u672a\u8fd4\u56de\u53ef\u8bfb\u5185\u5bb9"


def _parse_hkjc_win_place_text(
    race_date: str,
    venue_code: str,
    race_no: int,
    pages: list[dict[str, str]],
) -> tuple[dict[int, float], dict[int, float]] | None:
    for page in pages:
        text = page.get("text") or ""
        if not _looks_like_requested_hkjc_race(text, race_date, venue_code, race_no):
            continue
        parsed = _parse_hkjc_table_lines(text)
        if parsed:
            return parsed
    return None


def _looks_like_requested_hkjc_race(text: str, race_date: str, venue_code: str, race_no: int) -> bool:
    upper = text.upper()
    date_parts = race_date.split("-")
    date_markers = {race_date, race_date.replace("-", "/")}
    if len(date_parts) == 3:
        date_markers.add(f"{date_parts[2]}/{date_parts[1]}/{date_parts[0]}")
    has_date = any(marker in text for marker in date_markers)
    course_markers = {
        "HV": ("HV", "HAPPY VALLEY", "\u8dd1\u9a6c\u5730"),
        "ST": ("ST", "SHA TIN", "\u6c99\u7530"),
    }.get(venue_code.upper(), (venue_code.upper(),))
    has_course = any(marker in upper or marker in text for marker in course_markers)
    has_race = f"RACE {race_no}" in upper or re.search(rf"(^|\n)\s*{race_no}\s*(\n|$)", text)
    return has_date and has_course and has_race and "WIN" in upper and "PLACE" in upper


def _parse_hkjc_table_lines(text: str) -> tuple[dict[int, float], dict[int, float]] | None:
    lines = [line.strip() for line in text.splitlines()]
    win: dict[int, float] = {}
    place: dict[int, float] = {}
    start = next(
        (
            index
            for index, line in enumerate(lines)
            if line.lower().startswith("no.") and "win" in line.lower() and "place" in line.lower()
        ),
        -1,
    )
    if start < 0:
        return None
    index = start + 1
    while index < len(lines):
        line = lines[index].strip()
        if line in {"F", "Field"} or line.startswith("Guide to Odds Change") or line.startswith("Total Investment"):
            break
        horse_no = _to_int(line)
        if horse_no is None:
            index += 1
            continue
        next_no = horse_no + 1
        block: list[str] = []
        index += 1
        while index < len(lines):
            current = lines[index].strip()
            if current in {"F", "Field"} or current.startswith("Guide to Odds Change") or current.startswith("Total Investment"):
                break
            current_no = _to_int(current)
            if current_no is not None and current_no == next_no:
                break
            block.append(current)
            index += 1
        odds_values = [_to_float(value) for value in block if _to_float(value) is not None]
        if len(odds_values) >= 2:
            win[horse_no] = odds_values[-2]
            place[horse_no] = odds_values[-1]
        elif len(odds_values) == 1:
            win[horse_no] = odds_values[0]
    if win or place:
        return win, place
    return None


def _openai_endpoint(path: str) -> str:
    base_url = _config_value("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/")
    return f"{base_url}/{path.lstrip('/')}"


def _extract_output_text(data: dict) -> str:
    if data.get("output_text"):
        return str(data["output_text"])
    chunks: list[str] = []
    for item in data.get("output") or []:
        for content in item.get("content") or []:
            if content.get("type") in {"output_text", "text"} and content.get("text"):
                chunks.append(str(content["text"]))
    return "".join(chunks)


def _http_error_detail(exc: HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8", errors="replace").strip()
    except Exception:
        body = ""
    if not body:
        return ""
    body = re.sub(r"\s+", " ", body)
    return f"\uff1a{body[:260]}"


def _parse_ai_payload(payload: object) -> tuple[dict[int, float], dict[int, float]]:
    if not isinstance(payload, dict):
        return {}, {}
    return _normalize_odds_map(payload.get("win")), _normalize_odds_map(payload.get("place"))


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


def _cache_path(race_date: str, venue_code: str, race_no: int) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", f"{race_date}_{venue_code}_R{race_no}")
    return CACHE_DIR / f"{safe}.json"


def _read_cache(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        captured_at = datetime.fromisoformat(data.get("captured_at") or "")
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    ttl_minutes = int(_config_value("HK_AI_ODDS_CACHE_MINUTES", "5") or "5")
    if datetime.now() - captured_at > timedelta(minutes=ttl_minutes):
        return None
    return data


def _write_cache(path: Path, result: AiOddsResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "captured_at": datetime.now().isoformat(timespec="seconds"),
                "win": result.win,
                "place": result.place,
                "source_status": result.source_status,
                "sources_checked": result.sources_checked,
                "tokens_used": result.tokens_used,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _html_to_text(html: str) -> str:
    html = re.sub(r"<script\b.*?</script>", " ", html, flags=re.I | re.S)
    html = re.sub(r"<style\b.*?</style>", " ", html, flags=re.I | re.S)
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
    html = re.sub(r"</(?:tr|p|div|li|h[1-6]|table)>", "\n", html, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", html)
    text = unescape(text)
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n\s+", "\n", text)).strip()


def _to_int(value: object) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _to_float(value: object) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _config_value(key: str, default: str = "") -> str:
    return (RUNTIME_CONFIG.get(key) or os.getenv(key, default) or default).strip()
