from __future__ import annotations

"""位置Q 配对评分器 — 从入位分+跑法互补+优势面多样性评估每对马匹的 QP 潜力。

核心思路: 位置Q吃的是"两匹都进前三"，不是单匹胜率。
两匹跑法互补的马（放头+留后）覆盖不同步速场景，不会互相拖累；
两匹同质（都是留后）则步速一变一起死。
"""

from dataclasses import dataclass, field

from .models import HorseAnalysis


# ── 跑法互补加分矩阵 ──
_STYLE_PAIR_BONUS: dict[tuple[str, str], float] = {
    ("放头", "留后"): 8.0,    # 最佳互补: 一领一追, 覆盖全场
    ("跟前", "中置"): 5.0,    # 中段互补
    ("放头", "跟前"): 3.0,    # 前段同盟
    ("中置", "留后"): 2.0,    # 后段同盟
    ("放头", "中置"): 1.0,    # 前后呼应
    ("跟前", "留后"): 1.0,    # 前后呼应
}

# ── 同质惩罚 (两匹跑法相同) ──
_SAME_STYLE_PENALTY: dict[str, float] = {
    "放头": -6.0,   # 两匹抢放互耗
    "留后": -6.0,   # 两匹都追, 步速慢就一起等死
    "跟前": -3.0,
    "中置": -3.0,
}

# ── 优势面多样性加分 ──
_PROFILE_DIVERSITY_BONUS = 4.0


@dataclass
class QpPair:
    """一对位置Q推荐。"""
    horse_a: int          # 马号
    horse_b: int          # 马号
    name_a: str
    name_b: str
    qp_score: float       # 配对评分 (越高越好)
    base_score: float     # 两匹平均 place_score
    style_bonus: float    # 跑法互补/同质惩罚
    profile_bonus: float  # 优势面多样性加分
    reason: str           # 一句话解释


def _running_style(analysis: HorseAnalysis, styles_map: dict[int, str]) -> str | None:
    return styles_map.get(analysis.horse_no)


def _profile(analysis: HorseAnalysis) -> str:
    """从标签推断马匹优势面。"""
    from .scoring import _horse_profile
    return _horse_profile(analysis)


def score_pairs(
    analyses: list[HorseAnalysis],
    styles_map: dict[int, str] | None = None,
    top_n: int = 6,
) -> list[QpPair]:
    """对 place_score 前 top_n 匹马做两两配对，返回按 qp_score 排序的推荐。

    Args:
        analyses: 全部马匹分析结果
        styles_map: {horse_no: running_style}，无则跑法互补不加分
        top_n: 只考虑 place_score 前 N 匹 (避免组合爆炸)

    Returns:
        按 qp_score 降序排列的 QpPair 列表
    """
    if styles_map is None:
        styles_map = {}

    # 按 place_score 排序，取前 top_n
    sorted_by_place = sorted(analyses, key=lambda a: a.place_score, reverse=True)
    candidates = sorted_by_place[:max(top_n, len(sorted_by_place))]

    name_map = {a.horse_no: a.horse_name for a in analyses}

    pairs: list[QpPair] = []
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            a, b = candidates[i], candidates[j]
            base = round((a.place_score + b.place_score) / 2, 1)

            # ── 跑法互补 ──
            style_a = _running_style(a, styles_map)
            style_b = _running_style(b, styles_map)
            style_bonus = 0.0
            style_reason = ""
            if style_a and style_b:
                key = tuple(sorted([style_a, style_b]))
                if key[0] == key[1]:
                    style_bonus = _SAME_STYLE_PENALTY.get(style_a, -3.0)
                    style_reason = f"同质({style_a})"
                elif key in _STYLE_PAIR_BONUS:
                    style_bonus = _STYLE_PAIR_BONUS[key]
                    style_reason = f"互补({key[0]}>-<{key[1]})"

            # ── 优势面多样性 ──
            prof_a = _profile(a)
            prof_b = _profile(b)
            profile_bonus = _PROFILE_DIVERSITY_BONUS if prof_a != prof_b else 0.0
            profile_reason = f"不同优势面({prof_a}+{prof_b})" if profile_bonus else "同优势面"

            qp_score = round(base + style_bonus + profile_bonus, 1)

            # 构建理由
            parts = [f"place均分{base}"]
            if style_reason:
                parts.append(f"{style_reason}{style_bonus:+.0f}")
            if profile_bonus:
                parts.append(f"{profile_reason}+{profile_bonus:.0f}")
            reason = "，".join(parts)

            pairs.append(QpPair(
                horse_a=a.horse_no, horse_b=b.horse_no,
                name_a=name_map.get(a.horse_no, "?"),
                name_b=name_map.get(b.horse_no, "?"),
                qp_score=qp_score,
                base_score=base,
                style_bonus=style_bonus,
                profile_bonus=profile_bonus,
                reason=reason,
            ))

    pairs.sort(key=lambda p: p.qp_score, reverse=True)
    return pairs


def recommend_qp(
    analyses: list[HorseAnalysis],
    styles_map: dict[int, str] | None = None,
) -> dict:
    """生成位置Q推荐报告。

    Returns:
        {
            "banker": {horse_no, horse_name, place_score},     # 首选胆
            "second_banker": {horse_no, horse_name, place_score},  # 次选胆
            "top_pairs": [QpPair, ...],   # 推荐 QP 组合 (top 5)
            "all_pairs": [QpPair, ...],   # 全部组合 (调试用)
        }
    """
    sorted_by_place = sorted(analyses, key=lambda a: a.place_score, reverse=True)

    banker = sorted_by_place[0] if sorted_by_place else None
    second = sorted_by_place[1] if len(sorted_by_place) > 1 else None

    all_pairs = score_pairs(analyses, styles_map=styles_map, top_n=8)

    return {
        "banker": {
            "horse_no": banker.horse_no, "horse_name": banker.horse_name,
            "place_score": banker.place_score,
        } if banker else None,
        "second_banker": {
            "horse_no": second.horse_no, "horse_name": second.horse_name,
            "place_score": second.place_score,
        } if second else None,
        "top_pairs": all_pairs[:5],
        "all_pairs": all_pairs,
    }