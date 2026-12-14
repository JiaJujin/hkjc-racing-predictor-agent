from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .scrapers.ai_odds import _config_value, _http_error_detail, _openai_endpoint

# ── 海鸥模式: 通过 CHAT_PROVIDER=haiou 环境变量启用 ──
_HAIOU_ACTIVE = (
    _config_value("CHAT_PROVIDER", "auto") == "haiou"
    or _config_value("OPENAI_ODDS_MODEL", "") == "haiou"
)

SYSTEM_RULES = (
    "你是香港赛马分析副驾驶。只能基于系统提供的当前赛事、评分、赔率、报告和复盘统计回答。"
    "不要凭空改排名，不要自己猜马。资料不足时明确说明。"
    "涉及投注时只给赛前分析参考，并必须提醒不保证赛果、理性投注。"
    "先判断用户意图：前四排序、首选解释、赔率值博、投注建议、冷门防守、热门风险、复盘追问。"
    "回答必须紧扣系统排名和标签，区分“最稳阵”和“最值博”。"
)


def answer_chat(message: str, context: dict) -> dict[str, object]:
    message = (message or "").strip()
    if not message:
        return {"answer": "请先输入想问的问题。", "provider": "local"}

    # ── 海鸥模式: 返回结构化数据供海鸥AI渲染 ──
    if _HAIOU_ACTIVE:
        return _haiou_chat_response(message, context)

    fallback = _local_answer(message, context)
    api_key = _config_value("OPENAI_API_KEY")
    if not api_key:
        return {"answer": fallback, "provider": "local", "source_status": "未配置 API Key，已使用本地回答"}

    try:
        return {
            "answer": _call_chat_model(api_key, message, context),
            "provider": "llm",
            "source_status": "LLM 已基于系统分析回答",
        }
    except HTTPError as exc:
        return {
            "answer": fallback,
            "provider": "local",
            "source_status": f"LLM 调用失败：HTTP {exc.code}{_http_error_detail(exc)}，已使用本地回答",
        }
    except (URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        return {
            "answer": fallback,
            "provider": "local",
            "source_status": f"LLM 调用失败：{exc.__class__.__name__}，已使用本地回答",
        }


def _haiou_chat_response(message: str, context: dict) -> dict[str, object]:
    """构建海鸥模式的结构化响应。
    返回完整的结构化数据供海鸥AI消费并生成暴躁风格的赛马分析。"""

    intent = _detect_intent(message)
    ctx = _compact_context(context)
    analysis = context.get("analysis") or {}
    scores = sorted(analysis.get("scores") or [], key=lambda item: item.get("win_score", 0), reverse=True)
    top = scores[:4]
    entries = ctx.get("odds") or {}

    odds_snapshot = {}
    for hn_str, info in entries.items():
        try:
            hn = int(hn_str)
        except (ValueError, TypeError):
            continue
        odds_snapshot[hn] = {
            "horse_name": info.get("horse_name", f"马{hn}"),
            "win_odds": info.get("win_odds"),
            "place_odds": info.get("place_odds"),
        }

    structured = {
        "mode": "haiou_chat",
        "question": message,
        "intent": intent,
        "race": ctx.get("race") or {},
        "top_scores": top,
        "odds": odds_snapshot,
        "review_stats": ctx.get("review_stats") or {},
        "report_excerpt": ctx.get("report_excerpt", "")[:3000],
        "system_instruction": (
            "你是海鸥，一个暴躁但专业的香港赛马分析师。"
            "用脏话风格（操、他妈、老子、废物）但分析要专业到位。"
            "回答紧扣系统数据，不编造排名。"
            "涉及投注必须提醒「以下仅为赛前分析参考，不保证赛果，请理性投注」。"
            "回答格式先结论后解释，别罗嗦。"
        ),
    }

    return {
        "answer": json.dumps(structured, ensure_ascii=False),
        "provider": "haiou",
        "source_status": "海鸥模式: 结构化数据已就绪",
        "data": structured,
    }


def get_context_for_haiou(message: str, context: dict) -> dict:
    """获取供海鸥消费的完整上下文(不含answer包装)。"""
    result = _haiou_chat_response(message, context)
    return result.get("data", {})


def _call_chat_model(api_key: str, message: str, context: dict) -> str:
    model = _config_value("OPENAI_ODDS_MODEL", "gpt-5.2")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_RULES},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "question": message,
                        "intent": _detect_intent(message),
                        "context": _compact_context(context),
                        "chat_history": (context.get("chat_history") or [])[-8:],
                        "answer_style": (
                            "用中文，像懂香港赛马的分析师；直接回答，不要长篇铺垫。"
                            "如果涉及投注，给保守/平衡/进取三档，并加理性投注提示。"
                        ),
                    },
                    ensure_ascii=False,
                ),
            },
        ],
    }
    request = Request(
        _openai_endpoint("chat/completions"),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    with urlopen(request, timeout=45) as response:
        data = json.loads(response.read().decode("utf-8"))
    answer = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if not answer.strip():
        raise ValueError("empty chat response")
    return answer.strip()


def _compact_context(context: dict) -> dict:
    race = context.get("race") or {}
    analysis = context.get("analysis") or {}
    scores = sorted(analysis.get("scores") or [], key=lambda item: item.get("win_score", 0), reverse=True)
    entries = race.get("entries") or []
    odds = {
        str(item.get("horse_no")): {
            "horse_name": item.get("horse_name"),
            "win_odds": item.get("win_odds"),
            "place_odds": item.get("place_odds"),
        }
        for item in entries
        if item.get("horse_no") is not None
    }
    return {
        "race": {
            "race_date": race.get("race_date"),
            "race_no": race.get("race_no"),
            "venue": race.get("venue"),
            "surface": race.get("surface"),
            "rail_position": race.get("rail_position"),
            "distance": race.get("distance"),
            "class_level": race.get("class_level"),
            "race_name": race.get("race_name"),
            "odds_status": race.get("odds_status"),
        },
        "top_scores": scores[:8],
        "odds": odds,
        "missing_fields": analysis.get("missing_fields") or [],
        "report_excerpt": str(analysis.get("report") or "")[:5000],
        "review_stats": context.get("review_stats") or {},
    }


def _local_answer(message: str, context: dict) -> str:
    analysis = context.get("analysis") or {}
    race = context.get("race") or {}
    scores = sorted(analysis.get("scores") or [], key=lambda item: item.get("win_score", 0), reverse=True)
    top = scores[:4]
    if not top:
        return "当前还没有分析结果。请先选择场次并点击“一键分析当前场”。"

    lines = _race_header(race, top)
    intent = _detect_intent(message)
    if intent == "betting":
        lines.extend(_betting_lines(top, scores))
    elif intent == "odds":
        lines.extend(_odds_lines(race, scores))
    elif intent == "longshot":
        lines.extend(_longshot_lines(scores, top))
    elif intent == "top4":
        lines.extend(_top4_lines(top))
    elif intent == "hot_risk":
        lines.extend(_hot_risk_lines(scores))
    elif intent == "review":
        lines.extend(_review_lines(context))
    else:
        lines.extend(_explain_top_lines(top[0], race))
    return "\n".join(lines)


def _detect_intent(message: str) -> str:
    text = (message or "").lower()
    if any(word in message for word in ["投注", "位置Q", "单T", "三重彩", "连赢", "怎么投", "怎么买"]) or "bet" in text:
        return "betting"
    if any(word in message for word in ["赔率", "热门", "值博", "落飞", "过热", "冷飞"]):
        return "odds"
    if any(word in message for word in ["冷门", "爆冷", "防守", "拖脚"]):
        return "longshot"
    if any(word in message for word in ["前四", "四名", "排名", "排序", "top4"]):
        return "top4"
    if any(word in message for word in ["不宜", "追捧", "风险", "名气", "大热"]):
        return "hot_risk"
    if any(word in message for word in ["复盘", "错", "命中", "赛果", "学习"]):
        return "review"
    return "explain"


def _race_header(race: dict, top: list[dict]) -> list[str]:
    return [
        f"当前场次：{race.get('race_date', '-')} 第{race.get('race_no', '-')}场 {race.get('race_name', '')}",
        "系统前四：" + "、".join(_horse_name(item) for item in top),
    ]


def _horse_name(item: dict) -> str:
    return f"{item.get('horse_no')}号 {item.get('horse_name')}"


def _tag_summary(item: dict) -> str:
    tags = [*(item.get("positive_tags") or [])[:3], *(item.get("risk_tags") or [])[:2]]
    return "；".join(str(tag) for tag in tags) if tags else "系统标签不足，主要看综合评分。"


def _explain_top_lines(item: dict, race: dict) -> list[str]:
    return [
        f"首选我按系统排序看 {_horse_name(item)}。",
        f"理由：胜出分 {item.get('win_score')}、位置分 {item.get('place_score')}、值博分 {item.get('value_score')}，标签是：{_tag_summary(item)}",
        f"这场是{race.get('venue', '-')}{race.get('distance', '-') or ''}米，仍要结合步速和赔率热度看，不是单靠骑师名气。",
    ]


def _top4_lines(top: list[dict]) -> list[str]:
    lines = ["前四排序按系统胜出分："]
    for index, item in enumerate(top, 1):
        lines.append(
            f"{index}. {_horse_name(item)}：胜出 {item.get('win_score')}，位置 {item.get('place_score')}，值博 {item.get('value_score')}；{_tag_summary(item)}"
        )
    return lines


def _betting_lines(top: list[dict], scores: list[dict]) -> list[str]:
    nums = [item.get("horse_no") for item in top]
    value = sorted(scores, key=lambda item: item.get("value_score", 0), reverse=True)[:3]
    return [
        f"保守：位置参考 {nums[0]}、{nums[1]}；位置Q 可用 {nums[0]}-{nums[1]}、{nums[0]}-{nums[2]}。",
        f"平衡：连赢/位置Q 以 {nums[0]} 拖 {nums[1]}、{nums[2]}、{nums[3]}。",
        f"进取：单T 可用 {nums[0]}、{nums[1]} 作主线，拖 {nums[2]}、{nums[3]}；值博拖脚可留意 {'、'.join(_horse_name(item) for item in value)}。",
        "以下仅为赛前分析参考，不保证赛果，请理性投注。",
    ]


def _odds_lines(race: dict, scores: list[dict]) -> list[str]:
    value = sorted(scores, key=lambda item: item.get("value_score", 0), reverse=True)[:3]
    risk = sorted(scores, key=lambda item: item.get("risk_score", 0), reverse=True)[:3]
    return [
        f"赔率状态：{race.get('odds_status') or '未见明确赔率状态'}",
        "值博靠前：" + "、".join(f"{_horse_name(item)}({item.get('value_score')})" for item in value),
        "风险靠前：" + "、".join(f"{_horse_name(item)}({item.get('risk_score')})" for item in risk),
        "我的读法：最稳阵看胜出/位置分，最值博看值博分；若热门风险分高，只宜防守，不宜高追。",
    ]


def _longshot_lines(scores: list[dict], top: list[dict]) -> list[str]:
    top_numbers = {item.get("horse_no") for item in top}
    candidates = [
        item
        for item in sorted(scores, key=lambda score: score.get("value_score", 0), reverse=True)
        if item.get("horse_no") not in top_numbers
    ][:3]
    if not candidates:
        candidates = top[2:4]
    return [
        "冷门防守我不会硬找大冷，只看值博分和风险是否还可接受。",
        "可作拖脚：" + "、".join(f"{_horse_name(item)}({item.get('value_score')})" for item in candidates),
        "用法：适合位置Q、单T、三重彩拖脚，不建议直接当胆。",
    ]


def _hot_risk_lines(scores: list[dict]) -> list[str]:
    risky = sorted(scores, key=lambda item: item.get("risk_score", 0), reverse=True)[:3]
    return [
        "不宜高追要看两个信号：赔率太热但风险分高，或系统标签里有形势/路程/档位隐忧。",
        "当前风险靠前：" + "、".join(f"{_horse_name(item)}({item.get('risk_score')})" for item in risky),
        "这些马不是说完全无机会，而是更适合作防守，不适合重注做胆。",
    ]


def _review_lines(context: dict) -> list[str]:
    stats = context.get("review_stats") or {}
    return [
        f"当前复盘样本：{stats.get('total_reviews', 0)}场。",
        f"首选胜率：{stats.get('first_win_rate', 0)}%；首选入前四：{stats.get('first_top4_rate', 0)}%；平均前四命中：{stats.get('avg_top4_hit_count', 0)}匹。",
        "复盘类问题要等赛果出来后再判断：是赛前逻辑错，还是临场步速、场地、赔率/退出变化改变了形势。",
    ]
