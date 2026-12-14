from __future__ import annotations

import json
from pathlib import Path

from .models import HorseAnalysis, HorseEntry, Race
from .history_analyzer import lookup_combo, lookup_jockey_course, lookup_trainer_course
from .market import compute_market_adjustment

# ── 马匹专属统计 ──
_HORSE_STATS = None


GOOD_RECENT_RUNS = {"1", "2", "3", "4"}
INCIDENT_KEYWORDS = ("受阻", "无位", "外叠", "慢闸", "抢口", "碰撞")
WEIGHTS_PATH = Path("data/scoring_weights.json")

# ── elite jockeys (bonus in certain scenarios) ──
ELITE_JOCKEYS: set[str] = {
    "Z Purton", "J Moreira", "H Bowman", "K Teetan", "C Y Ho", "B Avdulla",
    "A Atzeni", "L Ferraris", "L Hewitson",
}
# ── jockey bonus: +3 for elite jockey at signature distance/venue ──
JOCKEY_SIGNATURE: dict[str, list[tuple[str, int | None, int | None]]] = {
    "Z Purton":   [("跑马地", None, 1200), ("沙田", 1600, None)],  # 潘顿: HV sprint + ST mile
    "J Moreira":  [("跑马地", None, 1650), ("跑马地", None, 1200)],  # 莫雷拉: HV king
    "H Bowman":   [("沙田", 2000, None), ("沙田", 1600, None)],     # 布文: ST classic distance
    "K Teetan":   [("沙田", 1400, None)],                            # 田泰安: ST 1400
    "C Y Ho":     [("沙田", 1600, None)],                            # 何泽尧: ST mile
}

# ── base tag → points (can be overridden per scenario via data/scoring_weights.json) ──
_BASE_TAG_POINTS: dict[str, float] = {
    "近况稳定": 8.0,
    "近绩有根基": 10.9,
    "近绩未算硬净": -11.35,
    "同场同程有根据": 7.56,
    "回师合适路程": 18.58,
    "路程疑问": -3.96,
    "降班反弹": 3.37,
    "升班压力": -13.04,
    "档位配合跑法": 3,
    "档位有隐患": -3,
    "负磅有利": 4,
    "负磅偏重": -4,
    "上仗有可原谅因素": 3.03,
    "配备变化可留意": 3,
    "试闸支持": 2,
    "试闸有表现": 3,
    "试闸出色": 4,
    "晨操有支持": 3,
    "有兽医或伤患记录": -10,
}

# ── 试闸/晨操标签不允许ML归零，始终用手动权重 ──
_MANUAL_ONLY_TAGS = {"试闸支持", "试闸有表现", "试闸出色", "晨操有支持"}

# ── 档位乘数 (调优结果) ──
_DRAW_POS_MULT = 2.36
_DRAW_NEG_MULT = 2.25

# ── 步速推演权重缓存 ──
_PACE_WEIGHTS_CACHE: dict[str, dict[str, float]] | None = None


def _load_pace_weights() -> dict[str, dict[str, float]]:
    """从 scoring_weights.json 加载 pace_weights 段，缓存于模块级变量。"""
    global _PACE_WEIGHTS_CACHE
    if _PACE_WEIGHTS_CACHE is not None:
        return _PACE_WEIGHTS_CACHE
    if not WEIGHTS_PATH.exists():
        _PACE_WEIGHTS_CACHE = {}
        return _PACE_WEIGHTS_CACHE
    try:
        data = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
        _PACE_WEIGHTS_CACHE = data.get("pace_weights", {})
    except (OSError, json.JSONDecodeError):
        _PACE_WEIGHTS_CACHE = {}
    return _PACE_WEIGHTS_CACHE


def _pace_from_weights(race: Race, style: str) -> float | None:
    """从 scoring_weights.json 的 pace_weights 段查找该跑法在此场景的权重。

    Returns:
        float: 直接作为评分调整的权重值, or None if no data.
    """
    pw = _load_pace_weights()
    if not pw:
        return None

    # 建 key: venue|surface|dist_b|going_b
    if race.distance <= 1200:
        dist_b = "short"
    elif race.distance <= 1650:
        dist_b = "mid"
    else:
        dist_b = "long"

    going = race.going or ""
    if going in ("好至快地", "快地"):
        going_b = "fast"
    elif going == "好地":
        going_b = "good"
    elif going in ("好至黏地", "黏地"):
        going_b = "yielding"
    elif going in ("软地", "大烂地"):
        going_b = "soft"
    else:
        return None

    composite = f"{race.venue}|{race.surface}|{dist_b}|{going_b}"
    scenario_w = pw.get(composite)
    if scenario_w is None:
        return None
    return scenario_w.get(style)


# ── 步速推演 ──
_PACE_SCORES: dict[str, dict[str, float]] = {
    # 短途 (≤1200m): pace 影响最大
    "short": {
        "lone_leader":     {"放头": 8, "跟前": 5, "中置": 0, "留后": -4},   # 独一放头 → 放头马极大优势
        "hot_pace":        {"放头": -5, "跟前": -3, "中置": 3, "留后": 7},  # 多匹抢放 → 后上马受益
        "balanced":        {"放头": 3, "跟前": 2, "中置": 1, "留后": 0},
        "front_heavy":     {"放头": 0, "跟前": 2, "中置": 4, "留后": 5},    # 放头+跟前≥5
    },
    # 中距离 (1400-1650m)
    "mid": {
        "lone_leader":     {"放头": 5, "跟前": 3, "中置": 0, "留后": -2},
        "hot_pace":        {"放头": -3, "跟前": -2, "中置": 2, "留后": 5},
        "balanced":        {"放头": 2, "跟前": 1, "中置": 0, "留后": 0},
        "front_heavy":     {"放头": 0, "跟前": 1, "中置": 3, "留后": 4},
    },
    # 长距离 (≥1800m): pace 影响较小
    "long": {
        "lone_leader":     {"放头": 3, "跟前": 2, "中置": 0, "留后": 0},
        "hot_pace":        {"放头": -2, "跟前": -1, "中置": 1, "留后": 3},
        "balanced":        {"放头": 1, "跟前": 1, "中置": 0, "留后": 0},
        "front_heavy":     {"放头": 0, "跟前": 0, "中置": 2, "留后": 2},
    },
}


def _classify_pace_scenario(styles: list[str | None]) -> str:
    """根据整场马的跑法分布判断步速场景。"""
    leaders = sum(1 for s in styles if s == "放头")
    prominent = sum(1 for s in styles if s == "跟前")
    total = len(styles)

    if total == 0:
        return "balanced"

    # 独一放头：只有1匹放头马，且无跟前马抢占位置
    if leaders == 1 and prominent <= 1:
        return "lone_leader"

    # 快步速：多匹抢放
    if leaders >= 3 or (leaders + prominent) >= 5:
        return "hot_pace" if leaders >= 2 else "front_heavy"

    # 放头偏多
    if (leaders + prominent) >= 4:
        return "front_heavy"

    return "balanced"


def _pace_adjustment(
    race: Race, horse: HorseEntry, all_styles: list[str | None],
) -> tuple[float, str | None]:
    """返回 (pace_score_adjustment, pace_tag)，tag 为 None 表示无显著影响。

    优先级: scoring_weights.json 的 pace_weights > pace_stats.json 历史统计 > 硬编码 _PACE_SCORES。
    """
    style = horse.running_style
    if not style or style not in ("放头", "跟前", "中置", "留后"):
        return (0.0, None)

    # ── 第一优先: 永久 pace 权重 ──
    weight_score = _pace_from_weights(race, style)
    if weight_score is not None:
        tag = None
        if weight_score >= 5:
            tag = "步速有利"
        elif weight_score <= -4:
            tag = "步速不利"
        return (weight_score, tag)

    # ── 第二优先: 历史统计 ──
    hist_score = _pace_from_history(race, style)
    if hist_score is not None:
        tag = None
        if hist_score >= 5:
            tag = "步速有利"
        elif hist_score <= -4:
            tag = "步速不利"
        return (hist_score, tag)

    # ── 回退硬编码 ──
    scenario = _classify_pace_scenario(all_styles)

    if race.distance <= 1200:
        dist_key = "short"
    elif race.distance <= 1650:
        dist_key = "mid"
    else:
        dist_key = "long"

    score = _PACE_SCORES[dist_key][scenario].get(style, 0)

    tag = None
    if score >= 5:
        tag = "步速有利"
    elif score <= -4:
        tag = "步速不利"

    return (score, tag)


def _pace_from_history(race: Race, style: str) -> float | None:
    """从 data/pace_stats.json 查找该跑法在此场景的历史命中率，转为评分调整。

    Returns:
        float: pace score adjustment, or None if no data available.
    """
    try:
        from .pace_stats import load_pace_stats as _load_ps
    except ImportError:
        return None

    stats = _load_ps()
    if not stats:
        return None

    # 建 key
    if race.distance <= 1200:
        dist_b = "short"
    elif race.distance <= 1650:
        dist_b = "mid"
    else:
        dist_b = "long"

    going = race.going or ""
    if going in ("好至快地", "快地"):
        going_b = "fast"
    elif going == "好地":
        going_b = "good"
    elif going in ("好至黏地", "黏地"):
        going_b = "yielding"
    elif going in ("软地", "大烂地"):
        going_b = "soft"
    else:
        return None

    composite = f"{race.venue}|{race.surface}|{dist_b}|{going_b}"
    scenario_data = stats.get(composite)
    if not scenario_data:
        # 尝试无venue的fallback
        for k, v in stats.items():
            parts = k.split("|")
            if len(parts) == 4 and parts[1] == race.surface and parts[2] == dist_b and parts[3] == going_b:
                scenario_data = v
                break
    if not scenario_data:
        return None

    style_data = scenario_data.get(style)
    if not style_data or style_data["total"] < 3:
        return None

    # 计算基线 (所有跑法的加权平均命中率)
    total_all = sum(v["total"] for v in scenario_data.values())
    weighted_hr = sum(v["hit_rate"] * v["total"] for v in scenario_data.values()) / total_all if total_all else 0

    # 偏差 × 20 → 评分调整
    deviation = style_data["hit_rate"] - weighted_hr
    return round(deviation * 20, 1)


def _going_adjustment(race: Race, horse: HorseEntry) -> tuple[float, str | None]:
    """场地状况对跑法的加成/惩罚。

    Returns:
        (score_adjustment, tag_or_none)
    """
    going = race.going
    style = horse.running_style

    if not going or not style or style not in ("放头", "跟前", "中置", "留后"):
        return (0.0, None)

    # ── 好至快地 / 快地: 前速马受惠 ──
    if going in ("好至快地", "快地"):
        if style in ("放头", "跟前"):
            return (3.0, "场地利前速")
        elif style == "留后":
            return (-3.0, "场地不利留后")

    # ── 软地 / 大烂地: 后上马受惠 ──
    elif going in ("软地", "大烂地"):
        if style == "留后":
            return (4.0, "软地利后上")
        elif style in ("放头", "跟前"):
            return (-4.0, "软地不利放头")
        elif style == "中置":
            return (2.0, "软地中置受惠")

    # ── 黏地: 偏向后上但程度较轻 ──
    elif going in ("黏地", "好至黏地"):
        if style == "留后":
            return (2.0, "黏地利后上")
        elif style == "放头":
            return (-2.0, "黏地不利放头")

    return (0.0, None)


def _surface_experience(horse: HorseEntry, surface: str) -> tuple[float, str | None]:
    """根据马匹在该场地的出赛经验给予加分。

    surface_record 格式: "全天候泥地: 3战1冠0入位" 或 "草地: 5战2冠1入位"
    """
    record = horse.surface_record
    if not record or not surface or surface not in record:
        return (0.0, None)

    import re
    runs_m = re.search(r"(\d+)战", record)
    wins_m = re.search(r"(\d+)冠", record)
    places_m = re.search(r"(\d+)入位", record)

    runs = int(runs_m.group(1)) if runs_m else 0
    wins = int(wins_m.group(1)) if wins_m else 0
    places = int(places_m.group(1)) if places_m else 0

    if runs == 0:
        return (0.0, None)

    # 只跑过1次 → 经验不足
    if runs == 1:
        if surface == "全天候泥地":
            return (-1.5, "泥地经验浅")
        return (0.0, None)

    total_places = wins + places
    place_rate = total_places / runs

    if wins > 0 and place_rate >= 0.4:
        return (4.0, f"场地专家({runs}战{wins}冠)")
    elif place_rate >= 0.33:
        return (2.0, "场地表现稳")
    elif runs >= 3 and total_places > 0:
        return (1.0, "场地有经验")
    elif runs >= 3:
        # 跑过多次但无入位 → 场地不合
        if surface == "全天候泥地":
            return (-2.0, "泥地未证明")
        return (0.0, None)

    return (0.0, None)


def _build_pace_summary(race: Race) -> tuple[str, list[str], list[str]]:
    """根据全场马跑法分布生成步速推演摘要。

    Returns:
        (pace_summary, pace_beneficiaries, pace_risks)
        - pace_summary: 一段中文步速分析文字
        - pace_beneficiaries: 受惠马匹列表（格式 "X号马名"）
        - pace_risks: 步速不利马匹列表
    """
    styles = [h.running_style for h in race.entries]
    leaders = sum(1 for s in styles if s == "放头")
    prominent = sum(1 for s in styles if s == "跟前")
    midfield = sum(1 for s in styles if s == "中置")
    rear = sum(1 for s in styles if s == "留后")
    unknown = len(styles) - leaders - prominent - midfield - rear

    if unknown >= len(styles) * 0.5:
        summary = f"步速未知（{unknown}/{len(styles)}匹马缺跑法数据），无法推演。"
        return summary, [], []

    scenario = _classify_pace_scenario(styles)

    parts = []
    if leaders:
        parts.append(f"{leaders}匹放头")
    if prominent:
        parts.append(f"{prominent}匹跟前")
    if midfield:
        parts.append(f"{midfield}匹中置")
    if rear:
        parts.append(f"{rear}匹留后")
    dist_text = "、".join(parts)

    if scenario == "lone_leader":
        summary = f"步速慢（{dist_text}），独一放头马可控制节奏，前领马占优。"
        ben_styles = {"放头", "跟前"}
        risk_styles = {"留后"}
    elif scenario == "hot_pace":
        summary = f"步速快（{dist_text}），多匹抢放消耗大，利留后马后上。"
        ben_styles = {"留后", "中置"}
        risk_styles = {"放头", "跟前"}
    elif scenario == "front_heavy":
        summary = f"步速偏快（{dist_text}），前领集团竞争，中后置有机会。"
        ben_styles = {"中置", "留后"}
        risk_styles = {"放头"}
    else:
        summary = f"步速均速（{dist_text}），节奏均匀，各跑法均有机会。"
        ben_styles = set()
        risk_styles = set()

    benef = [
        f"{h.horse_no}号{h.horse_name}"
        for h in race.entries
        if h.running_style in ben_styles
    ]
    risks = [
        f"{h.horse_no}号{h.horse_name}"
        for h in race.entries
        if h.running_style in risk_styles
    ]

    return summary, benef, risks


def _going_bucket(g: str) -> str:
    """将场地状况归类为桶，用于场景分组。"""
    if g in ("好至快地", "快地"):
        return "fast"
    elif g == "好地":
        return "good"
    elif g in ("好至黏地", "黏地"):
        return "yielding"
    elif g in ("软地", "大烂地"):
        return "soft"
    return "unknown"


def _load_scenario_weights(race: Race) -> dict[str, float]:
    """Load tuned weights for this race's scenario (including going), falling back to base weights."""
    if not WEIGHTS_PATH.exists():
        return dict(_BASE_TAG_POINTS)
    try:
        data = json.loads(WEIGHTS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(_BASE_TAG_POINTS)

    all_weights = data.get("weights", {})
    going_b = _going_bucket(race.going)

    def _try_key(candidate: str) -> dict | None:
        return all_weights.get(candidate)

    # 1. 精确匹配: venue|surface|distance|class|going
    tuned = _try_key(f"{race.venue}|{race.surface}|{race.distance}|{race.class_level}|{going_b}")

    # 2. 回退: 同场景任意 going (兼容旧4段key)
    if not tuned:
        for k, v in all_weights.items():
            parts = k.split("|")
            # 5段key: 取前4段匹配
            if len(parts) == 5 and parts[0] == race.venue and parts[1] == race.surface and parts[2] == str(race.distance) and parts[3] == race.class_level:
                tuned = v
                break
            # 旧4段key: 全部匹配
            if len(parts) == 4 and parts[0] == race.venue and parts[1] == race.surface and parts[2] == str(race.distance) and parts[3] == race.class_level:
                tuned = v
                break

    # 3. Fallback: same surface+distance, any class/going
    if not tuned:
        for k, v in all_weights.items():
            parts = k.split("|")
            if len(parts) >= 3 and parts[0] == race.venue and parts[1] == race.surface and parts[2] == str(race.distance):
                tuned = v
                break

    # 4. Fallback: same surface, any venue/distance/class
    if not tuned:
        for k, v in all_weights.items():
            if race.surface in k:
                tuned = v
                break

    if not tuned:
        return dict(_BASE_TAG_POINTS)

    merged = dict(_BASE_TAG_POINTS)
    merged.update(tuned)
    return merged


def _tag_point(tag: str, weights: dict[str, float]) -> float:
    """Get the point value for a tag, using tuned weights if available.
    试闸/晨操标签始终用手动权重，不允许ML归零。"""
    if tag in _MANUAL_ONLY_TAGS:
        return _BASE_TAG_POINTS.get(tag, 0.0)
    return weights.get(tag, 0.0)


def analyze_horse(
    race: Race,
    horse: HorseEntry,
    weights: dict[str, float] | None = None,
    all_entries: list[HorseEntry] | None = None,
    slim: bool = False,
) -> HorseAnalysis:
    if weights is None:
        weights = _load_scenario_weights(race)
    score = 35.0
    place_score = 40.0
    value_score = 40.0
    risk_score = 20.0
    positive_tags: list[str] = []
    risk_tags: list[str] = []

    # ═══════════════════════════════════════════════════════════════════
    # 核心三因子 — slim 和 full 共用
    # ═══════════════════════════════════════════════════════════════════

    # ── 档位 ──
    if horse.draw is not None:
        draw_adjustment = _draw_adjustment(race, horse)
        if draw_adjustment > 0:
            adj = draw_adjustment * _DRAW_POS_MULT
        else:
            adj = draw_adjustment * _DRAW_NEG_MULT
        score += adj
        place_score += adj * 0.8
        if adj > 0:
            positive_tags.append("档位配合跑法")
        elif adj < 0:
            risk_score += abs(adj)
            risk_tags.append("档位有隐患")

    # ── 负磅 ──
    if horse.weight is not None:
        if horse.weight <= 120:
            score += 1.42
            place_score += 1.42
            positive_tags.append("负磅有利")
        elif horse.weight >= 132:
            score -= 1.71
            risk_score += 1.71
            risk_tags.append("负磅偏重")

    # ── 骑师 ──
    jockey_bonus = 0
    if horse.jockey and horse.jockey in JOCKEY_SIGNATURE:
        for sig_venue, sig_dist_min, sig_dist_max in JOCKEY_SIGNATURE[horse.jockey]:
            if race.venue == sig_venue:
                dist_match = True
                if sig_dist_min and race.distance < sig_dist_min:
                    dist_match = False
                if sig_dist_max and race.distance > sig_dist_max:
                    dist_match = False
                if dist_match:
                    jockey_bonus = 2.5
                    break
    if jockey_bonus:
        score += jockey_bonus
        value_score += 2
        positive_tags.append("骑师强配")

    if horse.jockey and horse.trainer:
        combo = lookup_combo(horse.jockey, horse.trainer)
        if combo and combo.get("races", 0) >= 3:
            wr = combo["win_rate"]
            pr = combo["place_rate"]
            races = combo["races"]
            if wr >= 0.25:
                score += 9.0
                value_score += 2
                positive_tags.append("骑练组合佳")
            elif pr >= 0.4:
                score += 5.71
                positive_tags.append("骑练组合稳")
            elif races >= 10 and pr >= 0.3:
                score += 3
                positive_tags.append("骑练合作多")
        jc_rate = lookup_jockey_course(horse.jockey, race.venue, race.distance)
        if jc_rate is not None and jc_rate >= 0.2:
            score += 3.5
            positive_tags.append("骑师擅此程")
        tc_rate = lookup_trainer_course(horse.trainer, race.venue, race.distance)
        if tc_rate is not None and tc_rate >= 0.2:
            score += 4
            positive_tags.append("马房擅此程")

    jr = getattr(horse, '_jockey_win_rate', 0) or 0
    if jr >= 0.25:
        score += 2
        positive_tags.append("骑师当旺")

    tr = getattr(horse, '_trainer_win_rate', 0) or 0
    if tr >= 0.2:
        score += 2
        positive_tags.append("马房当旺")

    if slim:
        score = _stretch_score(score)
        place_score = _stretch_score(place_score)
        return HorseAnalysis(
            horse_no=horse.horse_no,
            horse_name=horse.horse_name,
            win_score=_clamp(score),
            place_score=_clamp(place_score),
            value_score=_clamp(value_score),
            risk_score=_clamp(risk_score),
            positive_tags=positive_tags[:6],
            risk_tags=risk_tags[:5],
            short_reason=_build_short_reason(positive_tags, risk_tags, _clamp(score)),
        )

    # ═══════════════════════════════════════════════════════════════════
    # 以下为 full 模式独有因子
    # ═══════════════════════════════════════════════════════════════════

    recent_good = sum(1 for run in horse.recent_runs[:6] if str(run) in GOOD_RECENT_RUNS)
    if recent_good >= 3:
        score += 8.0
        place_score += 10.0
        positive_tags.append("近况稳定")
    elif recent_good == 2:
        score += 10.9
        place_score += 13.08
        positive_tags.append("近绩有根基")
    elif horse.recent_runs:
        score -= 6.0
        risk_score += 6.0
        risk_tags.append("近绩未算硬净")

    if _has_positive_course_distance_record(horse.course_distance_record):
        score += 5.0
        place_score += 4.5
        positive_tags.append("同场同程有根据")

    # ── 场地经验（泥地/草地） ──
    surf_exp, surf_tag = _surface_experience(horse, race.surface)
    if surf_exp:
        score += surf_exp
        place_score += surf_exp * 0.8
        if surf_exp > 0 and surf_tag:
            positive_tags.append(surf_tag)
        elif surf_exp < 0 and surf_tag:
            risk_score += abs(surf_exp)
            risk_tags.append(surf_tag)

    # ── 场地状况 × 跑法 ──
    going_adj, going_tag = _going_adjustment(race, horse)
    if going_adj:
        score += going_adj
        place_score += going_adj * 0.7
        if going_adj > 0 and going_tag:
            positive_tags.append(going_tag)
        elif going_adj < 0 and going_tag:
            risk_score += abs(going_adj)
            risk_tags.append(going_tag)

    if horse.distance_change:
        if "回" in horse.distance_change or "合适" in horse.distance_change:
            score += 18.58
            positive_tags.append("回师合适路程")
        elif "增程疑问" in horse.distance_change or "路程疑问" in horse.distance_change:
            score -= 2.0
            risk_score += 2.0
            risk_tags.append("路程疑问")

    if horse.class_change:
        if "降班" in horse.class_change:
            score += 3.37
            value_score += 2.7
            positive_tags.append("降班反弹")
        elif "升班" in horse.class_change:
            score -= 7.0
            risk_score += 7.0
            risk_tags.append("升班压力")

    incidents = " ".join(horse.last_race_incidents)
    if any(keyword in incidents for keyword in INCIDENT_KEYWORDS):
        score += 3.03
        value_score += 2.12
        positive_tags.append("上仗有可原谅因素")

    # ── trackwork / barrier trial ──
    tw_score = getattr(horse, '_trackwork_score', 0)
    if tw_score >= 4:
        score += tw_score
        positive_tags.append("试闸出色")
    elif tw_score >= 2:
        score += tw_score
        positive_tags.append("试闸有表现")

    if horse.equipment_change:
        equip_count = _count_equipment_changes(horse.equipment_change)
        if equip_count >= 3:
            score += 8.61
            value_score += 6.89
            positive_tags.append("配备大改可留意")
        elif equip_count == 2:
            score += 8.01
            value_score += 5.61
            positive_tags.append("配备变化可留意")
        else:
            score += 3
            value_score += 2.1
            positive_tags.append("配备变化可留意")

    # ── major equipment change partially overrides recent-form penalty ──
    if horse.equipment_change and _count_equipment_changes(horse.equipment_change) >= 3:
        # When gear is radically changed, past form is less predictive
        if "近绩未算硬净" in risk_tags:
            risk_tags.remove("近绩未算硬净")
            score += 3  # restore half the penalty
            risk_score -= 4

    if horse.barrier_trials:
        score += 4
        place_score += 3
        positive_tags.append("试闸支持")

    if horse.trackwork:
        score += 3
        positive_tags.append("晨操有支持")

    if horse.vet_record:
        risk_score += 10
        risk_tags.append("有兽医或伤患记录")

    # ── vet records from HKJC page ──
    vet_score = getattr(horse, '_vet_risk_score', 0)
    if vet_score >= 10:
        risk_score += vet_score
        risk_tags.append("伤患缠身")
    elif vet_score >= 5:
        risk_score += vet_score
        risk_tags.append("有伤患隐患")

    # ── rating trend (Rtg.+/-) ──
    if horse.rating_change is not None:
        if horse.rating_change >= 2:
            score += 5
            value_score += 3
            positive_tags.append("评分上升中")
        elif horse.rating_change <= -3:
            score -= 4
            risk_score += 4
            risk_tags.append("评分下滑")

    # ── weight change (Wt.+/- vs declaration) ──
    if horse.body_weight_change is not None:
        if horse.body_weight_change >= 10:
            risk_score += 5
            risk_tags.append("体重急增")
        elif horse.body_weight_change <= -15:
            risk_score += 6
            risk_tags.append("体重急跌")

    # ── days since last run ──
    if horse.days_since_run is not None:
        if 14 <= horse.days_since_run <= 35:
            score += 3
            positive_tags.append("休息充足")
        elif horse.days_since_run < 10:
            risk_score += 3
            risk_tags.append("休息不足")
        elif horse.days_since_run > 90:
            risk_score += 5
            risk_tags.append("久休复出")

    # ── age ──
    if horse.age is not None:
        if horse.age <= 4:
            score += 3
            value_score += 3
            positive_tags.append("年轻有进")
        elif horse.age >= 8:
            risk_score += 4
            risk_tags.append("年长马")

    # ── 马匹专属偏好 (horse_stats.json) ──
    hs_bonus = _horse_preference_bonus(horse, race)
    score += hs_bonus[0]
    place_score += hs_bonus[1]
    value_score += hs_bonus[2]
    if hs_bonus[3]:
        positive_tags.extend(hs_bonus[3])

    # ── 名家贴士加分 (轻量tiebreaker) ──
    tips_bonus = getattr(horse, '_tips_bonus', 0)
    if tips_bonus:
        score += tips_bonus
        value_score += 1
        positive_tags.append("名家推荐")

    # ── 赔率价值调整 ──
    market = compute_market_adjustment(horse, score, all_entries or [horse])
    score += market.adjustment * 0.6      # market 影响胜率权重 60%
    place_score += market.adjustment * 0.4  # market 影响入位权重 40%
    value_score += market.adjustment * 0.8  # market 直接影响值博分
    risk_score += abs(market.adjustment) * 0.4 if market.adjustment < 0 else 0
    if market.tags:
        for t in market.tags:
            if t in ("缺独赢赔率",):
                risk_tags.append(t)
            elif "过热" in t or "过冷" in t or "略贵" in t or "略热" in t:
                risk_tags.append(t)
            else:
                positive_tags.append(t)

    # ── 分数拉伸：拉大中段差距 ──
    score = _stretch_score(score)
    place_score = _stretch_score(place_score)

    return HorseAnalysis(
        horse_no=horse.horse_no,
        horse_name=horse.horse_name,
        win_score=_clamp(score),
        place_score=_clamp(place_score),
        value_score=_clamp(value_score),
        risk_score=_clamp(risk_score),
        positive_tags=positive_tags[:6],
        risk_tags=risk_tags[:5],
        short_reason=_build_short_reason(positive_tags, risk_tags, _clamp(score)),
    )


def _draw_adjustment(race: Race, horse: HorseEntry) -> float:
    """Simple inside-draw bonus heuristic."""
    if horse.draw is None:
        return 0.0

    draw = horse.draw
    rail_mult = _rail_multiplier(race.rail_position)

    if race.venue == "跑马地" and race.distance <= 1200:
        if draw <= 4:
            return round(7.0 * rail_mult, 1)
    if race.distance <= 1200 and draw <= 5:
        return round(3.0 * rail_mult, 1)
    if race.distance >= 1600 and draw <= 4:
        return round(2.0 * rail_mult, 1)
    return 0.0


def _rail_multiplier(rail: str) -> float:
    """Scale draw bonus by rail position.
    
    Wider tracks (C+3) reduce inside advantage → lower multiplier.
    Narrow tracks (A) maximize inside advantage → higher multiplier.
    """
    if not rail:
        return 1.0
    rail = rail.upper().strip()
    # Wider tracks → lower multiplier
    if "C+3" in rail or "C +3" in rail:
        return 0.5
    if "B+2" in rail or "B +2" in rail:
        return 0.7
    if "B" in rail:
        return 0.8
    if "A+3" in rail or "A +3" in rail:
        return 0.9
    if "A" in rail:
        return 1.0
    if "C" in rail:
        return 1.1  # C栏最窄, 内档优势最强
    return 1.0


def _has_positive_course_distance_record(record: str | None) -> bool:
    if not record:
        return False
    negative_markers = ("未有", "无", "沒有", "没有", "欠", "未证", "未證")
    positive_markers = ("胜", "冠", "入位", "第1", "第2", "第3", "1胜", "曾第3", "次入位")
    if any(marker in record for marker in negative_markers):
        return False
    return any(marker in record for marker in positive_markers)


def _build_short_reason(positive_tags: list[str], risk_tags: list[str], win_score: float = 0) -> str:
    """生成马匹分析简述，包含分数等级提示。"""
    # 分数等级
    if win_score >= 65:
        level = "🌟强力首选"
    elif win_score >= 58:
        level = "👍有力竞争"
    elif win_score >= 50:
        level = "📊中等机会"
    elif win_score >= 43:
        level = "👀边缘留意"
    else:
        level = "⚪机会偏低"

    parts = [f"{level}({win_score}分)"]
    if positive_tags:
        parts.append("利好：" + "、".join(positive_tags[:3]))
    if risk_tags:
        parts.append("风险：" + "、".join(risk_tags[:2]))
    return " | ".join(parts)


def _clamp(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 1)


def _stretch_score(score: float, center: float = 48.0, factor: float = 1.5) -> float:
    """将中段分数间距拉大，保留极端高/低分不变形。

    比如 center=48, factor=1.5 时：
      50→51 (差距从2变3), 52→54 (差距从4变6), 66→75...
    分数越接近 center，拉伸越强；超过 ±18 的极端分保持原斜率。
    """
    delta = score - center
    stretch_zone = 18.0
    if abs(delta) <= stretch_zone:
        return center + delta * factor
    else:
        sign = 1 if delta > 0 else -1
        return center + sign * (stretch_zone * factor + (abs(delta) - stretch_zone))


def _load_horse_stats() -> dict:
    """加载马匹专属统计"""
    global _HORSE_STATS
    if _HORSE_STATS is not None:
        return _HORSE_STATS
    try:
        _HORSE_STATS = json.loads(Path("data/horse_stats.json").read_text(encoding="utf-8"))
    except Exception:
        _HORSE_STATS = {}
    return _HORSE_STATS


def _horse_preference_bonus(horse, race) -> tuple:
    """马匹专属偏好: (win_bonus, place_bonus, value_bonus, tags)"""
    wb, pb, vb, tags = 0, 0, 0, []
    stats = _load_horse_stats()
    name = horse.horse_name
    if not name or name not in stats:
        for key in stats:
            if name.lower() in key.lower() or key.lower() in name.lower():
                name = key
                break
        else:
            return (wb, pb, vb, tags)

    h = stats[name]

    if h.get("streak", 0) >= 2:
        bonus = h["streak"] * 2
        wb += bonus; pb += bonus * 0.5
        tags.append(f"连赢{h['streak']}场")

    best_j = h.get("best_jockey", "")
    if best_j and horse.jockey and best_j in horse.jockey:
        if h.get("best_jockey_wr", 0) >= 0.3:
            wb += 5; pb += 3
            tags.append("人马合拍")

    best_d = h.get("best_distance", "")
    if best_d and str(race.distance) == best_d:
        if h.get("best_distance_wr", 0) >= 0.3:
            wb += 4; pb += 3
            tags.append("擅长此程")

    best_s = h.get("best_surface", "")
    if best_s and race.surface in best_s:
        if h.get("best_surface_wr", 0) >= 0.3:
            wb += 2; pb += 2
            tags.append("擅长场地")

    return (wb, pb, vb, tags)


# ── 位置Q 多样化: 避免前三名高度同质 ──

# Tag → profile category mapping for diversity
# 注意: trial/prep 标签不作为区分 profile，因为太普遍（每匹马都有试闸/晨操）
_TAG_PROFILE: dict[str, str] = {
    "近况稳定": "form", "近绩有根基": "form", "近绩未算硬净": "form",
    "上仗有可原谅因素": "form",
    "同场同程有根据": "course", "回师合适路程": "course",
    "档位配合跑法": "draw", "档位有隐患": "draw", "负磅有利": "draw", "负磅偏重": "draw",
    "步速有利": "pace", "步速不利": "pace",
    "骑师强配": "jockey", "骑练组合佳": "jockey", "骑练组合稳": "jockey",
    "骑师擅此程": "jockey", "马房擅此程": "jockey", "骑师当旺": "jockey", "马房当旺": "jockey",
    "降班反弹": "class", "评分上升中": "class", "升班压力": "class", "评分下滑": "class",
    "年轻有进": "class",
    "配备变化可留意": "gear", "配备大改可留意": "gear",
    # trial/trackwork/prep are supplementary and don't define a distinct profile
}


def _horse_profile(analysis: HorseAnalysis) -> str:
    """Determine the primary strength profile of a horse."""
    profile_scores: dict[str, float] = {}
    for tag in analysis.positive_tags:
        cat = _TAG_PROFILE.get(tag)
        if cat:
            profile_scores[cat] = profile_scores.get(cat, 0) + 1
    if not profile_scores:
        return "mixed"
    return max(profile_scores, key=profile_scores.get)


def diversify_top_three(
    analyses: list[HorseAnalysis],
) -> list[HorseAnalysis]:
    """对位置Q前三名应用多样化调整 — 以 place_score 为主排序。

    返回新的排序列表：前三名尽量覆盖不同 strength profile，
    避免三匹都是同一类型马（一荣俱荣、一损俱损）。
    """
    if len(analyses) < 4:
        return sorted(analyses, key=lambda x: (x.place_score, x.win_score), reverse=True)

    all_sorted = sorted(analyses, key=lambda x: (x.place_score, x.win_score), reverse=True)

    # 选第一名（最高分）
    selected = [all_sorted[0]]
    selected_profiles = {_horse_profile(all_sorted[0])}

    # 选第二名：优先选不同 profile 的高分马
    remaining = all_sorted[1:]
    # 给不同 profile 的马临时加分（力度加大，确保多样化）
    diversity_boost = 15.0

    def adjusted_score(a: HorseAnalysis) -> float:
        prof = _horse_profile(a)
        if prof not in selected_profiles:
            return a.place_score + diversity_boost
        # 同 profile 的马轻微惩罚
        return a.place_score - 5.0

    # 重新排序
    remaining.sort(key=adjusted_score, reverse=True)
    second = remaining[0]
    selected.append(second)
    selected_profiles.add(_horse_profile(second))

    # 选第三名
    remaining = [a for a in remaining if a.horse_no != second.horse_no]
    remaining.sort(key=adjusted_score, reverse=True)
    third = remaining[0]
    selected.append(third)

    # 其余马保持原序
    rest = [a for a in all_sorted if a not in selected]
    return selected + rest


def _count_equipment_changes(equip: str) -> int:
    """Count distinct equipment changes.

    'B'          → 1
    'B/TT'       → 2
    'V-/B2/TT-'  → 3  (three removed/modified)
    'CP1'        → 1  (first-time CP)
    'B-/H/TT'    → 3
    """
    # remove numeric suffixes (CP1→CP, B2→B), count unique pieces
    import re
    pieces = re.split(r"[/,;\s]+", equip.strip())
    cleaned = set()
    for p in pieces:
        p = re.sub(r"\d+$", "", p.strip(" -"))  # strip trailing digits and whitespace/dash
        if p:
            cleaned.add(p)
    return max(1, len(cleaned))
