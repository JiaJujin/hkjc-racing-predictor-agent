"""天喜兽医数据集成 — 从 changes.csv + incidents 构建马匹健康风险画像。

赛前两层数据：
  1. changes.csv 实时退赛/变更 → 标记当日退赛马
  2. incidents 历史兽医检查 → 评估马匹过往健康风险

使用方式：
  from .tianxi_vet import build_vet_profile, check_scratch_status
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

DATA_DIR = Path("data")

# ── 兽医关键词风险分级 ──
HIGH_RISK_KEYWORDS = [
    "不良於行", "跛行", "lame", "骨折", "fracture", "broken",
    "肌腱", "tendon", "韧带", "ligament", "出血", "bleeding",
    "气管血", "气管内有血", "心率不正", "heart irregular",
    "喉咙手术", "tieback", "hobday", "roarer", "throat surgery",
    "会厌", "epiglottic", "因健康", "退出", "withdrawn",
    "不适宜", "unfit", "兽医意见", "veterinary advice",
    "须通过兽医", "必须通过兽医",
]
MEDIUM_RISK_KEYWORDS = [
    "表现令人失望", "表现欠佳", "disappointing", "poor performance",
    "发烧", "fever", "未出赛12个月", "unraced for 12 months",
    "阉割", "castration", "喘鸣", "roarer",
]


def _load_changes_cache(race_date: str) -> list[dict]:
    """从缓存或 API 加载 changes.csv，按赛日过滤。"""
    cache_path = DATA_DIR / "tianxi_cache" / "changes.csv"
    if not cache_path.exists():
        _log("  加载 changes.csv ...")
        from .tianxi_client import fetch_changes_csv
        rows = fetch_changes_csv()
        if rows:
            return rows

    try:
        import csv
        text = cache_path.read_text(encoding="utf-8")
        if text.startswith("\ufeff"):
            text = text[1:]
        from io import StringIO
        reader = csv.DictReader(StringIO(text))
        return list(reader)
    except Exception:
        return []


def check_scratch_status(race_date: str, course: str, race_no: int) -> dict[int, dict]:
    """检查指定比赛的退赛/变更信息。

    Returns: {horse_no: {change_type, raw_text, before_value, after_value, announced_at}}
    """
    rows = _load_changes_cache(race_date)
    result: dict[int, dict] = {}

    for row in rows:
        if (row.get("race_date") == race_date
                and row.get("venue") == course
                and row.get("race_number") == str(race_no)):
            hn_str = row.get("horse_number", "")
            try:
                hn = int(hn_str)
            except (ValueError, TypeError):
                # horse_number 可能是 horse_name，尝试 match
                continue

            result[hn] = {
                "change_type": row.get("change_type", ""),
                "raw_text": row.get("raw_text", ""),
                "before_value": row.get("before_value", ""),
                "after_value": row.get("after_value", ""),
                "announced_at": row.get("announced_at", ""),
            }

    return result


def build_vet_profile(
    race_date: str,
    course: str,
    race_no: int,
    horse_names: dict[int, str],
    horse_codes: dict[int, str] | None = None,
    days_back: int = 90,
) -> dict[int, dict]:
    """为比赛中的每匹马构建兽医风险画像。

    Args:
        race_date: 赛日 YYYY-MM-DD
        course: 马场 ST/HV
        race_no: 场次
        horse_names: {马号: 马名} 映射（racecard 给英文名，incidents 给中文名）
        horse_codes: {马号: horse_code} 映射，如 H180，用于跨数据源匹配
        days_back: 回溯天数，默认 90 天

    Returns:
        {horse_no: {
            scratch: bool,              # 当日是否退赛
            scratch_reason: str|None,   # 退赛原因（含兽医信息）
            change_type: str|None,      # 变更类型
            issues: [{date, detail, risk_level, race_no, venue}],
            issue_count: int,
            risk_level: "high"|"medium"|"none",
            risk_score: int (0-15),
            last_vet_check: str|None,   # 最近一次兽医检查日期
            last_vet_result: str|None,  # 最近一次兽医检查结果
        }}
    """
    cutoff_dt = datetime.strptime(race_date, "%Y-%m-%d")
    start_dt = cutoff_dt - timedelta(days=days_back)

    profiles: dict[int, dict] = {}

    # ── 1. 从 changes.csv 获取实时退赛/变更 ──
    scratches = check_scratch_status(race_date, course, race_no)
    for hn, info in scratches.items():
        # 判断退赛是否因兽医原因
        reason = info.get("raw_text", "")
        vet_scratch = _is_vet_scratch(reason)
        profiles[hn] = {
            "scratch": info.get("change_type") == "scratch",
            "vet_scratch": vet_scratch,
            "scratch_reason": reason if reason else None,
            "change_type": info.get("change_type"),
            "issues": [],
            "issue_count": 0,
            "risk_level": "high" if vet_scratch else "none",
            "risk_score": 10 if vet_scratch else 0,
            "last_vet_check": info.get("announced_at"),
            "last_vet_result": reason if vet_scratch else None,
        }

    # ── 2. 从 incidents 历史构建兽医履历 ──
    try:
        incidents = _load_incidents_cache(start_dt, cutoff_dt)
    except Exception as exc:
        _log(f"  incidents 加载失败（继续）: {exc}")
        incidents = []

    # 按马名 + horse_code 索引 incidents
    horse_name_set = set(horse_names.values())
    if horse_codes:
        horse_code_set = set(horse_codes.values())
        # code → horse_no 反向映射
        code_to_hn: dict[str, int] = {v: k for k, v in horse_codes.items() if v}
    else:
        horse_code_set = set()
        code_to_hn = {}

    horse_incidents: dict[str, list[dict]] = defaultdict(list)
    for inc in incidents:
        name = inc.get("horse_name", "")
        code = inc.get("horse_code", "")
        if name in horse_name_set:
            horse_incidents[name].append(inc)
        elif code and code in horse_code_set:
            # 用 code 匹配后，按对应 horse_no 存储
            hn = code_to_hn.get(code)
            if hn is not None:
                # 存到该 hn 对应的 name 下
                mapped_name = horse_names.get(hn, name)
                horse_incidents[mapped_name].append(inc)

    # 对每匹马分析历史
    for hn, name in horse_names.items():
        issues = horse_incidents.get(name, [])
        vet_issues = _extract_vet_issues(issues)

        if hn not in profiles:
            profiles[hn] = {
                "scratch": False,
                "vet_scratch": False,
                "scratch_reason": None,
                "change_type": None,
                "issues": vet_issues,
                "issue_count": len(vet_issues),
                "risk_level": "none",
                "risk_score": 0,
                "last_vet_check": None,
                "last_vet_result": None,
            }
        else:
            # 合并 incidents 数据
            profiles[hn]["issues"] = vet_issues
            profiles[hn]["issue_count"] += len(vet_issues)

        # 计算风险等级
        if profiles[hn].get("vet_scratch"):
            profiles[hn]["risk_level"] = "high"
            profiles[hn]["risk_score"] = max(profiles[hn]["risk_score"], 10)
        elif vet_issues:
            high_count = sum(1 for i in vet_issues if i["risk_level"] == "high")
            med_count = sum(1 for i in vet_issues if i["risk_level"] == "medium")
            if high_count > 0:
                profiles[hn]["risk_level"] = "high"
                profiles[hn]["risk_score"] = min(15, 8 + high_count)
            elif med_count > 1:
                profiles[hn]["risk_level"] = "medium"
                profiles[hn]["risk_score"] = min(8, 3 + med_count)
            elif med_count > 0:
                profiles[hn]["risk_level"] = "medium"
                profiles[hn]["risk_score"] = 4

        # 最近一次兽医检查
        if vet_issues:
            latest = vet_issues[0]
            profiles[hn]["last_vet_check"] = latest["date"]
            profiles[hn]["last_vet_result"] = latest["detail"][:120]

    return profiles


def vet_risk_score_from_profile(profile: dict | None) -> int:
    """从 build_vet_profile 的返回结果提取风险分 (0-15)。"""
    if not profile:
        return 0
    return profile.get("risk_score", 0)


def vet_record_text(profile: dict | None) -> str | None:
    """从 build_vet_profile 的返回结果生成兽医摘要文本。"""
    if not profile:
        return None

    parts = []

    if profile.get("scratch"):
        reason = profile.get("scratch_reason", "")
        vet_mark = " [兽医原因]" if profile.get("vet_scratch") else ""
        parts.append(f"⚠ 退赛{vet_mark}: {_strip_html(reason)[:80]}")

    if profile.get("last_vet_result") and not profile.get("scratch"):
        result = _strip_html(profile["last_vet_result"])[:100]
        parts.append(f"上次检查({profile['last_vet_check']}): {result}")

    risk = profile.get("risk_level", "none")
    count = profile.get("issue_count", 0)
    if count > 0 and not parts:
        parts.append(f"{count}条历史记录(风险:{risk})")

    return "; ".join(parts) if parts else None


def _extract_vet_issues(incidents: list[dict]) -> list[dict]:
    """从 incidents 记录中提取兽医相关条目。"""
    issues = []
    for inc in incidents:
        vet_note = inc.get("veterinary_note", "").strip()
        incident_text = inc.get("incident_text", "").strip()

        # 优先 veterinary_note，其次 incident_text
        text = vet_note or incident_text
        if not text:
            continue

        # 只收录有实质兽医检查的
        vet_keywords = ["兽医", "检查", "不良於行", "跛行", "lame", "injury",
                        "fracture", "bleeding", "心脏", "heart", "气管",
                        "tendon", "ligament", "veterinary"]
        has_vet = any(kw in text.lower() or kw in text for kw in vet_keywords)
        if not has_vet:
            continue

        risk = _classify_risk(text)
        issues.append({
            "date": inc.get("race_date", ""),
            "detail": text,
            "risk_level": risk,
            "race_no": inc.get("race_no", ""),
            "venue": inc.get("venue", ""),
            "horse_no": inc.get("horse_no", ""),
        })

    # 按日期倒序
    issues.sort(key=lambda x: x["date"], reverse=True)
    return issues


def _classify_risk(text: str) -> str:
    """从文本判断兽医风险等级。"""
    tl = text.lower()
    for kw in HIGH_RISK_KEYWORDS:
        if kw in tl or kw in text:
            return "high"
    for kw in MEDIUM_RISK_KEYWORDS:
        if kw in tl or kw in text:
            return "medium"
    return "none"


def _is_vet_scratch(reason: str) -> bool:
    """判断退赛公告是否含兽医原因。"""
    vet_keywords = ["兽医", "健康", "不适宜", "unfit", "veterinary",
                    "不良於行", "跛行", "lame", "injury"]
    rl = reason.lower()
    return any(kw in rl or kw in reason for kw in vet_keywords)


def _strip_html(text: str) -> str:
    """去除 HTML 标签。"""
    return re.sub(r'<[^>]+>', '', text)


def _load_incidents_cache(start_dt: datetime, end_dt: datetime) -> list[dict]:
    """从缓存加载 incidents 数据，不存在则调 API。"""
    cache_path = DATA_DIR / "tianxi_cache" / "incidents-manifest.jsonl"
    if not cache_path.exists():
        from .tianxi_client import fetch_recent_incidents
        return fetch_recent_incidents(end_dt.strftime("%Y-%m-%d"))

    try:
        text = cache_path.read_text(encoding="utf-8")
        import json

        records = []
        for line in text.strip().split("\n"):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                pass

        # 从 manifest 获取后，再检查是否需要取 snapshots
        # 先检查缓存是否有已保存的 incidents 数据
        snapshot_cache_dir = DATA_DIR / "tianxi_cache" / "incidents-snapshots"
        if list(snapshot_cache_dir.glob("*.csv")):
            return _read_cached_incidents(start_dt, end_dt)

        # 需要从 GitHub API 获取
        from .tianxi_client import fetch_recent_incidents
        return fetch_recent_incidents(end_dt.strftime("%Y-%m-%d"))
    except Exception:
        return []


def _read_cached_incidents(start_dt: datetime, end_dt: datetime) -> list[dict]:
    """读取已缓存的 incidents CSV 文件。"""
    import csv
    from io import StringIO

    snapshot_dir = DATA_DIR / "tianxi_cache" / "incidents-snapshots"
    all_rows = []

    for csv_file in snapshot_dir.glob("*.csv"):
        text = csv_file.read_text(encoding="utf-8")
        if text.startswith("\ufeff"):
            text = text[1:]
        reader = csv.DictReader(StringIO(text))
        for row in reader:
            rd = row.get("race_date", "")
            try:
                d = datetime.strptime(rd, "%Y-%m-%d")
            except ValueError:
                continue
            if start_dt <= d <= end_dt:
                all_rows.append(row)

    return all_rows


def _log(msg: str):
    print(f"  TianxiVet: {msg}", file=sys.stderr)