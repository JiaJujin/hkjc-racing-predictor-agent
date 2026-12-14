from __future__ import annotations

"""Betting strategy — Kelly criterion + combination optimization.

Pure algorithm, no server needed. Takes the scoring output and calculates:
  - Optimal bet size (Kelly criterion)
  - Value threshold (should you bet at all?)
  - Combination suggestions (quinella, quinella place, tierce)
"""

from .models import HorseAnalysis


def kelly_fraction(win_probability: float, odds: float, fractional: float = 0.25) -> float:
    """Kelly criterion: optimal fraction of bankroll to bet.

    f* = (p * b - q) / b  where b = odds - 1, q = 1 - p

    Args:
        win_probability: estimated win probability (0.0 - 1.0)
        odds: decimal odds (e.g. 5.0 means 4-to-1)
        fractional: use fractional Kelly (default 0.25 = quarter Kelly, conservative)

    Returns:
        Fraction of bankroll to bet (0.0 = no bet)
    """
    if odds <= 1.0 or win_probability <= 0:
        return 0.0

    b = odds - 1.0  # net odds
    q = 1.0 - win_probability
    f = (win_probability * b - q) / b

    if f <= 0:
        return 0.0

    return f * fractional


def win_score_to_probability(win_score: float) -> float:
    """Convert win_score (0-100) to estimated win probability.

    Calibrated roughly: win_score 85 → ~28% win probability.
    This is conservative — in horse racing, even the best horse rarely exceeds 35%.
    """
    if win_score >= 90:
        return 0.35
    if win_score >= 80:
        return 0.28
    if win_score >= 70:
        return 0.20
    if win_score >= 60:
        return 0.14
    if win_score >= 50:
        return 0.08
    return 0.04


def place_score_to_probability(place_score: float) -> float:
    """Convert place_score to estimated top-3 probability."""
    if place_score >= 80:
        return 0.70
    if place_score >= 70:
        return 0.55
    if place_score >= 60:
        return 0.40
    if place_score >= 50:
        return 0.25
    return 0.12


def bet_recommendation(analysis: HorseAnalysis, bankroll: float = 1000.0) -> dict:
    """Generate betting recommendation for a single horse.

    Returns:
        dict with: action ("bet_win", "bet_place", "skip"), bet_amount, reason
    """
    win_p = win_score_to_probability(analysis.win_score)
    place_p = place_score_to_probability(analysis.place_score)

    # Check if we have odds data
    odds = _get_odds_from_analysis(analysis)

    result = {
        "horse_no": analysis.horse_no,
        "horse_name": analysis.horse_name,
        "win_score": analysis.win_score,
        "place_score": analysis.place_score,
        "value_score": analysis.value_score,
        "estimated_win_pct": round(win_p * 100, 1),
        "estimated_place_pct": round(place_p * 100, 1),
        "win_bet": 0.0,
        "place_bet": 0.0,
        "action": "skip",
        "reason": "",
    }

    if odds is None:
        result["reason"] = "无赔率数据，无法计算投注"
        return result

    # Win bet
    win_f = kelly_fraction(win_p, odds)
    if win_f > 0.01:  # at least 1% of bankroll
        result["win_bet"] = round(win_f * bankroll)
        result["action"] = "bet_win"
        result["reason"] = f"胜率{win_p:.0%} vs 赔率{odds:.1f}倍，凯利建议{win_f:.1%}本金"
    elif win_f > 0:
        result["action"] = "small_bet"
        result["win_bet"] = round(win_f * bankroll)
        result["reason"] = f"值博空间有限，小额{win_f:.1%}本金"
    else:
        result["reason"] = f"胜率{win_p:.0%} vs 赔率{odds:.1f}倍，不值博"

    return result


def race_betting_plan(analyses: list[HorseAnalysis], bankroll: float = 1000.0) -> dict:
    """Generate a complete betting plan for a race.

    Returns:
        dict with: recommendations (per horse), total_exposure, summary
    """
    recommendations = []
    total_win = 0.0

    for analysis in sorted(analyses, key=lambda h: -h.win_score):
        rec = bet_recommendation(analysis, bankroll)
        recommendations.append(rec)
        total_win += rec["win_bet"]

    # Adjust if total exceeds bankroll
    if total_win > bankroll * 0.3 and total_win > 0:
        scale = (bankroll * 0.3) / total_win
        for rec in recommendations:
            rec["win_bet"] = round(rec["win_bet"] * scale)

    # Summary
    bets = [r for r in recommendations if r["action"] in ("bet_win", "small_bet")]
    summary_parts = []
    if bets:
        names = ", ".join(f'{r["horse_no"]}号({r["win_bet"]})' for r in bets)
        total = sum(r["win_bet"] for r in bets)
        summary_parts.append(f"建议独赢投注: {names} 合计{total}")
    else:
        summary_parts.append("本场未发现明确值博机会，建议观望")

    # Combination suggestions
    top3 = sorted(analyses, key=lambda h: -h.win_score)[:3]
    combo = [h for h in top3 if win_score_to_probability(h.win_score) > 0.1]
    if len(combo) >= 2:
        names_combo = "、".join(f"{h.horse_no}号" for h in combo)
        summary_parts.append(f"位置Q参考: {names_combo}")

    return {
        "recommendations": recommendations,
        "total_exposure": round(sum(r["win_bet"] for r in recommendations)),
        "bankroll": bankroll,
        "summary": "。".join(summary_parts),
    }


def _get_odds_from_analysis(analysis: HorseAnalysis) -> float | None:
    """Odds aren't stored directly in HorseAnalysis.
    They're available in the HorseEntry that was used to create it.
    This is a best-effort extraction from positive/risk tags."""
    # This function is a placeholder — the actual odds come from HorseEntry,
    # which is passed separately in the report_llm pipeline.
    # We handle odds at the report generation level.
    return None


def compute_bet_for_horse(win_score: float, win_odds: float | None, bankroll: float = 1000.0) -> dict:
    """Direct bet computation given win_score and odds. Call this from report_llm."""
    if win_odds is None:
        return {"bet": 0, "pct": 0, "reason": "无赔率"}
    win_p = win_score_to_probability(win_score)
    k = kelly_fraction(win_p, win_odds)
    return {
        "bet": round(k * bankroll),
        "pct": round(k * 100, 1),
        "win_pct": round(win_p * 100, 1),
        "reason": "值博" if k > 0.01 else "观望" if k > 0 else "不值",
    }