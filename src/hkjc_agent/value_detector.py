from __future__ import annotations

"""Value detector — find horses the market has mispriced.

Compares the scoring engine's "strength ranking" against the market's "odds ranking"
to surface horses that are undervalued (value bets) or overvalued (false favorites).

Skips detection when odds data is missing or insufficient (all value_scores nearly identical).
"""

from .models import HorseAnalysis

# Gap thresholds — tuned from real data
UNDERVALUED_GAP = 5       # score_rank ahead of value_rank by this many → undervalued
OVERVALUED_GAP = -5       # score_rank behind value_rank by this many → overvalued
STRONG_GAP = 8            # even stronger signal
VALUE_SPREAD_MIN = 6.0    # min spread between max and min value_score to enable detection


def detect_value(analyses: list[HorseAnalysis]) -> dict:
    """Detect mispriced horses by comparing score rank vs value rank.

    Returns a dict with:
      - undervalued: horses ranked higher by scoring than by market
      - overvalued:  horses ranked higher by market than by scoring
      - summary:     human-readable summary
      - active:      bool — whether odds data was sufficient to run detection
    """
    if not analyses:
        return _empty("无数据")

    scored = [h for h in analyses if h.win_score > 0]
    if not scored:
        return _empty("无评分数据")

    # Check if value_scores have enough spread (indicates real odds data)
    values = [h.value_score for h in scored]
    value_spread = max(values) - min(values) if values else 0
    if value_spread < VALUE_SPREAD_MIN:
        return _empty("赔率资料不足，值博检测不可用", active=False)

    # Rank by win_score (descending) — our "strength" ranking
    by_score = sorted(scored, key=lambda h: h.win_score, reverse=True)
    score_rank = {h.horse_no: i + 1 for i, h in enumerate(by_score)}

    # Rank by value_score (descending) — the "market-adjusted" ranking
    by_value = sorted(scored, key=lambda h: h.value_score, reverse=True)

    undervalued = []
    overvalued = []

    for h in scored:
        sr = score_rank.get(h.horse_no, 99)
        vr = next((i + 1 for i, hv in enumerate(by_value) if hv.horse_no == h.horse_no), 99)

        gap = sr - vr  # positive: scoring ranks higher than market → undervalued
                        # negative: market ranks higher than scoring → overvalued

        if gap >= STRONG_GAP:
            undervalued.append(_entry(h, sr, vr, gap, "strong_undervalued"))
        elif gap >= UNDERVALUED_GAP:
            undervalued.append(_entry(h, sr, vr, gap, "undervalued"))
        elif gap <= -STRONG_GAP:
            overvalued.append(_entry(h, sr, vr, gap, "strong_overvalued"))
        elif gap <= OVERVALUED_GAP:
            overvalued.append(_entry(h, sr, vr, gap, "overvalued"))

    # Tag-based overvalued: horses with "赔率偏热" tag that weren't caught by gap
    for h in scored:
        if "赔率偏热" in h.risk_tags and not any(o["horse_no"] == h.horse_no for o in overvalued):
            overvalued.append(_entry(h, score_rank.get(h.horse_no, 99),
                                     next((i + 1 for i, hv in enumerate(by_value) if hv.horse_no == h.horse_no), 99),
                                     -2, "odds_too_hot"))

    summary = _build_summary(undervalued, overvalued)
    return {
        "undervalued": sorted(undervalued, key=lambda x: -x["gap"]),
        "overvalued": sorted(overvalued, key=lambda x: x["gap"]),
        "summary": summary,
        "active": True,
    }


def _entry(h: HorseAnalysis, sr: int, vr: int, gap: int, signal: str) -> dict:
    return {
        "horse_no": h.horse_no,
        "horse_name": h.horse_name,
        "score_rank": sr,
        "value_rank": vr,
        "gap": gap,
        "win_score": h.win_score,
        "value_score": h.value_score,
        "signal": signal,
    }


def _empty(summary: str, active: bool = False) -> dict:
    return {"undervalued": [], "overvalued": [], "summary": summary, "active": active}


def _build_summary(undervalued: list[dict], overvalued: list[dict]) -> str:
    parts = []
    if undervalued:
        names = ", ".join(f"{h['horse_no']}号{h['horse_name']}" for h in undervalued[:3])
        parts.append(f"值博信号：{names} — 评分认为被市场低估")
    if overvalued:
        names = ", ".join(f"{h['horse_no']}号{h['horse_name']}" for h in overvalued[:3])
        parts.append(f"过热信号：{names} — 市场高估，赔率不值")
    if not parts:
        parts.append("评分与赔率基本一致，未发现明显值博或过热信号")
    return "。".join(parts)