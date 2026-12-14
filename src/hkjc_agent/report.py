from __future__ import annotations

from .market import rank_horses
from .models import RaceAnalysis


def generate_report(analysis: RaceAnalysis) -> str:
    race = analysis.race
    ranks = rank_horses(analysis.horse_analyses)
    top_screen = sorted(analysis.horse_analyses, key=lambda item: item.win_score, reverse=True)[:6]

    lines: list[str] = []
    lines.append(f"【{race.race_no}场：{race.race_name or '未命名赛事'}】")
    lines.append("")
    lines.append("【1. 赛事底】")
    lines.append(f"- 场地：{race.venue}，{race.surface}，{race.rail_position}栏")
    lines.append(f"- 路程 / 班次：{race.distance}米，{race.class_level}")
    lines.append(f"- 场地状况：{race.going}")
    lines.append(f"- 赛事性质判断：{analysis.race_context}")
    lines.append(f"- 本场重点因素：{'、'.join(analysis.key_factors)}")
    if analysis.missing_fields:
        lines.append(f"- 资料缺失：{'、'.join(analysis.missing_fields)}，相关部分不作武断判断。")

    lines.append("")
    lines.append("【2. 初筛马匹】")
    for item in top_screen:
        lines.append(f"{item.horse_no}. {item.horse_name}：{item.short_reason}。")

    lines.append("")
    lines.append("【3. 形势判断】")
    lines.append(f"- 步速判断：{analysis.pace_summary}")
    lines.append(f"- 受惠马：{_names(analysis.pace_beneficiaries)}")
    lines.append(f"- 受困风险：{_names(analysis.pace_risks)}")

    lines.append("")
    lines.append("【4. 骑师马房加减分】")
    positives = _collect_tagged(analysis, ("换强配", "骑师留骑", "试闸支持", "晨操有支持", "降班反弹", "配备变化可留意"))
    overheat = [item for item in analysis.horse_analyses if "赔率偏热" in item.risk_tags]
    lines.append(f"- 正面讯号：{positives or '目前样例资料有限，未能强行判定骑师马房部署。'}")
    lines.append(f"- 需要降温看待：{', '.join(item.horse_name for item in overheat) if overheat else '暂未发现明显过热马。'}")

    lines.append("")
    lines.append("【5. 最终排序】")
    lines.append(f"- 首选：{_rank_line(ranks['first'])}")
    lines.append(f"- 次选：{_rank_line(ranks['second'])}")
    lines.append(f"- 三选：{_rank_line(ranks['third'])}")
    lines.append(f"- 四选：{_rank_line(ranks['fourth'])}")
    lines.append(f"- 冷门：{_rank_line(ranks['longshot'])}")
    lines.append(f"- 不宜高追热门：{_rank_line(ranks['overbet'])}")

    lines.append("")
    lines.append("【6. 投注思路】")
    first = ranks["first"]
    second = ranks["second"]
    third = ranks["third"]
    fourth = ranks["fourth"]
    longshot = ranks["longshot"]
    lines.append(f"- 位置参考：{_combo(first, second, third, fourth)}")
    lines.append(f"- 连赢 / 位置Q：{_combo(first, second, fourth, longshot)}")
    lines.append(f"- 单T：以前四选为主轴，冷门作防线。")
    lines.append(f"- 三重彩拖法：首选作胆时拖次选、三选、四选、冷门；若赔率过热则降低注码。")
    lines.append("- 风险提示：以下仅为赛前分析参考，不保证赛果，请理性投注。")

    return "\n".join(lines)


def _names(names: list[str]) -> str:
    return "、".join(names) if names else "未有明显对象"


def _rank_line(item):
    if item is None:
        return "暂无"
    return f"{item.horse_no}号 {item.horse_name}（胜出{item.win_score} / 位置{item.place_score} / 值博{item.value_score}）"


def _combo(*items) -> str:
    names = [f"{item.horse_no}号{item.horse_name}" for item in items if item is not None]
    return "、".join(dict.fromkeys(names)) if names else "暂无"


def _collect_tagged(analysis: RaceAnalysis, tags: tuple[str, ...]) -> str:
    found = []
    for item in analysis.horse_analyses:
        if any(tag in item.positive_tags for tag in tags):
            found.append(f"{item.horse_name}（{'、'.join(item.positive_tags[:2])}）")
    return "；".join(found[:4])
