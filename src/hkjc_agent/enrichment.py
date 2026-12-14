"""数据富化模块 — 为 HorseEntry 填充试闸、晨操、兽医、跑法等评分所需字段。

在 predict_race() 排位表抓取后、评分前调用 enrich_entries()。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import Race


@dataclass
class EnrichmentReport:
    """富化健康检查报告 — 每步的覆盖率和数据来源。"""
    total_horses: int = 0

    # Step 1: 跑法
    running_style_filled: int = 0

    # Step 1.5: 往绩
    course_distance_filled: int = 0
    distance_record_filled: int = 0
    surface_record_filled: int = 0

    # Step 2: 试闸/晨操
    trackwork_source: str = ""          # "on.cc" | "HKJC" | ""
    barrier_trials_filled: int = 0
    trackwork_filled: int = 0
    trackwork_score_filled: int = 0

    # Step 3: 退赛/变更
    scratch_check_available: bool = False
    scratches_found: int = 0

    # Step 3.5: 兽医
    vet_source: str = ""                # "Tianxi" | "HKJC" | ""
    vet_record_filled: int = 0
    vet_risk_filled: int = 0

    # Step 4: 骑练状态
    jockey_stats_filled: int = 0
    trainer_stats_filled: int = 0

    # Warnings
    warnings: list[str] = field(default_factory=list)

    @property
    def overall_health(self) -> str:
        """单行健康状态: good / degraded / poor"""
        if not self.total_horses:
            return "empty"
        critical_coverage = min(
            self.barrier_trials_filled / self.total_horses if self.total_horses else 0,
            self.vet_risk_filled / self.total_horses if self.total_horses else 0,
            self.running_style_filled / self.total_horses if self.total_horses else 0,
        )
        if critical_coverage >= 0.8:
            return "good"
        elif critical_coverage >= 0.4:
            return "degraded"
        return "poor"

    def summary(self) -> str:
        """生成单行摘要。"""
        n = self.total_horses
        if not n:
            return "无马匹"
        parts = [
            f"跑法{self.running_style_filled}/{n}",
            f"试闸{self.barrier_trials_filled}/{n}({self.trackwork_source or '无'})",
            f"兽医{self.vet_record_filled}/{n}({self.vet_source or '无'})",
            f"同场同程{self.course_distance_filled}/{n}",
        ]
        if self.warnings:
            parts.append(f"⚠ {len(self.warnings)}个告警")
        return f"富化报告 [{self.overall_health}]: " + " | ".join(parts)

    def detailed(self) -> str:
        """详细报告。"""
        lines = [self.summary(), f"  详情 (共{self.total_horses}匹):"]
        lines.append(f"    跑法: {self.running_style_filled}/{self.total_horses} 已填充")
        lines.append(f"    往绩: 同场同程{self.course_distance_filled} 同程{self.distance_record_filled} 同场地{self.surface_record_filled}")
        lines.append(f"    试闸/晨操: {self.barrier_trials_filled}匹有试闸 {self.trackwork_score_filled}匹有评分 来源={self.trackwork_source or '无'}")
        lines.append(f"    退赛检查: {'可用' if self.scratch_check_available else '不可用'} 发现{self.scratches_found}匹退赛")
        lines.append(f"    兽医: {self.vet_record_filled}匹有记录 {self.vet_risk_filled}匹有风险分 来源={self.vet_source or '无'}")
        lines.append(f"    骑练: 骑师{self.jockey_stats_filled} 练马师{self.trainer_stats_filled}")
        if self.warnings:
            lines.append("    告警:")
            for w in self.warnings:
                lines.append(f"      ⚠ {w}")
        return "\n".join(lines)


def enrich_entries(
    race: "Race",
    race_date: str,
    course: str,
    race_no: int,
    verbose: bool = True,
) -> EnrichmentReport:
    """富化 race.entries 中每匹马的试闸/晨操/兽医/跑法数据。

    设置字段：
      HorseEntry.barrier_trials    — 试闸摘要文本
      HorseEntry.trackwork          — 晨操摘要文本
      HorseEntry._trackwork_score   — 试闸/晨操综合评分 (0-8)
      HorseEntry.vet_record         — 兽医记录摘要
      HorseEntry._vet_risk_score    — 兽医风险分 (0-15)
      HorseEntry.running_style      — 从 DB 补充跑法
      HorseEntry._jockey_win_rate   — 骑师近14天胜率
      HorseEntry._trainer_win_rate  — 练马师近14天胜率

    Returns:
        EnrichmentReport — 健康检查报告
    """

    def _log(msg: str):
        if verbose:
            print(f"  富化: {msg}", file=sys.stderr)

    report = EnrichmentReport(total_horses=len(race.entries))

    # ── 1. 跑法: 从 DB 补充 ──
    from .running_style import lookup_style as lookup_running_style
    filled_styles = 0
    for horse in race.entries:
        if not horse.running_style:
            style = lookup_running_style(horse.horse_name, horse_code=horse.horse_code)
            if style:
                horse.running_style = style
                filled_styles += 1
    report.running_style_filled = filled_styles
    if filled_styles:
        _log(f"跑法补充 {filled_styles}/{len(race.entries)} 匹")
    if filled_styles < len(race.entries) * 0.5 and len(race.entries) > 0:
        report.warnings.append(f"跑法覆盖率低: {filled_styles}/{len(race.entries)}")

    # ── 1.5. 同场同程/同程/场地往绩: SQLite 优先, JSON 兜底 ──
    form_filled = 0
    dist_filled = 0
    surf_filled = 0
    form_source = ""

    # 1.5a. SQLite racing_db（P3 蓄水）— 毫秒级查询
    try:
        from .racing_db import (
            get_db as get_racing_db,
            get_course_distance_record,
            get_distance_record,
            get_surface_record,
        )
        db = get_racing_db(readonly=True)
        for horse in race.entries:
            code = horse.horse_code or None
            if not horse.course_distance_record:
                cd = get_course_distance_record(
                    db, horse.horse_name, race.venue, race.surface, race.distance,
                    horse_code=code,
                )
                if cd:
                    horse.course_distance_record = cd
                    form_filled += 1
            if not horse.distance_record:
                dr = get_distance_record(
                    db, horse.horse_name, race.distance, horse_code=code,
                )
                if dr:
                    horse.distance_record = dr
                    dist_filled += 1
            if not horse.surface_record:
                sr = get_surface_record(
                    db, horse.horse_name, race.surface, horse_code=code,
                )
                if sr:
                    horse.surface_record = sr
                    surf_filled += 1
        db.close()
        form_source = "SQLite"
    except Exception as exc:
        _log(f"SQLite 往绩查询失败: {exc}，降级到 JSON")

    # 1.5b. JSON 兜底（form_analyzer）
    if form_source == "":
        try:
            from .form_analyzer import (
                load_form_db,
                lookup_course_distance_record,
                lookup_distance_record,
                lookup_surface_record,
            )
            form_db = load_form_db()
            for horse in race.entries:
                code = horse.horse_code or None
                if not horse.course_distance_record:
                    cd = lookup_course_distance_record(
                        form_db, horse.horse_name, race.venue, race.surface, race.distance,
                        horse_code=code,
                    )
                    if cd:
                        horse.course_distance_record = cd
                        form_filled += 1
                if not horse.distance_record:
                    dr = lookup_distance_record(
                        form_db, horse.horse_name, race.distance, horse_code=code,
                    )
                    if dr:
                        horse.distance_record = dr
                        dist_filled += 1
                if not horse.surface_record:
                    sr = lookup_surface_record(
                        form_db, horse.horse_name, race.surface, horse_code=code,
                    )
                    if sr:
                        horse.surface_record = sr
                        surf_filled += 1
            form_source = "JSON"
        except Exception as exc:
            _log(f"往绩统计失败: {exc}")
            report.warnings.append(f"往绩统计失败: {exc}")

    report.course_distance_filled = form_filled
    report.distance_record_filled = dist_filled
    report.surface_record_filled = surf_filled
    if form_filled:
        _log(f"往绩补充({form_source}) {form_filled}/{len(race.entries)} 匹")

    # ── 2. 试闸/晨操: on.cc 优先, HKJC 兜底 ──
    trackwork_enriched = 0
    trial_count = 0
    score_count = 0
    worked = False

    # 2a. on.cc 晨操（可靠稳定）
    try:
        from .scrapers.trackwork_oncc import fetch_trackwork_oncc
        oncc_data = fetch_trackwork_oncc(race_no, race_date)
        if oncc_data:
            for horse in race.entries:
                tw = oncc_data.get(horse.horse_no)
                if tw is None:
                    continue
                horse._trackwork_score = tw.trackwork_score
                score_count += 1
                parts = []
                if tw.has_trial:
                    parts.append(f"试闸{tw.trial_venue}{tw.trial_distance}m P{tw.trial_position}/{tw.trial_field}")
                if tw.fast_work_days:
                    parts.append(f"快跳{tw.fast_work_days}课")
                if tw.grass_trials:
                    parts.append(f"草闸{tw.grass_trials}课")
                if tw.swim_sessions:
                    parts.append(f"游水{tw.swim_sessions}次")
                horse.barrier_trials = "; ".join(parts) if parts else None
                if horse.barrier_trials:
                    trial_count += 1
                horse.trackwork = f"on.cc 快跳{tw.fast_work_days}课 评分{tw.trackwork_score}"
                trackwork_enriched += 1
            worked = True
            report.trackwork_source = "on.cc"
            _log(f"on.cc 晨操: {trackwork_enriched}/{len(race.entries)} 匹")
    except Exception as exc:
        _log(f"on.cc 晨操失败: {exc}")

    # 2b. HKJC 兜底
    if not worked:
        try:
            from .scrapers.trackwork import fetch_trackwork, extract_trial_summary
            hkjc_data = fetch_trackwork(race_date, course, race_no)
            if hkjc_data:
                for horse in race.entries:
                    tw = hkjc_data.get(horse.horse_no)
                    if tw is None:
                        continue
                    horse._trackwork_score = tw.get("trackwork_score", 0)
                    score_count += 1
                    summary = extract_trial_summary(hkjc_data, horse.horse_no)
                    horse.barrier_trials = summary
                    if summary:
                        trial_count += 1
                    if tw.get("has_recent_trial"):
                        horse.trackwork = f"HKJC 试闸评分{horse._trackwork_score}"
                    trackwork_enriched += 1
                report.trackwork_source = "HKJC"
            _log(f"HKJC 晨操: {trackwork_enriched}/{len(race.entries)} 匹")
        except Exception as exc:
            _log(f"HKJC 晨操失败: {exc}")
            report.warnings.append(f"晨操全部失败: {exc}")

    report.barrier_trials_filled = trial_count
    report.trackwork_filled = trackwork_enriched
    report.trackwork_score_filled = score_count
    if trackwork_enriched == 0 and len(race.entries) > 0:
        report.warnings.append("试闸/晨操数据完全缺失，评分将无试闸因子")

    # ── 3. 退赛/变更检查 (Tianxi changes.csv) ──
    scratch_info: dict = {}
    try:
        from .tianxi_vet import check_scratch_status
        scratch_info = check_scratch_status(race_date, course, race_no)
        report.scratch_check_available = True
        if scratch_info:
            scratched = [hn for hn, s in scratch_info.items() if s.get("change_type") == "scratch"]
            report.scratches_found = len(scratched)
            if scratched:
                _log(f"天喜退赛: {len(scratched)} 匹 ({scratched})")
            changed = [hn for hn, s in scratch_info.items() if s.get("change_type") != "scratch"]
            if changed:
                _log(f"天喜变更: {len(changed)} 匹")
            # 标记退赛马
            for horse in race.entries:
                si = scratch_info.get(horse.horse_no, {})
                if si.get("change_type") == "scratch":
                    horse._is_scratched = True
                    horse._scratch_reason = si.get("raw_text", "")
    except Exception as exc:
        _log(f"天喜 changes 失败: {exc}")

    # ── 3.5. 兽医记录 (Tianxi incidents 优先, HKJC 兜底) ──
    vet_enriched = 0
    vet_risk_count = 0
    vet_worked = False

    # 3.5a. Tianxi incidents 历史兽医数据
    try:
        from .tianxi_vet import (
            build_vet_profile,
            vet_record_text,
            vet_risk_score_from_profile,
        )
        horse_names = {h.horse_no: h.horse_name for h in race.entries}
        horse_codes = {h.horse_no: h.horse_code for h in race.entries if h.horse_code}
        profiles = build_vet_profile(race_date, course, race_no, horse_names, horse_codes)

        if profiles:
            for horse in race.entries:
                horse._vet_risk_score = 0  # 默认无风险
                profile = profiles.get(horse.horse_no, {})
                si = scratch_info.get(horse.horse_no, {})
                if si:
                    profile["scratch"] = si.get("change_type") == "scratch"
                    profile["scratch_reason"] = si.get("raw_text", "")
                    profile["change_type"] = si.get("change_type")

                text = vet_record_text(profile)
                score = vet_risk_score_from_profile(profile)

                if text:
                    horse.vet_record = text
                    horse._vet_risk_score = score
                    vet_enriched += 1
                    vet_risk_count += 1
                elif score > 0:
                    horse.vet_record = f"风险分{score}"
                    horse._vet_risk_score = score
                    vet_risk_count += 1

            vet_worked = True
            report.vet_source = "Tianxi"
            _log(f"天喜兽医: {vet_enriched}/{len(race.entries)} 匹有记录")
    except Exception as exc:
        _log(f"天喜兽医失败: {exc}")

    # 3.5b. HKJC 兜底
    if not vet_worked:
        try:
            from .scrapers.vet_records import fetch_vet_records, vet_risk_score
            vet_data = fetch_vet_records(race_date, course, race_no)
            if vet_data:
                for horse in race.entries:
                    entry = vet_data.get(horse.horse_no, {})
                    if not entry or not entry.get("issues"):
                        continue
                    issues = entry["issues"]
                    risk = entry.get("risk_level", "none")
                    count = entry.get("issue_count", 0)
                    issue_texts = []
                    for iss in issues[-3:]:
                        detail = iss.get("detail", "")[:60]
                        issue_texts.append(f"{iss.get('date', '')} {detail}")
                    horse.vet_record = "; ".join(issue_texts) if issue_texts else f"{count}条记录({risk})"
                    horse._vet_risk_score = vet_risk_score(horse.horse_no, vet_data)
                    vet_enriched += 1
                    vet_risk_count += 1
                report.vet_source = "HKJC"
                _log(f"HKJC兽医(兜底): {vet_enriched}/{len(race.entries)} 匹有记录")
        except Exception as exc:
            _log(f"HKJC兽医失败: {exc}")
            report.warnings.append(f"兽医全部失败: {exc}")

    report.vet_record_filled = vet_enriched
    report.vet_risk_filled = vet_risk_count
    if vet_enriched == 0 and len(race.entries) > 0:
        report.warnings.append("兽医数据完全缺失，无法评估马匹健康风险")

    # ── 4. 骑师/练马师近期状态 ──
    jt_enriched = 0
    jockey_count = 0
    trainer_count = 0
    try:
        jt_stats = _load_recent_jt_stats()
        if jt_stats:
            jockeys = jt_stats.get("jockeys", {})
            trainers = jt_stats.get("trainers", {})
            for horse in race.entries:
                if horse.jockey and horse.jockey in jockeys:
                    jr = jockeys[horse.jockey].get("win_rate_14d", 0)
                    if jr > 0:
                        horse._jockey_win_rate = jr
                        jt_enriched += 1
                        jockey_count += 1
                if horse.trainer and horse.trainer in trainers:
                    tr = trainers[horse.trainer].get("win_rate_14d", 0)
                    if tr > 0:
                        horse._trainer_win_rate = tr
                        trainer_count += 1
            report.jockey_stats_filled = jockey_count
            report.trainer_stats_filled = trainer_count
            if jt_enriched:
                _log(f"骑练状态: {jt_enriched} 条")
    except Exception:
        pass

    return report


def _load_recent_jt_stats() -> dict:
    """加载骑练近期统计，不存在则返回空。"""
    import json
    from pathlib import Path

    base = Path("data")
    jockey_path = base / "recent_jockey_stats.json"
    trainer_path = base / "recent_trainer_stats.json"

    result = {"jockeys": {}, "trainers": {}}
    try:
        if jockey_path.exists():
            result["jockeys"] = json.loads(jockey_path.read_text(encoding="utf-8"))
    except Exception:
        pass
    try:
        if trainer_path.exists():
            result["trainers"] = json.loads(trainer_path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return result


def filter_scratched(race: "Race") -> list[str]:
    """移除 race.entries 中已标记退赛的马匹，返回退赛马名列表。

    应在 enrich_entries() 之后、评分之前调用。
    """
    scratched_names: list[str] = []
    remaining = []
    for horse in race.entries:
        if getattr(horse, "_is_scratched", False):
            scratched_names.append(
                f"{horse.horse_no}号 {horse.horse_name}"
                + (f" ({getattr(horse, '_scratch_reason', '')})" if getattr(horse, "_scratch_reason", "") else "")
            )
        else:
            remaining.append(horse)
    race.entries = remaining
    return scratched_names