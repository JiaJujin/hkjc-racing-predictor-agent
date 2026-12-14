#!/usr/bin/env python
"""赛前5分钟自动预测 — 由 DSH 定时任务触发。

设计思路:
  - DSH 定时在赛日每5分钟调用一次本脚本
  - 脚本从 HKJC 获取真实开跑时间 (race_time 字段), 无则硬编码兜底
  - 只预测"约5分钟后开跑"的场次
  - 30分钟内已预测过的场次跳过
  - 每次都重新抓赔率
  - 支持 --prefetch 预缓存排位表(赛前晚跑)
  - 默认输出前四名

用法:
  python pre_race_predict.py --date 2026-12-13 --course ST
  python pre_race_predict.py --today
  python pre_race_predict.py --today --prefetch  # 赛前预缓存排位表
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from datetime import datetime, timezone, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))
os.chdir(PROJECT_ROOT)

HKT = timezone(timedelta(hours=8))

FALLBACK_SCHEDULE = {
    "ST": {"first_hour": 13, "first_minute": 0, "interval": 30, "max_races": 11},
    "HV": {"first_hour": 19, "first_minute": 15, "interval": 30, "max_races": 9},
}


def _ensure_utf8():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def eprint(msg: str):
    print(msg, file=sys.stderr)


def now_hkt() -> datetime:
    return datetime.now(HKT)


def estimate_race_time(race_date: str, course: str, race_no: int) -> datetime | None:
    """硬编码兜底 (仅 HKJC 无 race_time 时使用)。"""
    sched = FALLBACK_SCHEDULE.get(course.upper(), FALLBACK_SCHEDULE["ST"])
    try:
        base = datetime.strptime(race_date, "%Y-%m-%d")
        base = base.replace(
            hour=sched["first_hour"], minute=sched["first_minute"],
            second=0, microsecond=0, tzinfo=HKT,
        )
    except ValueError:
        return None
    return base + timedelta(minutes=(race_no - 1) * sched["interval"])


def parse_race_time(race_date: str, time_str: str) -> datetime | None:
    """解析 HH:MM 格式。"""
    if not time_str:
        return None
    try:
        parts = time_str.strip().split(":")
        hour, minute = int(parts[0]), int(parts[1])
        base = datetime.strptime(race_date, "%Y-%m-%d")
        return base.replace(hour=hour, minute=minute, second=0, microsecond=0, tzinfo=HKT)
    except (ValueError, IndexError):
        return None


def is_near_start(race_time: datetime, window_minutes: int = 15) -> bool:
    diff = (race_time - now_hkt()).total_seconds()
    return 0 <= diff <= window_minutes * 60


def discover_today_races(race_date: str, course: str) -> list[dict]:
    """发现今日场次, 返回 [{race_no, race_time, time_source, ...}]。
    race_time 优先用 HKJC 真实时间, 无则硬编码估算。"""
    try:
        from src.hkjc_agent.scrapers.racecard import fetch_race_list
        data = fetch_race_list(race_date, course)
        races = []
        for meeting in data.get("meetings") or []:
            for r in meeting.get("races") or []:
                rn = int(r.get("race_no", 0))
                if rn <= 0:
                    continue
                rt_str = r.get("race_time")
                rt = parse_race_time(race_date, rt_str) if rt_str else None
                if rt is None:
                    rt = estimate_race_time(race_date, course, rn)
                races.append({
                    "race_no": rn,
                    "race_time": rt,
                    "race_time_str": rt.strftime("%H:%M") if rt else "??:??",
                    "time_source": "HKJC" if rt_str else "估算",
                    "race_name": r.get("race_name", ""),
                    "entries_count": int(r.get("entries_count") or 0),
                })
        if races:
            return sorted(races, key=lambda x: x["race_no"])
    except Exception as exc:
        eprint(f"场次列表获取失败: {exc}")

    sched = FALLBACK_SCHEDULE.get(course.upper(), FALLBACK_SCHEDULE["ST"])
    return [
        {
            "race_no": rn,
            "race_time": estimate_race_time(race_date, course, rn),
            "race_time_str": estimate_race_time(race_date, course, rn).strftime("%H:%M") if estimate_race_time(race_date, course, rn) else "??:??",
            "time_source": "估算(离线)",
            "race_name": "",
            "entries_count": 0,
        }
        for rn in range(1, sched["max_races"] + 1)
    ]


def already_predicted(race_date: str, race_no: int) -> bool:
    pred_dir = PROJECT_ROOT / "data" / "predictions"
    if not pred_dir.exists():
        return False
    prefix = f"{race_date}_R{race_no}_"
    for f in pred_dir.iterdir():
        if f.name.startswith(prefix) and f.suffix == ".json":
            mtime = datetime.fromtimestamp(f.stat().st_mtime, tz=HKT)
            if (now_hkt() - mtime).total_seconds() < 1800:  # 30分钟
                eprint(f"  R{race_no} 30分钟内已有预测, 跳过")
                return True
    return False


def predict_single_race(race_date: str, course: str, race_no: int) -> bool:
    from src.hkjc_agent.analyzer import predict_race

    eprint(f"\n{'='*40}")
    eprint(f"预测: {race_date} {course} R{race_no}  {now_hkt().strftime('%H:%M:%S')}")
    eprint(f"{'='*40}")

    try:
        race, analysis, odds, result = predict_race(
            race_date=race_date,
            course=course,
            race_no=race_no,
            odds_source="stheadline",
            refresh_racecard=True,
            fetch_tips=True,
            save=True,
        )
    except Exception as exc:
        eprint(f"  预测失败: {exc}")
        return False

    scores = [
        {
            "horse_no": h.horse_no, "horse_name": h.horse_name,
            "win_score": h.win_score, "place_score": h.place_score,
            "value_score": h.value_score, "risk_score": h.risk_score,
            "short_reason": h.short_reason,
        }
        for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
    ]

    for i, s in enumerate(scores[:4]):
        tag = ["*", " ", " ", " "][i]
        eprint(f"  {tag} {i+1}. {s['horse_no']}号 {s['horse_name']}  {s['win_score']}分")

    # ── 位置Q 配对推荐 ──
    qp_rec = analysis.qp_recommendation
    if qp_rec:
        banker = qp_rec.get("banker") or {}
        top_pairs = qp_rec.get("top_pairs") or []
        if banker:
            eprint(f"\n  ── 位置Q ──")
            eprint(f"  首选胆: {banker['horse_no']}号 {banker['horse_name']} (入位分 {banker['place_score']})")
            for j, p in enumerate(top_pairs[:3]):
                eprint(f"    {j+1}. {p.horse_a}+{p.horse_b} ({p.name_a}+{p.name_b})  {p.qp_score}分  {p.reason}")

    return True


def prefetch_racecards(race_date: str, course: str, race_list: list[dict]) -> int:
    """赛前一天预缓存所有排位表, 确保赛日有本地缓存兜底。"""
    from src.hkjc_agent.scrapers.racecard import fetch_racecard

    eprint(f"\n预缓存排位表: {race_date} {course}")
    cached = 0
    for r in race_list:
        rn = r["race_no"]
        time_str = r["race_time_str"]
        src = r["time_source"]
        try:
            race = fetch_racecard(race_date, course, rn, refresh=True)
            n = len(race.entries)
            eprint(f"  R{rn} ({time_str} {src}): {n}匹马 ✓")
            cached += 1
        except Exception as exc:
            eprint(f"  R{rn} ({time_str}): 失败 - {exc}")
    eprint(f"预缓存完成: {cached}/{len(race_list)} 场")
    return cached


def main():
    _ensure_utf8()
    parser = argparse.ArgumentParser(description="赛前15分钟自动预测")
    parser.add_argument("--date", "-d", help="赛日 YYYY-MM-DD")
    parser.add_argument("--course", "-c", default="ST", help="马场 ST/HV")
    parser.add_argument("--force", action="store_true", help="强制重新预测")
    parser.add_argument("--today", action="store_true", help="自动检测今天的赛日")
    parser.add_argument("--window", type=int, default=5, help="开跑前窗口(分钟)")
    parser.add_argument("--race", type=int, help="只预测指定场次")
    parser.add_argument("--dry-run", action="store_true", help="只显示,不实际跑")
    parser.add_argument("--prefetch", action="store_true", help="预缓存排位表(赛前晚跑)")
    parser.add_argument("--tomorrow", action="store_true", help="对明天操作(配合 --prefetch 使用)")

    args = parser.parse_args()

    if args.tomorrow:
        race_date = (now_hkt() + timedelta(days=1)).strftime("%Y-%m-%d")
        hour = now_hkt().hour
        # 明天的话根据当前时间猜马场: 周六晚→明天周日沙田, 周二晚→明天周三跑马地
        weekday = (now_hkt() + timedelta(days=1)).weekday()  # 0=Mon, 6=Sun
        if "--course" in sys.argv or "-c" in sys.argv:
            course = args.course
        elif weekday == 6:  # Sunday → ST
            course = "ST"
        elif weekday == 2:  # Wednesday → HV
            course = "HV"
        else:
            course = "ST"  # default
    elif args.today:
        race_date = now_hkt().strftime("%Y-%m-%d")
        hour = now_hkt().hour
        # 如果用户明确传了 --course，尊重用户选择；否则按时段自动判断
        if "--course" in sys.argv or "-c" in sys.argv:
            course = args.course
        elif 18 <= hour <= 23:
            course = "HV"
        else:
            course = "ST"
    else:
        race_date = args.date or now_hkt().strftime("%Y-%m-%d")
        course = args.course

    # ── 获取场次 (含真实 race_time) ──
    if args.race:
        rt = estimate_race_time(race_date, course, args.race)
        race_list = [{
            "race_no": args.race,
            "race_time": rt,
            "race_time_str": rt.strftime("%H:%M") if rt else "??:??",
            "time_source": "手动指定",
            "race_name": "",
            "entries_count": 0,
        }]
    else:
        race_list = discover_today_races(race_date, course)

    if not race_list:
        eprint("未找到场次")
        return

    # 打印场次信息 (含时间来源)
    eprint(f"赛日: {race_date}  马场: {course}  窗口: {args.window}分钟")
    for r in race_list:
        src_tag = "" if r["time_source"] == "HKJC" else f" ({r['time_source']})"
        eprint(f"  R{r['race_no']}  {r['race_time_str']}{src_tag}  {r.get('race_name', '')}")

    # ── prefetch 模式 ──
    if args.prefetch:
        prefetch_racecards(race_date, course, race_list)
        return

    # ── 逐场判断 + 预测 ──
    predicted = skipped = 0
    for r in race_list:
        race_no = r["race_no"]
        rt = r["race_time"]
        time_str = r["race_time_str"]

        if rt is None:
            eprint(f"  R{race_no}: 无法确定开跑时间, 跳过")
            skipped += 1
            continue

        if not args.force:
            if not is_near_start(rt, args.window):
                mins = (rt - now_hkt()).total_seconds() / 60
                if -5 <= mins <= args.window + 10:
                    eprint(f"  R{race_no} ({time_str}): 距开跑 {mins:.0f}分钟, 跳过")
                skipped += 1
                continue
            if already_predicted(race_date, race_no):
                skipped += 1
                continue

        if args.dry_run:
            eprint(f"  R{race_no} ({time_str}): [DRY RUN] 会在此刻预测")
            predicted += 1
            continue

        try:
            if predict_single_race(race_date, course, race_no):
                predicted += 1
        except Exception as exc:
            eprint(f"  R{race_no} 失败: {exc}")
            traceback.print_exc(file=sys.stderr)

    eprint(f"\n完成: 预测 {predicted} 场, 跳过 {skipped} 场")


if __name__ == "__main__":
    main()