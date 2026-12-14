"""on.cc 晨操数据爬虫 — 可靠稳定，比HKJC强。
用requests+big5hkscs解码，正则提取。

URL: https://racing.on.cc/racing/mor/current/rjmorc{race:04d}x0.html
"""
from __future__ import annotations
import re, requests
from dataclasses import dataclass, asdict
from html import unescape

BASE_URL = "https://racing.on.cc/racing/mor/{date}/rjmorc{race:04d}x0.html"


@dataclass
class TrackworkEntry:
    horse_no: int
    horse_name: str = ""
    trainer: str = ""
    weight: int = 0
    fast_work_days: int = 0
    grass_trials: int = 0
    dirt_trials: int = 0
    swim_sessions: int = 0
    trial_position: int = 0
    trial_field: int = 0
    trial_distance: int = 0
    trial_venue: str = ""
    trial_surface: str = ""
    has_trial: bool = False
    trackwork_score: int = 0


def fetch_trackwork_oncc(race_no: int, race_date: str = "") -> dict[int, TrackworkEntry]:
    """race_date empty=today, YYYY-MM-DD"""
    date_path = race_date.replace("-", "") if race_date else "current"
    url = BASE_URL.format(date=date_path, race=race_no)
    resp = requests.get(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }, timeout=20)
    html = resp.content.decode("big5hkscs", errors="replace")

    # 清理HTML标签保留空白结构
    text = re.sub(r'<[^>]+>', ' ', html)
    text = unescape(text)
    text = re.sub(r'&nbsp;', ' ', text)
    text = re.sub(r' {2,}', ' ', text)

    return _parse(text)


def _parse(text: str) -> dict[int, TrackworkEntry]:
    result = {}

    # 匹配: 马号 马名 重量\n练马师
    horse_header = re.compile(
        r'(\d{1,2})\s+([\u4e00-\u9fff]{2,4})\s+(\d{2,3})\s*\n\s*([\u4e00-\u9fff]{1,2})\s*\n'
    )

    # 找所有马号出现位置
    positions = [(m.start(), m) for m in horse_header.finditer(text)]

    for i, (pos, m) in enumerate(positions):
        horse_no = int(m.group(1))
        horse_name = m.group(2)
        weight = int(m.group(3))
        trainer = m.group(4)

        # 内容: 从当前位置到下一匹马或"馬經所提供"
        end_pos = positions[i + 1][0] if i + 1 < len(positions) else text.find("馬經所提供", pos)
        if end_pos < pos:
            end_pos = pos + 3000
        content = text[pos:end_pos]

        entry = TrackworkEntry(
            horse_no=horse_no, horse_name=horse_name,
            weight=weight, trainer=trainer,
        )

        # 训练总结
        summary = re.search(
            r'踱步(\d+)課.*?快跳(\d+)課.*?泥閘(\d+)課.*?草閘(\d+)課.*?游水(\d+)次',
            content
        )
        if summary:
            entry.fast_work_days = int(summary.group(2))
            entry.dirt_trials = int(summary.group(3))
            entry.grass_trials = int(summary.group(4))
            entry.swim_sessions = int(summary.group(5))

        # 试闸
        trial = re.search(
            r'(\d{3,4})\s*([\u4e00-\u9fff]{1,2})閘\s*[\d.]+\s*\n'
            r'\s*(\d+)駒\s*\d+\s*\d+\s*(\d+)\s*-',
            content
        )
        if trial:
            entry.trial_distance = int(trial.group(1))
            vmap = {"谷": "跑馬地", "田": "沙田", "從": "從化", "泥": "沙田"}
            entry.trial_venue = vmap.get(trial.group(2), trial.group(2))
            entry.trial_field = int(trial.group(3))
            entry.trial_position = int(trial.group(4))
            entry.has_trial = True
            if trial.group(2) == "谷" or "草" in content[:trial.start() + 60]:
                entry.trial_surface = "草地"
            elif "泥" in content[:trial.start() + 60]:
                entry.trial_surface = "泥地"
            else:
                entry.trial_surface = "全天候"

        # 评分 (保守: 试闸是调味料不是主菜)
        if entry.has_trial:
            if entry.trial_position == 1:
                entry.trackwork_score += 3
            elif entry.trial_position <= 3:
                entry.trackwork_score += 2
            elif entry.trial_position <= 5:
                entry.trackwork_score += 1
        if entry.fast_work_days >= 6:
            entry.trackwork_score += 1
        if entry.grass_trials >= 1:
            entry.trackwork_score += 1
        entry.trackwork_score = min(entry.trackwork_score, 5)

        result[horse_no] = entry

    return result


if __name__ == "__main__":
    import sys, json
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    rn = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    data = fetch_trackwork_oncc(rn)
    print(f"R{rn} on.cc 晨操: {len(data)} 匹马\n")
    for no, e in sorted(data.items()):
        t = f" 试闸P{e.trial_position}/{e.trial_field} {e.trial_venue}{e.trial_distance}m" if e.has_trial else ""
        print(f"  #{no:2d} {e.horse_name:<6s} {e.trainer:<3s} 评分={e.trackwork_score} "
              f"快跳{e.fast_work_days} 草闸{e.grass_trials} 游水{e.swim_sessions} {t}")