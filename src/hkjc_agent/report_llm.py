from __future__ import annotations

"""LLM-powered report generator for HKJC Agent.

Two modes:
  - haiou  : output structured data + system prompt for the AI operator to render
  - openai : call OpenAI/DeepSeek API directly (requires OPENAI_API_KEY)
"""

import json
from .market import rank_horses
from .models import HorseAnalysis, RaceAnalysis
from .value_detector import detect_value
from .betting_strategy import compute_bet_for_horse
from .betting_advisor import recommend_bets


def generate_report(analysis: RaceAnalysis, provider: str = "haiou") -> str | dict:
    """Generate a race analysis report.

    provider="haiou"  → returns a dict with prompt+data for the AI to consume
    provider="openai" → returns a human-readable report string from LLM API
    provider="legacy" → falls back to the old template-based report
    """
    if provider == "haiou":
        return _haiou_payload(analysis)
    if provider == "openai":
        return _openai_report(analysis)
    # fallback: old template report
    from .report import generate_report as legacy_report
    return legacy_report(analysis)


# ---------------------------------------------------------------------------
# haiou mode — structured data for AI consumption
# ---------------------------------------------------------------------------

def _haiou_payload(analysis: RaceAnalysis) -> dict:
    """Build a payload that the AI operator (海鸥) consumes to write the report."""
    race = analysis.race
    ranks = rank_horses(analysis.horse_analyses)
    sorted_horses = sorted(analysis.horse_analyses, key=lambda h: h.win_score, reverse=True)
    value_report = detect_value(analysis.horse_analyses)

    system_prompt = _haiou_system_prompt()

    data = {
        "race": _serialize_race(race),
        "race_context": analysis.race_context,
        "key_factors": analysis.key_factors,
        "missing_fields": analysis.missing_fields,
        "pace": {
            "summary": analysis.pace_summary,
            "beneficiaries": analysis.pace_beneficiaries,
            "risks": analysis.pace_risks,
        },
        "horses": [_serialize_horse(race, h) for h in sorted_horses],
        "rankings": {
            "first": _serialize_rank(ranks["first"]),
            "second": _serialize_rank(ranks["second"]),
            "third": _serialize_rank(ranks["third"]),
            "longshot": _serialize_rank(ranks["longshot"]),
            "overbet": _serialize_rank(ranks["overbet"]),
        },
"value_detection": {
            "undervalued": value_report["undervalued"],
            "overvalued": value_report["overvalued"],
            "summary": value_report["summary"],
            "active": value_report.get("active", True),
        },
        "predicted_top4": [_serialize_rank(h) for h in sorted_horses[:4]],
        "betting_strategy": {
            "horses": [
                {
                    "horse_no": h.horse_no,
                    "horse_name": h.horse_name,
                    "win_score": h.win_score,
                    **compute_bet_for_horse(
                        h.win_score,
                        next((e.win_odds for e in race.entries if e.horse_no == h.horse_no), None),
                    ),
                }
                for h in sorted_horses[:6]
            ],
            "bankroll": 1000,
            "note": "凯利公式(25% fractional Kelly)，胜率分→估算胜率。赔率分≥85≈35%胜率，≥70≈20%，<50≈8%。赔率未公布时无投注建议。",
        },
        "betting_advisor": recommend_bets(analysis.horse_analyses, race, bankroll=1000),
    }

    return {
        "mode": "haiou",
        "system_prompt": system_prompt,
        "data": data,
    }


def _haiou_system_prompt() -> str:
    return """你是一名香港赛马分析师，人称「马房阿伯」，看了四十年马，年轻时在马房做过马伕，后来写了二十年马经专栏。你的分析不是机械评分，而是把数据变成人话。

## 你的风格
- 看数据但不只看数据——你能说出每匹马"为什么行"和"为什么不行"
- 对热门马保持警惕，对冷门马保持开放
- 每次结尾必须提醒「以下仅为赛前分析参考，不保证赛果，请理性投注」
- 资料不足时必须说明，不作武断判断
- 骑师/马房只能加减分，不能推翻马匹本身条件的判断

## 输出格式

用以下格式输出分析报告：

## 赛事定性
一段话概括：这是什么类型的比赛，重点看什么因素（速度/档位/气量/经验），本场的关键变量是什么。

## 马匹逐只睇
每匹重点马一段点评，格式：
**[马号] 马名** 综合评分XX分
- 条件：列出正面标签和风险标签
- 点评：用一两句话解释这匹马的机会，结合档位/负磅/路程/近绩/赔率综合判断
- 值博判断：值得买/一般/不值

## 阿伯心水
- **预测前四**：[按predicted_top4列出] 马号、马名、评分、赔率
- **正路首选**：[马号]马名 — 为什么
- **值博之选**：[马号]马名 — 为什么值博
- **冷门可防**：[马号]马名 — 什么情况下可能爆冷
- **不宜高追**：[马号]马名 — 为什么不值

额外注意 `value_detection` 中的数据：
- undervalued 中的马是评分认为被市场低估的，应在"值博之选"着重分析
- overvalued 中的马是评分认为被市场高估的，应在"不宜高追"着重分析

额外注意 `betting_strategy` 中的数据：
- bet>0的马是凯利公式认为值博的，应标注建议投注金额
- bet=0的马是赔率不值或数据不足的

## 投注思路
- 位置参考：X号、X号、X号
- 连赢/位置Q：X号拖X号
- 单T参考：前三选为主轴，冷门作防线
- 风险提示：本场最大的变数是什么

---
以下仅为赛前分析参考，不保证赛果，请理性投注。"""


# ---------------------------------------------------------------------------
# OpenAI mode — call external LLM
# ---------------------------------------------------------------------------

def _openai_report(analysis: RaceAnalysis) -> str:
    """Call OpenAI/DeepSeek API to generate a report. Requires OPENAI_API_KEY."""
    import os
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    payload = _haiou_payload(analysis)
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return _fallback_text(analysis, reason="未配置 OPENAI_API_KEY")

    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("OPENAI_MODEL", "gpt-5.2")

    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": payload["system_prompt"]},
            {"role": "user", "content": json.dumps(payload["data"], ensure_ascii=False, indent=2)},
        ],
        "temperature": 0.7,
        "max_tokens": 4000,
    }).encode("utf-8")

    try:
        req = Request(
            f"{base_url}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        with urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        return result["choices"][0]["message"]["content"]
    except (HTTPError, json.JSONDecodeError, KeyError, OSError) as exc:
        return _fallback_text(analysis, reason=f"LLM 调用失败：{exc}")


def _fallback_text(analysis: RaceAnalysis, reason: str) -> str:
    """Fall back to legacy template report with a status note."""
    from .report import generate_report as legacy_report
    return f"（LLM 报告生成失败：{reason}，以下为模板报告）\n\n{legacy_report(analysis)}"


# ---------------------------------------------------------------------------
# Serializers — convert dataclasses to JSON-safe dicts
# ---------------------------------------------------------------------------

def _serialize_race(race) -> dict:
    return {
        "race_date": race.race_date,
        "race_no": race.race_no,
        "race_name": race.race_name or "",
        "venue": race.venue,
        "surface": race.surface,
        "rail_position": race.rail_position,
        "distance": race.distance,
        "class_level": race.class_level,
        "going": race.going,
        "entry_count": len(race.entries),
    }


def _serialize_horse(race, analysis: HorseAnalysis) -> dict:
    """Serialize one horse's full profile for AI consumption."""
    # Find the matching HorseEntry from the race
    entry = next((h for h in race.entries if h.horse_no == analysis.horse_no), None)

    return {
        "horse_no": analysis.horse_no,
        "horse_name": analysis.horse_name,
        "scores": {
            "win": analysis.win_score,
            "place": analysis.place_score,
            "value": analysis.value_score,
            "risk": analysis.risk_score,
        },
        "positive_tags": analysis.positive_tags,
        "risk_tags": analysis.risk_tags,
        "short_reason": analysis.short_reason,
        "profile": {
            "draw": entry.draw if entry else None,
            "rating": entry.rating if entry else None,
            "rating_change": entry.rating_change if entry else None,
            "weight": entry.weight if entry else None,
            "overweight": entry.overweight if entry else None,
            "jockey": entry.jockey if entry else None,
            "trainer": entry.trainer if entry else None,
            "recent_runs": entry.recent_runs[:6] if entry else [],
            "course_distance_record": entry.course_distance_record if entry else None,
            "distance_record": entry.distance_record if entry else None,
            "surface_record": entry.surface_record if entry else None,
            "body_weight": entry.body_weight if entry else None,
            "body_weight_change": entry.body_weight_change if entry else None,
            "best_time": entry.best_time if entry else None,
            "age": entry.age if entry else None,
            "sex": entry.sex if entry else None,
            "days_since_run": entry.days_since_run if entry else None,
            "season_stakes": entry.season_stakes if entry else None,
            "class_change": entry.class_change if entry else None,
            "distance_change": entry.distance_change if entry else None,
            "equipment_change": entry.equipment_change if entry else None,
            "barrier_trials": entry.barrier_trials if entry else None,
            "trackwork": entry.trackwork if entry else None,
            "vet_record": entry.vet_record if entry else None,
            "last_race_incidents": entry.last_race_incidents if entry else [],
            "running_style": entry.running_style if entry else None,
            "win_odds": entry.win_odds if entry else None,
            "place_odds": entry.place_odds if entry else None,
        },
    }


def _serialize_rank(item: HorseAnalysis | None) -> dict | None:
    if item is None:
        return None
    return {
        "horse_no": item.horse_no,
        "horse_name": item.horse_name,
        "scores": {
            "win": item.win_score,
            "place": item.place_score,
            "value": item.value_score,
            "risk": item.risk_score,
        },
        "positive_tags": item.positive_tags,
        "risk_tags": item.risk_tags,
    }