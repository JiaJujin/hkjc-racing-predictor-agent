from __future__ import annotations

"""赔率价值模块 — 比较模型胜率与市场隐含概率，评定值博空间。

核心概念：
- 隐含概率：p_implied = 1 / odds
- 公平概率（去水后）：p_fair = p_implied / overround
- 模型概率：从 win_score 估算（betting_strategy.win_score_to_probability）
- 值博差 = 模型概率 - 公平概率
- 按差值分类：最稳阵 / 最值博 / 过热马 / 冷门可防 / 普通
"""

from dataclasses import dataclass
from .models import HorseEntry, HorseAnalysis


# ── 香港赛马典型抽水率（overround），因彩池而异 ──
# WIN pool overround ≈ 17.5%; empirically ~1.175
HKJC_WIN_OVERROUND = 1.175


@dataclass
class MarketAnalysis:
    """单匹马的市场价值评估。"""
    horse_no: int
    horse_name: str
    win_odds: float | None
    implied_prob: float          # 隐含胜率 (来自赔率)
    fair_prob: float             # 公平胜率 (去水后)
    model_prob: float            # 模型胜率
    value_gap: float             # 模型 - 公平, 正数=值博
    category: str                # 最稳阵 / 最值博 / 过热马 / 冷门可防 / 普通
    adjustment: float            # -10 ~ +10, 喂给评分引擎
    tags: list[str]


def compute_market_adjustment(
    horse: HorseEntry,
    win_score: float,
    all_horses: list[HorseEntry] | None = None,
) -> MarketAnalysis:
    """计算单匹马的市场价值调整。

    Args:
        horse: 马匹条目（含 win_odds）
        win_score: 该马的 win_score (0-100)
        all_horses: 全场马匹列表（用于计算实际 overround）

    Returns:
        MarketAnalysis: 市场价值评估
    """
    model_prob = win_score_to_probability(win_score)
    tags: list[str] = []

    if horse.win_odds is None or horse.win_odds <= 1.0:
        return MarketAnalysis(
            horse_no=horse.horse_no,
            horse_name=horse.horse_name,
            win_odds=horse.win_odds,
            implied_prob=0.0,
            fair_prob=0.0,
            model_prob=model_prob,
            value_gap=0.0,
            category="无赔率",
            adjustment=0.0,
            tags=["缺独赢赔率"],
        )

    odds = horse.win_odds

    # 隐含概率
    implied_prob = 1.0 / odds

    # 公平概率：去水
    overround = _estimate_overround(all_horses) if all_horses else HKJC_WIN_OVERROUND
    fair_prob = implied_prob / overround

    # 值博差
    value_gap = model_prob - fair_prob

    # ── 分类 ──
    category, adjustment, cat_tags = _classify(odds, model_prob, fair_prob, value_gap)
    tags.extend(cat_tags)

    # ── 落飞检测 ──
    baseline = getattr(horse, '_baseline_odds', 0) or 0
    if baseline > 0 and odds > 0:
        drop = (baseline - odds) / baseline
        if drop >= 0.15:
            adjustment += 2.0
            tags.append("市场确认")

    adjustment = round(max(-10.0, min(10.0, adjustment)), 1)

    return MarketAnalysis(
        horse_no=horse.horse_no,
        horse_name=horse.horse_name,
        win_odds=odds,
        implied_prob=round(implied_prob, 4),
        fair_prob=round(fair_prob, 4),
        model_prob=round(model_prob, 4),
        value_gap=round(value_gap, 4),
        category=category,
        adjustment=adjustment,
        tags=tags,
    )


def _classify(
    odds: float,
    model_prob: float,
    fair_prob: float,
    value_gap: float,
) -> tuple[str, float, list[str]]:
    """按赔率 + 模型概率 + 值博差分类。

    Returns:
        (category, adjustment, tags)
    """
    # ── 大热门 ──
    if odds <= 2.5:
        if value_gap > 0.03:
            # 模型比市场更看好 → 确认热门有理
            return ("最稳阵", +6.0, ["赔率偏热但有根据"])
        elif value_gap > -0.02:
            return ("最稳阵", +2.0, ["赔率偏热"])
        else:
            return ("过热马", -6.0, ["赔率过热"])

    # ── 热门区 (2.5~4.0) ──
    if odds <= 4.0:
        if value_gap > 0.04:
            return ("最稳阵", +5.0, ["赔率合理"])
        elif value_gap > -0.03:
            return ("最值博", +3.0, ["赔率仍有空间"])
        else:
            return ("过热马", -4.0, ["赔率略热"])

    # ── 中间区 (4.0~10.0) ──
    if odds <= 10.0:
        if value_gap > 0.05:
            return ("最值博", +8.0, ["值博空间大"])
        elif value_gap > 0.02:
            return ("最值博", +5.0, ["赔率仍有空间"])
        elif value_gap > -0.03:
            return ("普通", +1.0, ["赔率合理"])
        else:
            return ("普通", -2.0, ["赔率略贵"])

    # ── 半冷区 (10.0~18.0) ──
    if odds <= 18.0:
        if value_gap > 0.04:
            return ("冷门可防", +7.0, ["冷门值博"])
        elif value_gap > 0.01:
            return ("冷门可防", +4.0, ["冷门值博观察"])
        else:
            return ("普通", 0.0, [])

    # ── 大冷门 (>18.0) ──
    if value_gap > 0.06:
        return ("冷门可防", +9.0, ["大冷有据"])
    elif value_gap > 0.015:
        return ("冷门可防", +5.0, ["冷门值博观察"])
    else:
        return ("普通", 0.0, ["赔率过冷"])


def _estimate_overround(horses: list[HorseEntry]) -> float:
    """据全场独赢赔率估算 overround。"""
    total_implied = 0.0
    count = 0
    for h in horses:
        if h.win_odds and h.win_odds > 1.0:
            total_implied += 1.0 / h.win_odds
            count += 1
    if count < 4 or total_implied <= 0:
        return HKJC_WIN_OVERROUND
    # 正常 overround 1.15~1.22; clamp 防止极端值
    return max(1.10, min(1.25, total_implied))


def win_score_to_probability(win_score: float) -> float:
    """win_score → 模型胜率。校准后保守估。"""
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
    if win_score >= 40:
        return 0.05
    return 0.03


# ── 保留旧接口 ──

def rank_horses(analyses: list[HorseAnalysis]) -> dict[str, HorseAnalysis | None]:
    """对分析结果排序，输出首选/次选/三选/四选/冷门/过热。"""
    if not analyses:
        return {
            "first": None, "second": None, "third": None, "fourth": None,
            "longshot": None, "overbet": None,
        }

    by_win = sorted(analyses, key=lambda item: (item.win_score, item.place_score, item.value_score), reverse=True)
    by_value = sorted(analyses, key=lambda item: item.value_score, reverse=True)
    top_four_ids = {item.horse_no for item in by_win[:4]}
    longshot_candidates = [
        item
        for item in by_value
        if item.horse_no not in top_four_ids
        and _has_longshot_case(item)
    ]
    overbet_candidates = [
        item for item in analyses if "赔率偏热" in item.risk_tags and item.value_score < 45
    ]

    return {
        "first": by_win[0],
        "second": by_win[1] if len(by_win) > 1 else None,
        "third": by_win[2] if len(by_win) > 2 else None,
        "fourth": by_win[3] if len(by_win) > 3 else None,
        "longshot": longshot_candidates[0] if longshot_candidates else by_value[0] if by_value else None,
        "overbet": overbet_candidates[0] if overbet_candidates else None,
    }


def _has_longshot_case(item: HorseAnalysis) -> bool:
    support_tags = {
        "同场同程有根据",
        "回师合适路程",
        "降班反弹",
        "上仗有可原谅因素",
        "试闸支持",
        "晨操有支持",
        "档位配合跑法",
    }
    has_support = any(tag in support_tags for tag in item.positive_tags)
    too_many_core_risks = sum(
        tag in {"路程疑问", "升班压力", "有兽医或伤患记录", "近绩未算硬净"}
        for tag in item.risk_tags
    ) >= 2
    return has_support and item.value_score >= 50 and not too_many_core_risks