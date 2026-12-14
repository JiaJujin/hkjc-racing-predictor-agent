from __future__ import annotations

from .models import Race, RaceAnalysis
from .scoring import analyze_horse, diversify_top_three, _horse_profile, _build_pace_summary
from .enrichment import enrich_entries, filter_scratched
from .head_to_head import pairwise_adjustment


def analyze_race(race: Race) -> RaceAnalysis:
    missing_fields = _missing_fields(race)
    race_context, key_factors = _race_context(race)

    horse_analyses = [
        analyze_horse(race, horse, all_entries=race.entries)
        for horse in race.entries
    ]

    # ── 成对判别因子: 骑练内战/交锋/赔率比价 ──
    _apply_pairwise(horse_analyses, race.entries)

    # ── 位置Q多样化排名 ──
    place_q_ranking = diversify_top_three(horse_analyses)

    # ── 位置Q 配对推荐 ──
    from .qp_scorer import recommend_qp
    styles_map = {e.horse_no: e.running_style for e in race.entries if e.running_style}
    qp_rec = recommend_qp(horse_analyses, styles_map=styles_map)

    # ── 步速推演 ──
    pace_summary, pace_beneficiaries, pace_risks = _build_pace_summary(race)

    return RaceAnalysis(
        race=race,
        missing_fields=missing_fields,
        race_context=race_context,
        key_factors=key_factors,
        pace_summary=pace_summary,
        pace_beneficiaries=pace_beneficiaries,
        pace_risks=pace_risks,
        horse_analyses=horse_analyses,
        place_q_ranking=place_q_ranking,
        qp_recommendation=qp_rec,
    )


def predict_race(
    race_date: str,
    course: str,
    race_no: int,
    odds_source: str = "auto",
    refresh_racecard: bool = True,
    fetch_tips: bool = True,
    save: bool = True,
    verbose: bool = True,
):
    """统一的赛前预测：抓排位→抓赔率→抓贴士→分析→保存。

    这是所有预测入口的唯一实现。auto_pipeline / pre_race_predict / scoring_api 都调它。

    Args:
        race_date: 赛日 YYYY-MM-DD
        course: 马场 ST/HV
        race_no: 场次号
        odds_source: 赔率来源 (auto/oncc/stheadline/hkjc/cache)
        refresh_racecard: 优先实时抓取排位表（赛日应设为 True）
        fetch_tips: 是否抓取名家贴士
        save: 是否保存预测到 data/predictions/
        verbose: 是否打印进度到 stderr

    Returns:
        (race, analysis, odds_snapshot, save_result or None)
    """
    import sys
    from .scrapers.racecard import fetch_racecard
    from .scrapers.odds import fetch_odds, load_cached_odds

    def _log(msg: str):
        if verbose:
            print(msg, file=sys.stderr)

    # ── 1. 排位表：优先实时，失败用缓存 ──
    race = None
    try:
        race = fetch_racecard(race_date, course, race_no, refresh=refresh_racecard)
    except Exception:
        if refresh_racecard:
            _log("  实时排位表抓取失败，尝试预缓存...")
            try:
                race = fetch_racecard(race_date, course, race_no, refresh=False)
            except Exception as exc:
                _log(f"  排位表失败: {exc}")
                raise
        else:
            raise

    status = "HKJC实时" if not getattr(race, "cached", False) else "预缓存"
    _log(f"  排位表: {status} ({len(race.entries)}匹马)")

    # ── 1.5. 数据富化: 试闸/晨操/兽医/跑法 ──
    enrich_report = None
    try:
        enrich_report = enrich_entries(race, race_date, course, race_no, verbose=verbose)
        if enrich_report and verbose:
            _log(f"  {enrich_report.summary()}")
            for w in enrich_report.warnings:
                _log(f"    ⚠ {w}")
    except Exception as exc:
        _log(f"  数据富化失败（继续分析）: {exc}")

    # ── 1.6. 退赛过滤: 移除已标记退赛的马匹 ──
    try:
        scratched = filter_scratched(race)
        if scratched:
            _log(f"  退赛过滤: 移除 {len(scratched)} 匹 ({', '.join(scratched)})")
    except Exception as exc:
        _log(f"  退赛过滤失败: {exc}")

    # ── 2. 赔率 ──
    _log("  抓赔率...")
    odds = None
    try:
        odds = fetch_odds(race_date, course, race_no, source=odds_source)
    except Exception:
        try:
            odds = fetch_odds(race_date, course, race_no, source="auto")
        except Exception:
            odds = load_cached_odds(race_date, course, race_no)

    if odds.is_available:
        for horse in race.entries:
            if horse.horse_no in odds.win:
                horse.win_odds = odds.win[horse.horse_no]
            if horse.horse_no in odds.place:
                horse.place_odds = odds.place[horse.horse_no]
            # ── 初盘赔率 (用于落飞/起飞检测) ──
            if odds.baseline_win and horse.horse_no in odds.baseline_win:
                horse._baseline_odds = odds.baseline_win[horse.horse_no]
        _log(f"  赔率: {odds.source_status} ({len(odds.win)}匹马)")
    else:
        _log(f"  赔率: 无 ({odds.source_status})")

    # ── 3. 名家贴士 ──
    if fetch_tips:
        try:
            from .scrapers.tips_consensus import fetch_tips_consensus
            name_map = {e.horse_no: e.horse_name for e in race.entries}
            tips = fetch_tips_consensus(name_map)
            for hn in tips:
                for e in race.entries:
                    if e.horse_no == hn:
                        e._tips_bonus = 2
            if tips:
                _log(f"  名家贴士: {len(tips)}匹")
        except Exception:
            pass

    # ── 4. 分析 ──
    _log("  分析中...")
    analysis = analyze_race(race)

    # ── 5. 保存 ──
    save_result = None
    if save:
        from .storage import save_prediction
        scores = [
            {
                "horse_no": h.horse_no, "horse_name": h.horse_name,
                "win_score": h.win_score, "place_score": h.place_score,
                "value_score": h.value_score, "risk_score": h.risk_score,
                "positive_tags": h.positive_tags,
                "risk_tags": h.risk_tags,
                "short_reason": h.short_reason,
            }
            for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
        ]
        place_q_scores = [
            {
                "horse_no": h.horse_no, "horse_name": h.horse_name,
                "win_score": h.win_score, "profile": _horse_profile(h),
                "place_score": h.place_score,
            }
            for h in analysis.place_q_ranking[:4]
        ] if analysis.place_q_ranking else []

        # ── 位置Q 配对推荐 ──
        qp_pairs = []
        if analysis.qp_recommendation:
            banker = analysis.qp_recommendation.get("banker") or {}
            qp_pairs = [
                {
                    "horse_a": p.horse_a, "horse_b": p.horse_b,
                    "name_a": p.name_a, "name_b": p.name_b,
                    "qp_score": p.qp_score, "reason": p.reason,
                }
                for p in analysis.qp_recommendation.get("top_pairs", [])[:3]
            ]
            qp_banker = banker
        else:
            qp_banker = {}

        payload = {
            "race": {
                "race_date": race_date, "race_no": race_no,
                "venue": race.venue, "surface": race.surface,
                "distance": race.distance, "class_level": race.class_level,
                "going": race.going, "race_name": race.race_name or "",
                "entry_count": len(race.entries),
            },
            "analysis": {
                "scores": scores,
                "place_q_top3": place_q_scores[:3],
                "qp_recommendation": {
                    "banker": qp_banker,
                    "top_pairs": qp_pairs,
                },
                "missing_fields": analysis.missing_fields,
                "odds_provider": odds.provider_label,
                "odds_source_status": odds.source_status,
            },
        }
        save_result = save_prediction(payload)
        _log(f"  已保存: {save_result.get('filename', '?')}")

    return race, analysis, odds, save_result


def _race_context(race: Race) -> tuple[str, list[str]]:
    going_note = ""
    if race.going == "好至快地":
        going_note = "快地利好前速型马，后上马打折。"
    elif race.going in ("软地", "大烂地"):
        going_note = "场地偏软，后上马和气量型马受惠。"
    elif race.going in ("黏地", "好至黏地"):
        going_note = "场地偏黏，经验马优先。"

    if race.surface == "全天候泥地":
        return f"泥地赛，要优先看泥地经验、起步和前置能力。{going_note}".strip(), ["泥地经验", "前速", "同场同程", "起步"]
    if race.venue == "跑马地" and race.distance <= 1200:
        return f"跑马地短途，档位和转弯前取位非常关键。{going_note}".strip(), ["档位", "前置", "负磅", "早段速度"]
    if race.distance <= 1200:
        return f"短途赛，速度、档位和末段冲刺效率是重点。{going_note}".strip(), ["速度", "档位", "近况", "步速"]
    if race.distance >= 1600:
        return f"中长途赛，要看路程适性、步速和骑师留力判断。{going_note}".strip(), ["路程适性", "步速", "长力", "骑师判断"]
    return f"中距离赛事，形势和马匹本身适性都要兼顾。{going_note}".strip(), ["路程", "近况", "档位", "赔率值博"]


def _apply_pairwise(analyses, entries) -> None:
    """Apply pairwise comparison adjustments to win_scores in place.

    Head-to-head records, jockey/trainer rivalries, and odds momentum
    comparisons between adjacent horses in the ranking.
    """
    adjustments = pairwise_adjustment(analyses, entries)
    if not adjustments:
        return

    # Build lookup
    by_no = {a.horse_no: a for a in analyses}

    for horse_a, horse_b, adj in adjustments:
        # Split the adjustment: half to A, half to B (opposite sign)
        delta = adj / 2
        if horse_a in by_no:
            by_no[horse_a].win_score = _clamp_score(by_no[horse_a].win_score + delta)
        if horse_b in by_no:
            by_no[horse_b].win_score = _clamp_score(by_no[horse_b].win_score - delta)


def _clamp_score(s: float) -> float:
    return round(max(0.0, min(100.0, s)), 1)


def _missing_fields(race: Race) -> list[str]:
    missing = []
    if not any(horse.barrier_trials for horse in race.entries):
        missing.append("试闸资料")
    if not any(horse.trackwork for horse in race.entries):
        missing.append("晨操资料")
    if not any(horse.vet_record for horse in race.entries):
        missing.append("兽医报告")
    if not all(horse.win_odds is not None for horse in race.entries):
        missing.append("部分独赢赔率")
    if not all(horse.place_odds is not None for horse in race.entries):
        missing.append("部分位置赔率")
    return missing

