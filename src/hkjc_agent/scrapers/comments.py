from __future__ import annotations

import re
from html import unescape
from urllib.parse import urlencode
from urllib.request import Request

from ..http_retry import http_get_text


BASE_URL = "https://racing.hkjc.com/en-us/local/information/corunning"


def fetch_comments(date: str | None = None, race_no: int | None = None) -> dict[int, list[str]]:
    url = build_comments_url(date, race_no)
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 HKJCAnalysisAgent/0.2",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Encoding": "identity",
            "Connection": "close",
        },
    )
    html = http_get_text(request, timeout=30, retries=2, label="HKJC Comments")
    return parse_comments_html(html)


def build_comments_url(date: str | None, race_no: int | None) -> str:
    if not date:
        return BASE_URL
    params = {"date": date.replace("-", "")}
    if race_no:
        params["raceno"] = str(race_no)
    return f"{BASE_URL}?{urlencode(params)}"


def parse_comments_html(html: str) -> dict[int, list[str]]:
    rows = re.findall(r"<tr(?:\s[^>]*)?>\s*(.*?)\s*</tr>", html, flags=re.S | re.I)
    comments: dict[int, list[str]] = {}
    for row in rows:
        cells = [_clean_cell(cell) for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, flags=re.S | re.I)]
        if len(cells) < 6:
            continue
        horse_no = _to_int(cells[1])
        comment = cells[5]
        if horse_no is None or not comment:
            continue
        tags = tags_from_comment(comment)
        if tags:
            comments[horse_no] = tags
    return comments


def tags_from_comment(comment: str) -> list[str]:
    text = comment.lower()
    rules = [
        (("slowly away", "slow to begin", "jumped only fairly", "missed the start", "began awkwardly"), "慢闸"),
        (("checked", "crowded", "bumped", "hampered", "unbalanced", "interrupted"), "受阻"),
        (("no clear run", "held up", "unable to obtain clear running", "blocked"), "无位"),
        (("wide throughout", "very wide", "raced wide", "wide into straight", "wide turning in"), "外叠"),
        (("hung in", "hung out", "lay in", "lay out"), "内闪/外闪"),
        (("over-raced", "keen", "proved difficult to settle"), "抢口"),
        (("weakened", "gave ground", "faded"), "末段转弱"),
        (("one-paced", "no impression", "failed to close off"), "冲刺平平"),
        (("made some progress", "closed off", "ran on"), "末段追势"),
        (("roarer",), "气管声"),
        (("see racing incidents",), "另见竞赛事件"),
    ]
    tags: list[str] = []
    for needles, tag in rules:
        if any(needle in text for needle in needles):
            tags.append(tag)
    return tags


def _clean_cell(cell: str) -> str:
    cell = re.sub(r"<br\s*/?>", " ", cell, flags=re.I)
    cell = re.sub(r"<[^>]+>", " ", cell)
    cell = unescape(cell)
    return re.sub(r"\s+", " ", cell).strip()


def _to_int(value: str) -> int | None:
    value = value.strip()
    if re.fullmatch(r"\d+", value):
        return int(value)
    return None

