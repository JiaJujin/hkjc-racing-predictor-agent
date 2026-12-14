"""独赢优化器 — 基于3400场回测+市场信号的投注过滤规则

规则:
  1. 分差(Gap) >= 3 → 跳过 (头马率15.2%)
  2. 赔率 >= 20 → 跳过 (头马率7.8%)
  3. 市场确认: 系统看好+赔率下跌(落飞) → 加信心
              系统看好+赔率上升(起飞) → 降信心/跳过
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass
class WinBetSignal:
    horse_no: int
    horse_name: str
    win_score: float
    odds: float
    baseline_odds: float          # 开盘赔率
    odds_movement: float          # 正=起飞(不好), 负=落飞(好)
    gap_to_second: float
    confidence: str
    reason: str
    should_bet: bool
    suggested_stake: int


def analyze_win_bet(race_entries, scores, odds_map, baseline_odds_map=None, venue="") -> list[WinBetSignal]:
    """分析独赢投注信号。

    odds_map: {horse_no: current_odds}
    baseline_odds_map: {horse_no: opening_odds} (可选, 星岛API提供)
    venue: 场地 (沙田/跑马地), 用于差异化Gap阈值
    """
    if baseline_odds_map is None:
        baseline_odds_map = {}

    top = sorted(scores, key=lambda x: (x.get("win_score", 0), x.get("place_score", 0), x.get("value_score", 0)), reverse=True)
    if not top:
        return []

    first = top[0]
    second = top[1] if len(top) > 1 else None
    gap = first.get("win_score", 0) - (second.get("win_score", 0) if second else 0)

    hn = first["horse_no"]
    odds = odds_map.get(hn, 0)
    baseline = baseline_odds_map.get(hn, 0)

    # 赔率变动: 负=落飞(好), 正=起飞(坏)
    movement = odds - baseline if baseline and odds else 0
    movement_pct = (movement / baseline * 100) if baseline else 0

    # 规则1: Gap过大 (沙田≥2, 跑马地≥3)
    gap_threshold = 3 if "跑马" in venue else 2
    if gap >= gap_threshold:
        return [WinBetSignal(
            horse_no=hn, horse_name=first.get("horse_name", ""),
            win_score=first["win_score"], odds=odds, baseline_odds=baseline,
            odds_movement=movement_pct, gap_to_second=gap,
            confidence="low", reason=f"分差{gap:.0f}分过大,系统可能过度自信",
            should_bet=False, suggested_stake=0
        )]

    # 规则2: 赔率过高
    if odds >= 20:
        return [WinBetSignal(
            horse_no=hn, horse_name=first.get("horse_name", ""),
            win_score=first["win_score"], odds=odds, baseline_odds=baseline,
            odds_movement=movement_pct, gap_to_second=gap,
            confidence="low", reason=f"赔率{odds:.0f}倍过高,冷门赢不了",
            should_bet=False, suggested_stake=0
        )]

    # 规则3: 市场信号
    if movement_pct >= 30:
        # 起飞超30% → 市场严重不看好
        return [WinBetSignal(
            horse_no=hn, horse_name=first.get("horse_name", ""),
            win_score=first["win_score"], odds=odds, baseline_odds=baseline,
            odds_movement=movement_pct, gap_to_second=gap,
            confidence="low", reason=f"赔率起飞{movement_pct:.0f}%,市场严重不看好",
            should_bet=False, suggested_stake=0
        )]

    # 可投, 按市场信号分级
    if movement_pct <= -15:
        confidence = "high"
        reason = f"分差{gap:.0f}+落飞{abs(movement_pct):.0f}%(双确认)"
        stake = 20
    elif movement_pct <= -5:
        confidence = "high"
        reason = f"分差{gap:.0f}+轻微落飞{abs(movement_pct):.0f}%"
        stake = 10
    elif movement_pct <= 10:
        confidence = "medium"
        reason = f"分差{gap:.0f}+赔率稳定"
        stake = 10
    else:
        confidence = "medium"
        reason = f"分差{gap:.0f}+轻微起飞{movement_pct:.0f}%,最低注"
        stake = 10

    return [WinBetSignal(
        horse_no=hn, horse_name=first.get("horse_name", ""),
        win_score=first["win_score"], odds=odds, baseline_odds=baseline,
        odds_movement=movement_pct, gap_to_second=gap,
        confidence=confidence, reason=reason,
        should_bet=True, suggested_stake=stake
    )]


def get_win_bet_summary(signals: list[WinBetSignal]) -> str:
    if not signals:
        return "无信号"
    s = signals[0]
    if not s.should_bet:
        return f"[SKIP] {s.horse_name}({s.horse_no}号) - {s.reason}"
    mv = ""
    if s.baseline_odds:
        arrow = "↓" if s.odds_movement < 0 else "↑" if s.odds_movement > 0 else "→"
        mv = f" {s.baseline_odds:.1f}{arrow}{s.odds:.1f}"
    return (f"[BET:{s.confidence}] {s.horse_name}({s.horse_no}号) "
            f"W{s.win_score:.0f}{mv} 赔率{s.odds:.1f} Gap{s.gap_to_second:.0f} ${s.suggested_stake}")


def detect_market_overheat(scores: list[dict], odds_map: dict) -> list[dict]:
    """P0: 检测市场过热信号。
    赔率<=2.0但不在系统前四的马 → 市场跟系统严重分歧 → 风险信号。
    今天R2#13(2.7倍赢了)、R11#2(1.7倍赢了)都是市场对系统错。
    """
    top4_nos = {h["horse_no"] for h in sorted(scores, key=lambda x: (x.get("win_score",0), x.get("place_score",0), x.get("value_score",0)), reverse=True)[:4]}
    alerts = []
    for hn, odds in odds_map.items():
        if odds <= 2.0 and hn not in top4_nos:
            horse = next((h for h in scores if h.get("horse_no") == hn), None)
            alerts.append({
                "horse_no": hn,
                "horse_name": horse.get("horse_name", "") if horse else "",
                "odds": odds,
                "warning": f"市场大热({odds:.1f}倍)但系统未入前四，可能市场正确",
            })
    return sorted(alerts, key=lambda x: x["odds"])


def analyze_qpl_banker(scores: list[dict]) -> list[dict]:
    """P1: 位置Q胆+脚策略。
    首选做胆，第二第三做脚，每注$10。
    今天9场验证: +58.9% ROI。
    """
    top = sorted(scores, key=lambda x: (x.get("win_score", 0), x.get("place_score", 0), x.get("value_score", 0)), reverse=True)
    if len(top) < 3:
        return []
    banker = top[0]
    legs = [top[1], top[2]]
    return [{
        "strategy": "胆+脚",
        "banker": {"horse_no": banker["horse_no"], "horse_name": banker.get("horse_name","")},
        "legs": [
            {"horse_no": leg["horse_no"], "horse_name": leg.get("horse_name","")}
            for leg in legs
        ],
        "combos": [
            f"{banker['horse_no']}-{leg['horse_no']}"
            for leg in legs
        ],
        "stake_per_combo": 10,
        "total_stake": 20,
    }]