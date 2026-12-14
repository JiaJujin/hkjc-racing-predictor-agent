"""Head-to-head lookup: horse-vs-horse and jockey/trainer-vs-jockey/trainer.

Data files built by build_head_to_head.py from Tianxi results CSVs.
"""

from __future__ import annotations

import json
from pathlib import Path

_H2H_CACHE: dict | None = None
_JT_H2H_CACHE: dict | None = None

H2H_PATH = Path("data/head_to_head.json")
JT_H2H_PATH = Path("data/jt_head_to_head.json")


def _load_h2h() -> dict:
    global _H2H_CACHE
    if _H2H_CACHE is None:
        try:
            _H2H_CACHE = json.loads(H2H_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _H2H_CACHE = {}
    return _H2H_CACHE


def _load_jt_h2h() -> dict:
    global _JT_H2H_CACHE
    if _JT_H2H_CACHE is None:
        try:
            _JT_H2H_CACHE = json.loads(JT_H2H_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _JT_H2H_CACHE = {}
    return _JT_H2H_CACHE


def lookup_h2h(code_a: str, code_b: str) -> float | None:
    """Return dominance (0.0-1.0) of code_a over code_b, or None if no record.

    Uses HKJC horse codes (e.g. 'J076', 'K054') as keys.

    > 0.5 means code_a historically beats code_b more often in same races.
    < 0.5 means code_b dominates.
    Returns None if less than 2 head-to-head meetings.
    """
    if code_a == code_b:
        return None
    data = _load_h2h()
    key = "|".join(sorted([code_a, code_b]))
    entry = data.get(key)
    if not entry or entry["races"] < 2:
        return None
    total = entry["a_wins"] + entry["b_wins"]
    if total < 2:
        return None
    if entry["a"] == code_a:
        return entry["a_dominance"]
    else:
        return round(1 - entry["a_dominance"], 3)


def lookup_jt_h2h(
    jockey_a: str, trainer_a: str,
    jockey_b: str, trainer_b: str,
) -> float | None:
    """Return dominance of JT combo A over JT combo B in same-race meetings.

    Returns None if < 3 meetings.
    """
    jt_a = f"{jockey_a}|{trainer_a}"
    jt_b = f"{jockey_b}|{trainer_b}"
    if jt_a == jt_b:
        return None
    data = _load_jt_h2h()
    key = "|".join(sorted([jt_a, jt_b]))
    entry = data.get(key)
    if not entry or entry["races"] < 3:
        return None
    total = entry["a_wins"] + entry["b_wins"]
    if total < 2:
        return None
    if entry["a"] == jt_a:
        return entry["a_dominance"]
    else:
        return round(1 - entry["a_dominance"], 3)


def pairwise_adjustment(
    horse_analyses: list,
    entries: list,
) -> list[tuple[int, int, float]]:
    """Compute pairwise adjustments for top-N pairs in a race.

    Returns list of (horse_no_a, horse_no_b, adjustment) where:
        +adj means horse_a gets a boost relative to horse_b
        -adj means horse_a gets a penalty relative to horse_b

    Applies to adjacent pairs in sorted order, and also to top-3.
    """
    from .models import HorseAnalysis, HorseEntry

    # Build lookup maps
    code_to_entry: dict[str, HorseEntry] = {}
    for e in entries:
        code = getattr(e, 'horse_code', None)
        if code:
            code_to_entry[code] = e
    analyses_by_no: dict[int, HorseAnalysis] = {a.horse_no: a for a in horse_analyses}

    # Sort by win_score
    sorted_a = sorted(horse_analyses, key=lambda x: x.win_score, reverse=True)

    adjustments: list[tuple[int, int, float]] = []

    # Only examine pairs where scores are close (gap < 8 points)
    for i in range(len(sorted_a)):
        for j in range(i + 1, min(i + 4, len(sorted_a))):  # look 3 ahead max
            a = sorted_a[i]
            b = sorted_a[j]
            gap = a.win_score - b.win_score
            if gap > 8:
                continue  # too far apart, not worth adjusting

            adj = 0.0

            # ── 1. Horse head-to-head (by horse_code) ──
            entry_a = analyses_by_no.get(a.horse_no)
            entry_b_entry = analyses_by_no.get(b.horse_no)
            if entry_a and entry_b_entry:
                code_a = None
                code_b = None
                for e in entries:
                    if e.horse_no == a.horse_no:
                        code_a = getattr(e, 'horse_code', None)
                    if e.horse_no == b.horse_no:
                        code_b = getattr(e, 'horse_code', None)
                if code_a and code_b:
                    dom = lookup_h2h(code_a, code_b)
                    if dom is not None:
                        if dom >= 0.65:
                            adj += 3.0
                        elif dom >= 0.55:
                            adj += 1.5
                        elif dom <= 0.35:
                            adj -= 3.0
                        elif dom <= 0.45:
                            adj -= 1.5

                # ── 2. JT head-to-head ──
                if entry_a and entry_b_entry:
                    ea = None; eb = None
                    for e in entries:
                        if e.horse_no == a.horse_no: ea = e
                        if e.horse_no == b.horse_no: eb = e
                    if ea and eb and ea.jockey and ea.trainer and eb.jockey and eb.trainer:
                        jt_dom = lookup_jt_h2h(
                            ea.jockey, ea.trainer,
                            eb.jockey, eb.trainer,
                        )
                        if jt_dom is not None:
                            if jt_dom >= 0.60:
                                adj += 2.0
                            elif jt_dom <= 0.40:
                                adj -= 2.0

            # ── 3. Odds momentum comparison ──
            ea = None; eb = None
            for e in entries:
                if e.horse_no == a.horse_no: ea = e
                if e.horse_no == b.horse_no: eb = e
            if ea and eb:
                odds_a = ea.win_odds
                odds_b = eb.win_odds
                base_a = getattr(ea, '_baseline_odds', 0) or 0
                base_b = getattr(eb, '_baseline_odds', 0) or 0

            if odds_a and odds_b and base_a > 0 and base_b > 0:
                mom_a = (odds_a - base_a) / base_a
                mom_b = (odds_b - base_b) / base_b
                mom_diff = mom_a - mom_b
                if mom_diff < -0.10:
                    adj += 2.0
                elif mom_diff > 0.10:
                    adj -= 2.0

            if abs(adj) >= 1.0:
                adjustments.append((a.horse_no, b.horse_no, round(adj, 1)))

    return adjustments