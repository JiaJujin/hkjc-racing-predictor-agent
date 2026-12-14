from __future__ import annotations

"""Betting advisor — comprehensive wagering recommendations.

For a given race analysis, recommends:
  - Which bet types to play (WIN, PLACE, Q, QP, T, TT)
  - How much to bet per type (bankroll allocation)
  - Specific horse combinations for exotic bets
"""

from .models import HorseAnalysis, Race
from .betting_strategy import kelly_fraction, win_score_to_probability, place_score_to_probability


def recommend_bets(
    analyses: list[HorseAnalysis],
    race: Race,
    bankroll: float = 1000.0,
) -> dict:
    """Generate full betting recommendations for a race.

    Returns a dict with recommendations per bet type, total exposure, and summary.
    """
    sorted_h = sorted(analyses, key=lambda h: -h.win_score)
    top = sorted_h[:6]

    # Build odds lookup
    odds_map: dict[int, tuple[float | None, float | None]] = {}
    for entry in race.entries:
        odds_map[entry.horse_no] = (entry.win_odds, entry.place_odds)

    # ── 1. WIN bets (Kelly per horse) ──
    win_bets = []
    for h in top:
        wo = odds_map.get(h.horse_no, (None, None))[0]
        if wo is None:
            continue
        wp = win_score_to_probability(h.win_score)
        f = kelly_fraction(wp, wo, fractional=0.25)
        if f > 0.005:
            win_bets.append({
                "horse_no": h.horse_no,
                "horse_name": h.horse_name,
                "odds": wo,
                "est_win_pct": round(wp * 100, 1),
                "kelly_pct": round(f * 100, 1),
                "bet": round(f * bankroll),
            })

# ── 2. PLACE bets ──
    place_bets = []
    for h in top:
        _, po = odds_map.get(h.horse_no, (None, None))
        if po is None:
            continue
        pp = place_score_to_probability(h.place_score)
        f = kelly_fraction(pp, po, fractional=0.35)
        if f > 0.002:  # more generous for place (smaller odds)
            place_bets.append({
                "horse_no": h.horse_no,
                "horse_name": h.horse_name,
                "odds": po,
                "est_place_pct": round(pp * 100, 1),
                "kelly_pct": round(f * 100, 1),
                "bet": round(f * bankroll),
            })

    # ── 3. Quinella Place (位置Q) ──
    # Pick 2 horses both expected to finish top 3
    qp_top = [h for h in top if place_score_to_probability(h.place_score) > 0.2][:5]
    qp_combos = []
    for i in range(len(qp_top)):
        for j in range(i + 1, len(qp_top)):
            p1 = place_score_to_probability(qp_top[i].place_score)
            p2 = place_score_to_probability(qp_top[j].place_score)
            joint_p = p1 * p2 * 1.5  # +50% synergy boost (horses that both do well tend to)
            bet = round(joint_p * 0.01 * bankroll)  # 1% bankroll base
            if bet >= 5:
                qp_combos.append({
                    "horses": [qp_top[i].horse_no, qp_top[j].horse_no],
                    "names": [qp_top[i].horse_name, qp_top[j].horse_name],
                    "est_pct": round(joint_p * 100, 1),
                    "bet": bet,
                })

    # ── 4. Tierce / Single T (单T) ──
    # Pick 3 horses to finish top 3 in any order
    t_top3 = sorted_h[:3]
    t_p = 1.0
    for h in t_top3:
        t_p *= place_score_to_probability(h.place_score)
    t_p *= 2.0  # any-order multiplier
    t_bet = round(t_p * 0.005 * bankroll)
    tierce = {
        "horses": [h.horse_no for h in t_top3],
        "names": [h.horse_name for h in t_top3],
        "est_pct": round(t_p * 100, 1),
        "bet": max(5, t_bet),
    }  # always generate, minimum $5

    # ── 5. Triple Trio (三重彩) ──
    # Box top 4 (24 combinations for exact order)
    tt_top4 = sorted_h[:4]
    tt_p = 1.0
    for h in tt_top4:
        tt_p *= place_score_to_probability(h.place_score)
    tt_p *= 0.5  # exact order is much harder
    tt_bet = round(tt_p * 0.002 * bankroll)
    tripetrio = {
        "horses": [h.horse_no for h in tt_top4],
        "names": [h.horse_name for h in tt_top4],
        "combos": 24,
        "est_pct": round(tt_p * 100, 1),
        "bet_per_combo": max(2, tt_bet // 24) if tt_bet >= 24 else 2,
        "total_bet": max(2, tt_bet // 24) * 24 if tt_bet >= 24 else 48,
    }  # always generate, minimum $2/combo ($48 total)

    # ── Allocation ──
    total_win = sum(b["bet"] for b in win_bets)
    total_place = sum(b["bet"] for b in place_bets)
    total_qp = sum(c["bet"] for c in qp_combos)
    total_t = tierce["bet"] if tierce else 0
    total_tt = tripetrio["total_bet"] if tripetrio else 0
    total = total_win + total_place + total_qp + total_t + total_tt

    # ── Summary ──
    lines = []
    if win_bets:
        names = ", ".join(f'#{b["horse_no"]}({b["bet"]})' for b in win_bets[:3])
        lines.append(f"独赢: {names}")
    if place_bets:
        names = ", ".join(f'#{b["horse_no"]}({b["bet"]})' for b in place_bets[:3])
        lines.append(f"位置: {names}")
    if qp_combos:
        names = ", ".join(f'{c["horses"][0]}-{c["horses"][1]}({c["bet"]})' for c in qp_combos[:3])
        lines.append(f"位置Q: {names}")
    if tierce and tierce["bet"] >= 5:
        lines.append(f"单T: {'-'.join(str(h) for h in tierce['horses'])} (${tierce['bet']})")
    if tripetrio:
        lines.append(f"三重彩: 前四互串{tt_top4} (${tripetrio['total_bet']})")
    if not lines:
        lines.append("赔率不足，不建议投注")

    return {
        "win_bets": sorted(win_bets, key=lambda x: -x["bet"]),
        "place_bets": sorted(place_bets, key=lambda x: -x["bet"]),
        "qp_combos": qp_combos,
        "tierce": tierce,
        "triple_trio": tripetrio,
        "allocation": {
            "win": total_win,
            "place": total_place,
            "qp": total_qp,
            "tierce": total_t,
            "triple_trio": total_tt,
            "total": total,
        },
        "bankroll": bankroll,
        "summary": "。".join(lines),
        "has_odds": len(win_bets) > 0 or len(place_bets) > 0,
    }