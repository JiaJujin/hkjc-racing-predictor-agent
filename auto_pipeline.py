#!/usr/bin/env python
"""全自动赛马预测→监控→复盘→天喜兜底 流水线。

方案C: 实时轮询HKJC赛果 + 天喜数据库第二天兜底补漏

用法:
  # 完整流程: 先预测全部场次，然后监控赛果自动复盘
  python auto_pipeline.py predict --date 2026-10-01 --course ST

  # 只监控已预测的场次 (赛马日跑)
  python auto_pipeline.py monitor --date 2026-10-01 --course ST

  # 天喜兜底: 补漏没复盘的场次 (赛后第二天跑)
  python auto_pipeline.py tianxi-backfill --date 2026-10-01

  # 一键全流程 (预测 + 监控 + 天喜兜底)
  python auto_pipeline.py full --date 2026-10-01 --course ST

  # 复盘完成后可选调优权重
  python auto_pipeline.py tune

流程:
  赛前:   predict  → 分析所有场次 → 保存到 predictions/
  赛中:   monitor  → 每5分钟轮询HKJC赛果 → 出赛果立刻复盘 → reviews/
  赛后:   tianxi-backfill → 用天喜数据补漏 → reviews/
  调优:   tune     → 用最新reviews更新scoring_weights.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))
os.chdir(PROJECT_ROOT)  # 确保 data/predictions/ 等相对路径正确


def _ensure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def eprint(msg: str) -> None:
    print(msg, file=sys.stderr)


# ============================================================
# Phase 1: 预测
# ============================================================

def cmd_predict(args: argparse.Namespace) -> list[dict]:
    """分析所有场次并保存预测"""
    from src.hkjc_agent.scrapers.racecard import fetch_race_list
    from src.hkjc_agent.analyzer import predict_race

    race_date = args.date
    course = args.course

    eprint(f"\n{'='*50}")
    eprint(f"Phase 1: 预测 - {race_date} {course}")
    eprint(f"{'='*50}")

    # 获取当日场次列表
    eprint("抓取场次列表...")
    try:
        raw = fetch_race_list(race_date, course)
        if isinstance(raw, dict) and "meetings" in raw:
            meetings = raw["meetings"]
            race_list = []
            for m in meetings:
                for r in m.get("races", []):
                    race_list.append(r["race_no"])
        else:
            race_list = raw if isinstance(raw, list) else []
    except Exception as exc:
        eprint(f"场次列表抓取失败: {exc}")
        if args.races:
            race_list = list(range(args.races[0], args.races[1] + 1))
        else:
            eprint("请用 --races 1 11 指定场次范围")
            return []

    if args.races:
        race_list = [n for n in race_list if args.races[0] <= n <= args.races[1]]

    eprint(f"共 {len(race_list)} 场: {race_list}")

    saved = []
    for race_no in race_list:
        eprint(f"\n--- 第{race_no}场 ---")
        try:
            race, analysis, odds, result = predict_race(
                race_date=race_date,
                course=course,
                race_no=race_no,
                odds_source=args.odds_source,
                refresh_racecard=args.refresh,
                fetch_tips=False,
                save=True,
            )
            scores = [
                {
                    "horse_no": h.horse_no, "horse_name": h.horse_name,
                    "win_score": h.win_score, "place_score": h.place_score,
                    "value_score": h.value_score, "risk_score": h.risk_score,
                    "positive_tags": h.positive_tags, "risk_tags": h.risk_tags,
                    "short_reason": h.short_reason,
                }
                for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
            ]
            saved.append({"race_no": race_no, "filename": result["filename"], "scores": scores})
        except Exception as exc:
            eprint(f"  预测失败: {exc}, 跳过")

    eprint(f"\n共保存 {len(saved)} 场预测")
    return saved


# ============================================================
# Phase 2: 监控HKJC赛果 + 复盘
# ============================================================

def cmd_monitor(args: argparse.Namespace) -> None:
    """轮询HKJC赛果页面, 出结果就复盘"""
    from src.hkjc_agent.scrapers.results import fetch_results
    from src.hkjc_agent.review import review_prediction
    from src.hkjc_agent.storage import list_predictions, load_prediction, save_review, list_reviews

    race_date = args.date
    course = args.course

    eprint(f"\n{'='*50}")
    eprint(f"Phase 2: 实时监控HKJC赛果 - {race_date} {course}")
    eprint(f"{'='*50}")

    # 加载所有预测
    all_preds = list_predictions(limit=100)
    preds = [p for p in all_preds if str(p.get("race_date", "")) == race_date]
    if not preds:
        eprint("没有找到该日期的预测，请先运行 predict")
        return

    # 加载已有复盘 (用于去重)
    all_reviews = list_reviews(limit=500)
    reviewed_keys = {
        (str(r.get("race_date")), str(r.get("race_no")))
        for r in all_reviews
    }

    pending = [p for p in preds if (str(p.get("race_date")), str(p.get("race_no"))) not in reviewed_keys]
    eprint(f"预测 {len(preds)} 场, 已复盘 {len(preds) - len(pending)} 场, 待监控 {len(pending)} 场")

    if not pending:
        eprint("全部已复盘!")
        return

    # 推断开跑时间 (每场间隔30分钟, 第1场13:00)
    FIRST_RACE_HOUR = args.first_race_hour or 13
    INTERVAL_MIN = args.race_interval or 30
    POLL_SEC = args.poll_interval or 300  # 默认5分钟
    MAX_WAIT_HOURS = args.max_wait or 4    # 最多等4小时
    WAIT_BEFORE_FIRST_POLL = args.wait_before or 900  # 开跑后等15分钟再开始查

    eprint(f"配置: 首场{FIRST_RACE_HOUR}:00, 间隔{INTERVAL_MIN}分钟, 轮询{POLL_SEC}秒, 最大等待{MAX_WAIT_HOURS}小时")

    start_time = time.time()
    max_end = start_time + MAX_WAIT_HOURS * 3600

    while pending and time.time() < max_end:
        for p in list(pending):
            race_no = int(p["race_no"])
            estimated_start = FIRST_RACE_HOUR * 60 + (race_no - 1) * INTERVAL_MIN + 15  # +15min缓冲

            now = datetime.now(timezone(timedelta(hours=8)))
            now_minutes = now.hour * 60 + now.minute

            if now_minutes < estimated_start:
                continue

            # 尝试抓赛果
            try:
                results, _source_status = fetch_results(race_date, course, race_no)
            except Exception:
                # 赛果还没出
                continue

            if not results:
                continue

            # 赛果出了! 跑复盘
            eprint(f"\n  R{race_no} 赛果已出! {len(results)} 匹马完赛, 头马: {results[0]['horse_no']}号 {results[0].get('horse_name','')}")

            try:
                pred = load_prediction(p["filename"])
            except Exception:
                eprint(f"  无法加载预测文件 {p['filename']}")
                pending.remove(p)
                continue

            scores = (pred.get("analysis") or {}).get("scores") or []
            review_data = review_prediction(scores, results)

            # 重建race信息
            race_info = pred.get("race") or {}
            race_info["race_date"] = race_date
            race_info["race_no"] = race_no

            save_review({
                "race": race_info,
                "analysis": pred.get("analysis") or {},
                "results": results,
                "review": review_data,
                "prediction_filename": p["filename"],
            })
            eprint(f"  复盘完成: {review_data['summary']}")
            pending.remove(p)

        if pending:
            remaining = [f"R{p['race_no']}" for p in pending]
            eprint(f"  等待中... 剩余 {len(pending)} 场: {', '.join(remaining)}")
            time.sleep(POLL_SEC)

    if pending:
        eprint(f"\n超时! 还有 {len(pending)} 场未复盘，明天用天喜补漏")
    else:
        eprint("\n全部复盘完成!")


# ============================================================
# Phase 3: 天喜兜底
# ============================================================

def cmd_tianxi_backfill(args: argparse.Namespace) -> None:
    """用天喜数据补漏未复盘的预测"""
    from src.hkjc_agent.review import review_prediction
    from src.hkjc_agent.storage import list_predictions, load_prediction, save_review, list_reviews

    race_date = args.date

    eprint(f"\n{'='*50}")
    eprint(f"Phase 3: 天喜兜底 - {race_date}")
    eprint(f"{'='*50}")

    # 加载天喜数据
    tianxi_dir = PROJECT_ROOT / "data" / "tianxi_raw"
    results_files = sorted(tianxi_dir.glob(f"results_{race_date}.csv"))
    dividends_files = sorted(tianxi_dir.glob(f"dividends_{race_date}.csv"))

    if not results_files:
        eprint(f"天喜中未找到 {race_date} 的赛果数据 (可能还没更新)")
        eprint(f"提示: 运行 python download_tianxi.py 拉取最新数据")
        return

    eprint(f"找到天喜赛果: {len(results_files)} 个文件")
    if dividends_files:
        eprint(f"找到天喜分红: {len(dividends_files)} 个文件")

    # 解析天喜赛果
    import csv
    tianxi_results: dict[int, list[dict]] = {}  # race_no → [results]
    for f in results_files:
        try:
            with open(f, encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    rn = int(row.get("race_no", 0))
                    if rn not in tianxi_results:
                        tianxi_results[rn] = []
                    tianxi_results[rn].append({
                        "placing": int(row.get("place", 0)),
                        "horse_no": int(row.get("horse_no", 0)),
                        "horse_name": row.get("horse_name", ""),
                        "jockey": row.get("jockey", ""),
                        "trainer": row.get("trainer", ""),
                        "draw": int(row.get("draw", 0) or 0),
                        "win_odds": float(row.get("win_odds", 0) or 0),
                    })
        except Exception as exc:
            eprint(f"  解析 {f.name} 失败: {exc}")

    eprint(f"解析出 {len(tianxi_results)} 场比赛的天喜赛果")

    # 加载预测和已有复盘
    all_preds = list_predictions(limit=200)
    preds = [p for p in all_preds if str(p.get("race_date", "")) == race_date]
    all_reviews = list_reviews(limit=500)
    reviewed_keys = {
        (str(r.get("race_date")), str(r.get("race_no")))
        for r in all_reviews
    }

    backfilled = 0
    for p in preds:
        race_no = int(p["race_no"])
        if (race_date, str(race_no)) in reviewed_keys:
            continue
        if race_no not in tianxi_results:
            eprint(f"  R{race_no}: 天喜无数据, 跳过")
            continue

        results = sorted(tianxi_results[race_no], key=lambda x: x["placing"])
        if not results:
            continue

        try:
            pred = load_prediction(p["filename"])
        except Exception:
            continue

        scores = (pred.get("analysis") or {}).get("scores") or []
        review_data = review_prediction(scores, results)

        race_info = pred.get("race") or {}
        race_info["race_date"] = race_date
        race_info["race_no"] = race_no

        save_review({
            "race": race_info,
            "analysis": pred.get("analysis") or {},
            "results": results,
            "review": review_data,
            "prediction_filename": p["filename"],
        })
        eprint(f"  R{race_no}: 天喜兜底完成! {review_data['summary']}")
        backfilled += 1

    eprint(f"\n天喜兜底完成: 补了 {backfilled} 场")


# ============================================================
# Phase 4: 调优权重
# ============================================================

def cmd_tune(args: argparse.Namespace) -> None:
    """用所有复盘数据重新调优评分权重"""
    from src.hkjc_agent.scoring_tuner import tune_weights

    eprint(f"\n{'='*50}")
    eprint(f"Phase 4: 调优评分权重")
    eprint(f"{'='*50}")

    tune_weights()
    eprint("权重调优完成! scoring_weights.json 已更新")


# ============================================================
# 全流程
# ============================================================

def cmd_full(args: argparse.Namespace) -> None:
    """一键全流程: 预测 + 监控 + 天喜兜底"""
    # Phase 1
    saved = cmd_predict(args)
    if not saved:
        eprint("没有成功预测，退出")
        return

    # Phase 2: 实时监控
    cmd_monitor(args)

    # Phase 3: 天喜兜底
    cmd_tianxi_backfill(args)

    # Phase 4: 调优(可选)
    if args.tune:
        cmd_tune(args)

    eprint("\n全流程完成!")
    print_stats(args)


def print_stats(args: argparse.Namespace) -> None:
    """打印复盘统计"""
    from src.hkjc_agent.storage import list_reviews

    race_date = args.date
    reviews = list_reviews(limit=500)
    day_reviews = [r for r in reviews if str(r.get("race_date", "")) == race_date]

    if not day_reviews:
        eprint("暂无复盘数据")
        return

    total = len(day_reviews)
    first_won = sum(1 for r in day_reviews if r.get("first_won"))
    first_top4 = sum(1 for r in day_reviews if r.get("first_top4"))
    avg_top4 = sum(r.get("top4_hit_count", 0) for r in day_reviews) / total if total else 0

    print(f"\n{'='*50}")
    print(f"  {race_date} 复盘统计 ({total}场)")
    print(f"{'='*50}")
    print(f"  首选头马率: {first_won}/{total} = {first_won/total*100:.1f}%")
    print(f"  首选入前四: {first_top4}/{total} = {first_top4/total*100:.1f}%")
    print(f"  平均前四命中: {avg_top4:.1f} 匹")
    print(f"{'='*50}")


# ============================================================
# CLI
# ============================================================

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="全自动赛马分析+复盘流水线")
    sub = parser.add_subparsers(dest="command", help="命令")

    # predict
    p_pred = sub.add_parser("predict", help="预测所有场次")
    p_pred.add_argument("--date", "-d", required=True, help="赛日 YYYY-MM-DD")
    p_pred.add_argument("--course", "-c", default="ST", help="马场 ST/HV")
    p_pred.add_argument("--odds-source", default="auto", help="赔率来源")
    p_pred.add_argument("--races", nargs=2, type=int, metavar=("FROM", "TO"), help="场次范围")
    p_pred.add_argument("--refresh", action="store_true", help="强制重新抓取")

    # monitor
    p_mon = sub.add_parser("monitor", help="监控赛果并复盘")
    p_mon.add_argument("--date", "-d", required=True, help="赛日 YYYY-MM-DD")
    p_mon.add_argument("--course", "-c", default="ST", help="马场")
    p_mon.add_argument("--first-race-hour", type=int, default=13, help="首场开跑小时 (默认13)")
    p_mon.add_argument("--race-interval", type=int, default=30, help="场次间隔分钟 (默认30)")
    p_mon.add_argument("--poll-interval", type=int, default=300, help="轮询间隔秒 (默认300)")
    p_mon.add_argument("--wait-before", type=int, default=900, help="开跑后等多久开始查 (默认900秒=15分钟)")
    p_mon.add_argument("--max-wait", type=int, default=5, help="最大等待小时 (默认5)")

    # tianxi-backfill
    p_tb = sub.add_parser("tianxi-backfill", help="天喜兜底补漏")
    p_tb.add_argument("--date", "-d", required=True, help="赛日 YYYY-MM-DD")

    # tune
    sub.add_parser("tune", help="用最新复盘数据调优权重")

    # full
    p_full = sub.add_parser("full", help="一键全流程")
    p_full.add_argument("--date", "-d", required=True, help="赛日 YYYY-MM-DD")
    p_full.add_argument("--course", "-c", default="ST", help="马场")
    p_full.add_argument("--odds-source", default="auto", help="赔率来源")
    p_full.add_argument("--races", nargs=2, type=int, metavar=("FROM", "TO"), help="场次范围")
    p_full.add_argument("--refresh", action="store_true", help="强制重新抓取")
    p_full.add_argument("--poll-interval", type=int, default=300, help="轮询间隔秒")
    p_full.add_argument("--max-wait", type=int, default=5, help="最大等待小时")
    p_full.add_argument("--tune", action="store_true", help="完成后调优权重")

    return parser.parse_args()


if __name__ == "__main__":
    _ensure_utf8()
    args = parse_args()

    if args.command == "predict":
        cmd_predict(args)
    elif args.command == "monitor":
        cmd_monitor(args)
    elif args.command == "tianxi-backfill":
        cmd_tianxi_backfill(args)
    elif args.command == "tune":
        cmd_tune(args)
    elif args.command == "full":
        cmd_full(args)
    else:
        print("请指定命令: predict | monitor | tianxi-backfill | tune | full")
        print("例: python auto_pipeline.py full --date 2026-10-01 --course ST")
        sys.exit(1)