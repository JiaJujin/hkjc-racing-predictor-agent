"""天喜赛马数据库 GitHub API 客户端。

通过 api.github.com 获取天喜仓库数据（非 raw.githubusercontent.com，后者被墙）。
所有获取的数据本地缓存到 data/tianxi_cache/ 下。
"""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path
from urllib.request import Request

from .http_retry import http_get, HttpError

API_BASE = "https://api.github.com/repos/sleepingarhat/tianxi-racing"
CACHE_DIR = Path("data/tianxi_cache")
CACHE_TTL = 3600  # 1 小时缓存


def _cache_path(*parts: str) -> Path:
    p = CACHE_DIR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _get_json(url: str, cache_file: Path | None = None, ttl: int = CACHE_TTL) -> dict | list | None:
    """GET 并解析 JSON，支持缓存。"""
    if cache_file and cache_file.exists():
        age = time.time() - cache_file.stat().st_mtime
        if age < ttl:
            return json.loads(cache_file.read_text(encoding="utf-8"))

    req = Request(url, headers={
        "User-Agent": "hkjc-agent/1.0",
        "Accept": "application/vnd.github.v3+json",
    })
    try:
        raw = http_get(req, timeout=30, retries=3, backoff=2.0, label="Tianxi API")
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        if cache_file and cache_file.exists():
            return json.loads(cache_file.read_text(encoding="utf-8"))
        raise

    if cache_file:
        cache_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def _get_blob_base64(sha: str, cache_file: Path | None = None) -> str:
    """获取 Git Blob 的 base64 内容并解码为 UTF-8 文本。"""
    if cache_file and cache_file.exists():
        age = time.time() - cache_file.stat().st_mtime
        if age < CACHE_TTL:
            return cache_file.read_text(encoding="utf-8")

    url = f"{API_BASE}/git/blobs/{sha}"
    data = _get_json(url)
    if not data or "content" not in data:
        raise RuntimeError(f"无法获取 blob {sha}")

    content = data["content"].replace("\n", "").replace("\r", "")
    decoded = base64.b64decode(content).decode("utf-8")

    if cache_file:
        cache_file.write_text(decoded, encoding="utf-8")
    return decoded


def fetch_changes_csv() -> list[dict]:
    """获取 racing-changes/changes.csv（赛前退赛/骑师/负重变更）。"""
    url = f"{API_BASE}/contents/data/racing-changes"
    entries = _get_json(url, cache_file=_cache_path("racing-changes-index.json"))
    if not entries:
        return []

    target = None
    for e in entries:
        if e.get("name") == "changes.csv":
            target = e
            break
    if not target:
        return []

    csv_text = _get_blob_base64(
        target["sha"],
        cache_file=_cache_path("changes.csv"),
    )
    return _parse_csv(csv_text)


def fetch_incidents_manifest() -> list[dict]:
    """获取 incidents/manifest.jsonl（所有赛后事故报告索引）。"""
    url = f"{API_BASE}/contents/data/incidents/manifest.jsonl"
    entries = _get_json(url, cache_file=_cache_path("incidents-manifest-index.json"))
    if not entries:
        return []

    sha = entries.get("sha", "")
    text = _get_blob_base64(sha, cache_file=_cache_path("incidents-manifest.jsonl"))

    records = []
    for line in text.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return records


def fetch_incidents_snapshot(snapshot_path: str) -> list[dict]:
    """获取单个 incident snapshot 的 incidents.csv 内容。

    Args:
        snapshot_path: manifest 中 files[] 的相对路径，
                       如 "data/incidents/snapshots/2026-11-18_HV/xxx/incidents.csv"
    """
    cache_key = snapshot_path.replace("/", "_")
    # 去掉 data_incidents_ 前缀（如果存在）
    if cache_key.startswith("data_incidents_"):
        cache_key = cache_key[len("data_incidents_"):]
    cache_file = _cache_path("incidents-snapshots", cache_key)

    # manifest 中的 path 是 snapshots/...，需要加 data/incidents/ 前缀
    full_path = f"data/incidents/{snapshot_path}"
    url = f"{API_BASE}/contents/{full_path}"
    entry = _get_json(url, ttl=86400)  # snapshot 不变，缓存 1 天
    if not entry or "sha" not in entry:
        return []

    csv_text = _get_blob_base64(entry["sha"], cache_file=cache_file)
    return _parse_csv(csv_text)


def fetch_recent_incidents(race_date: str, days_back: int = 90) -> list[dict]:
    """获取指定日期之前 days_back 天内的所有 incidents 记录。

    优化：每个 (race_date, venue) 只取最新一份 snapshot（manifest 中同一天可能有多份快照，
    选 scraped_at 最新的那份），大幅减少 API 调用量。
    """
    from datetime import datetime, timedelta

    manifest = fetch_incidents_manifest()
    cutoff = datetime.strptime(race_date, "%Y-%m-%d")
    start = cutoff - timedelta(days=days_back)

    # 按 (race_date, venue) 分组，每组只保留 scraped_at 最新的 entry
    best_per_day: dict[tuple, dict] = {}
    for entry in manifest:
        rd = entry.get("race_date", "")
        try:
            d = datetime.strptime(rd, "%Y-%m-%d")
        except ValueError:
            continue
        if d < start or d > cutoff:
            continue

        key = (rd, entry.get("venue", ""))
        if key not in best_per_day:
            best_per_day[key] = entry
        else:
            # 比较 scraped_at，保留更新的
            existing = best_per_day[key].get("scraped_at", "")
            current = entry.get("scraped_at", "")
            if current > existing:
                best_per_day[key] = entry

    # 只拉每组中最新 entry 的 incidents.csv
    all_incidents: list[dict] = []
    for entry in best_per_day.values():
        for file_info in entry.get("files", []):
            fpath = file_info.get("path", "")
            fname = file_info.get("name", "") or fpath.split("/")[-1]
            if not fname.endswith("incidents.csv"):
                continue
            path = file_info.get("path", "")
            if not path:
                continue
            try:
                rows = fetch_incidents_snapshot(path)
                all_incidents.extend(rows)
            except Exception:
                pass

    return all_incidents


def _parse_csv(text: str) -> list[dict]:
    """简易 CSV 解析器（处理 BOM + 内嵌换行）。"""
    import csv
    from io import StringIO

    if text.startswith("\ufeff"):
        text = text[1:]

    reader = csv.DictReader(StringIO(text))
    return list(reader)