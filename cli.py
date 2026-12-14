from __future__ import annotations

"""CLI bridge for HKJC Agent — usable from any chat/terminal.

Usage:
  python cli.py meetings [--days 14] [--refresh] [--json]
  python cli.py races [--date YYYY-MM-DD] [--course ST|HV] [--json]
  python cli.py analyze --race N [--date YYYY-MM-DD] [--course ST|HV]
                [--llm haiou|openai|legacy] [--refresh] [--json]
  python cli.py quick <json_file> [--llm haiou|openai|legacy] [--json]
  python cli.py cache-list

--llm haiou   → 输出结构化 JSON，由海鸥 AI 润色（$0）
--llm openai  → 调用 OpenAI API 生成报告（需 OPENAI_API_KEY）
--llm legacy  → 旧版模板填空报告（默认）
--json         → 输出纯 JSON（方便程序化消费）
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from src.hkjc_agent.analyzer import analyze_race
from src.hkjc_agent.models import Race
from src.hkjc_agent.report import generate_report as legacy_report
from src.hkjc_agent.report_llm import generate_report as llm_report
from src.hkjc_agent.scrapers.odds import fetch_odds, load_cached_odds, odds_cache_status
from src.hkjc_agent.scrapers.racecard import (
    discover_race_meetings,
    fetch_race_list,
    fetch_racecard,
)


def _ensure_utf8() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def _print_or_json(data: dict | list | str, as_json: bool) -> None:
    """Print data as JSON or plain text."""
    _ensure_utf8()
    if as_json:
        if isinstance(data, str):
            print(json.dumps({"text": data}, ensure_ascii=False, indent=2))
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data)


# ---------------------------------------------------------------------------
# subcommands
# ---------------------------------------------------------------------------

def cmd_meetings(args: argparse.Namespace) -> None:
    days = getattr(args, "days", 14)
    eprint(f"查询未来 {days} 天 HKJC 赛事...")

    try:
        data = discover_race_meetings(refresh=args.refresh, days_ahead=days)
    except Exception as exc:
        _print_or_json({"error": str(exc), "meetings": []}, args.json)
        sys.exit(1)

    meetings = data.get("meetings") or []
    result = {
        "meetings": meetings,
        "source_status": data.get("source_status", ""),
    }

    if args.json:
        _print_or_json(result, True)
        return

    if not meetings:
        print("未找到即将举行的赛事。")
        return
    for m in meetings:
        rd = m.get("race_date") or "?"
        venue = m.get("course_label") or m.get("course") or "?"
        count = m.get("race_count") or "?"
        print(f"  {rd}  {venue}  ({count} 场)")
    if data.get("source_status"):
        print(f"\n({data['source_status']})")


def cmd_races(args: argparse.Namespace) -> None:
    race_date = args.date or date.today().isoformat()
    course = args.course or "ST"
    eprint(f"读取 {race_date} {course} 赛事列表...")

    try:
        data = fetch_race_list(refresh=args.refresh, race_date=race_date, course=course)
    except Exception as exc:
        _print_or_json({"error": str(exc), "races": []}, args.json)
        sys.exit(1)

    races = data.get("races") or []
    result = {
        "race_date": race_date,
        "course": course,
        "races": races,
        "source_status": data.get("source_status", ""),
    }

    if args.json:
        _print_or_json(result, True)
        return

    if not races:
        print("未找到赛事。")
        return
    for r in races:
        rn = r.get("race_no") or "?"
        rname = r.get("race_name") or ""
        dist = r.get("distance") or "?"
        cls = r.get("class_level") or ""
        print(f"  R{rn}  {dist}米  {cls}  {rname}")
    if data.get("source_status"):
        print(f"\n({data['source_status']})")


def cmd_analyze(args: argparse.Namespace) -> None:
    race_date = args.date or date.today().isoformat()
    course = args.course or "ST"
    race_no = args.race
    llm_mode = getattr(args, "llm", "legacy")

    # ── step 1: scrape race card ──
    eprint(f"抓取 {race_date} {course} R{race_no} 排位...")
    race, scrape_status = _safe_scrape_racecard(race_date, course, race_no, args.refresh)

    # ── step 2: fetch odds ──
    eprint(f"已读取 {len(race.entries)} 匹参赛马。获取赔率...")
    odds = _safe_fetch_odds(race_date, course, race_no)
    if not odds.is_available:
        # Try on.cc as fallback
        try:
            from src.hkjc_agent.scrapers.oncc_odds import fetch_oncc_odds
            oncc = fetch_oncc_odds(race_no)
            if oncc:
                odds_data = type('odds', (), {'is_available': True, 'source_status': f'东方日报马经 on.cc ({len(oncc)}匹马)', 'win': {}, 'place': {}})()
                for hn, o in oncc.items():
                    odds_data.win[hn] = o['win']
                    odds_data.place[hn] = o['place']
                odds = odds_data
                eprint(f"已从 on.cc 获取 {len(oncc)} 匹马赔率")
        except Exception:
            pass
    if odds.is_available:
        for horse in race.entries:
            if horse.horse_no in odds.win:
                horse.win_odds = odds.win[horse.horse_no]
            if horse.horse_no in odds.place:
                horse.place_odds = odds.place[horse.horse_no]
            baseline = getattr(odds, 'baseline_win', None) or {}
            if horse.horse_no in baseline:
                horse._baseline_odds = baseline[horse.horse_no]

    # ── step 2.4: manual odds input (when GraphQL is blocked) ──
    manual_odds = getattr(args, "odds", None)
    if manual_odds:
        parsed = _parse_manual_odds(manual_odds)
        if parsed:
            for horse in race.entries:
                if horse.horse_no in parsed:
                    horse.win_odds = parsed[horse.horse_no]
            eprint(f"已手动套用 {len(parsed)} 匹马赔率")
            odds = type('odds', (), {'is_available': True, 'source_status': '手动输入赔率'})()

# ── step 2.5: fetch trackwork (晨操+试闸) —— 回测显示负贡献，暂不参与评分 ──
    # try:
    #     from src.hkjc_agent.scrapers.trackwork_oncc import fetch_trackwork_oncc
    #     tw_data = fetch_trackwork_oncc(race_no)
    #     ...

    # ── step 2.6: fetch vet records ──
    try:
        from src.hkjc_agent.scrapers.vet_records import fetch_vet_records, vet_risk_score
        vet_data = fetch_vet_records(race_date, course, race_no)
        if vet_data:
            for horse in race.entries:
                horse._vet_risk_score = vet_risk_score(horse.horse_no, vet_data)
            eprint(f"已获取 {len(vet_data)} 匹马兽医记录")
    except Exception:
        pass

    # ── step 2.7: load advanced stats (weight change, jockey/trainer form) ──
    try:
        import json
        stats_path = Path("data/advanced_stats.json")
        if stats_path.exists():
            stats = json.loads(stats_path.read_text(encoding="utf-8"))
            for horse in race.entries:
                key = f"{race_date}_{race_no}_{horse.horse_no}"
                s = stats.get(key, {})
                if s.get("weight_change") is not None:
                    horse._weight_change = s["weight_change"]
                if s.get("jockey_win_rate_14d") is not None:
                    horse._jockey_win_rate = s["jockey_win_rate_14d"]
                if s.get("trainer_win_rate_14d") is not None:
                    horse._trainer_win_rate = s["trainer_win_rate_14d"]
            eprint("已加载进阶数据（体重变化/骑师状态/马房状态）")
    except Exception:
        pass

    # ── step 2.8: 名家贴士 ──
    tips_info = {}
    try:
        from src.hkjc_agent.scrapers.tips_consensus import fetch_tips_consensus
        name_map = {e.horse_no: e.horse_name for e in race.entries}
        tips_info = fetch_tips_consensus(name_map)
        if tips_info:
            tipped = [f"{hn}号({info['tipsters'][0]})" for hn, info in sorted(tips_info.items())]
            eprint(f"名家贴士: {', '.join(tipped)}")
            for hn in tips_info:
                for e in race.entries:
                    if e.horse_no == hn:
                        e._tips_bonus = 2
                        break
    except Exception:
        pass

    # ── step 3: analyze ──
    eprint("分析中...")
    analysis = analyze_race(race)

    # ── step 4: generate report ──
    report = llm_report(analysis, provider=llm_mode)

    # ── step 5: output ──
    if args.json:
        _emit_json(report, race_date, course, race_no, scrape_status, odds, llm_mode)
    else:
        if llm_mode == "haiou":
            # haiou mode: dump the payload as JSON for AI to consume
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(report)
            print(f"\n排位来源：{scrape_status}")
            print(f"赔率来源：{odds.source_status}")


def cmd_quick(args: argparse.Namespace) -> None:
    _ensure_utf8()
    llm_mode = getattr(args, "llm", "legacy")
    path = Path(args.file)
    if not path.exists():
        _print_or_json({"error": f"文件不存在：{path}"}, args.json)
        sys.exit(1)

    race = Race.from_dict(json.loads(path.read_text(encoding="utf-8")))
    analysis = analyze_race(race)
    report = llm_report(analysis, provider=llm_mode)

    if args.json:
        result = {"mode": llm_mode}
        if isinstance(report, dict):
            result.update(report)
        else:
            result["report"] = report
        _print_or_json(result, True)
    elif llm_mode == "haiou":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(report)


def cmd_cache_list(args: argparse.Namespace) -> None:
    """List cached race cards and odds."""
    cache_dir = Path("data/cache")
    result = {"racecards": [], "odds": []}

    racecard_dir = cache_dir / "racecards"
    if racecard_dir.exists():
        result["racecards"] = sorted(
            [p.name for p in racecard_dir.glob("*.html")], reverse=True
        )[:20]

    odds_dir = cache_dir / "odds"
    if odds_dir.exists():
        result["odds"] = sorted(
            [p.name for p in odds_dir.glob("*.json")], reverse=True
        )[:20]

    if args.json:
        _print_or_json(result, True)
        return

    print("已缓存的排位表：")
    for name in result["racecards"]:
        print(f"  {name}")
    print(f"\n已缓存的赔率：")
    for name in result["odds"]:
        print(f"  {name}")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def eprint(msg: str) -> None:
    """Print to stderr so it doesn't pollute JSON stdout."""
    print(msg, file=sys.stderr)


def _safe_scrape_racecard(
    race_date: str, course: str, race_no: int, refresh: bool
) -> tuple[Race, str]:
    """Scrape racecard with fallback to cache."""
    try:
        race = fetch_racecard(race_date, course, race_no, refresh=refresh)
        cached = getattr(race, "cached", False)
        status = "已使用本地缓存" if cached else "已从 HKJC 官网抓取"
        return race, status
    except Exception as exc:
        # Try without refresh (use cache)
        try:
            race = fetch_racecard(race_date, course, race_no, refresh=False)
            return race, f"官网连接失败({exc.__class__.__name__})，已降级使用本地缓存"
        except Exception:
            raise RuntimeError(f"抓取失败且无本地缓存：{exc}") from exc


def _safe_fetch_odds(race_date: str, course: str, race_no: int):
    """Fetch odds with fallback to cache. 优先星岛(有初盘基线)."""
    try:
        return fetch_odds(race_date, course, race_no, source="stheadline")
    except Exception:
        try:
            return fetch_odds(race_date, course, race_no, source="auto")
        except Exception:
            return load_cached_odds(race_date, course, race_no)


def _emit_json(
    report: str | dict,
    race_date: str,
    course: str,
    race_no: int,
    scrape_status: str,
    odds,
    llm_mode: str,
) -> None:
    """Output JSON format."""
    result = {
        "race_date": race_date,
        "course": course,
        "race_no": race_no,
        "llm_mode": llm_mode,
        "scrape_status": scrape_status,
        "odds_status": odds.source_status,
    }
    if isinstance(report, dict):
        result.update(report)
    else:
        result["report"] = report
    print(json.dumps(result, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="hkjc",
        description="HKJC 赛马分析智能体 CLI",
    )
    sub = parser.add_subparsers(dest="command")

    # ── meetings ──
    p_meet = sub.add_parser("meetings", help="列出未来赛日")
    p_meet.add_argument("--days", type=int, default=14)
    p_meet.add_argument("--refresh", action="store_true")
    p_meet.add_argument("--json", action="store_true")

    # ── races ──
    p_races = sub.add_parser("races", help="列出某赛日场次")
    p_races.add_argument("--date")
    p_races.add_argument("--course", default="ST")
    p_races.add_argument("--refresh", action="store_true")
    p_races.add_argument("--json", action="store_true")

    # ── analyze ──
    p_analyze = sub.add_parser("analyze", help="抓取并分析某场比赛")
    p_analyze.add_argument("--date")
    p_analyze.add_argument("--course", default="ST")
    p_analyze.add_argument("--race", type=int, required=True)
    p_analyze.add_argument("--llm", default="legacy", choices=["haiou", "openai", "legacy"])
    p_analyze.add_argument("--odds", help="手动输入赔率: '1 5.2 2 12 3 8.5 ...' 或文件路径")
    p_analyze.add_argument("--refresh", action="store_true")
    p_analyze.add_argument("--json", action="store_true")

    # ── quick ──
    p_quick = sub.add_parser("quick", help="从 JSON 文件快速分析")
    p_quick.add_argument("file")
    p_quick.add_argument("--llm", default="legacy", choices=["haiou", "openai", "legacy"])
    p_quick.add_argument("--json", action="store_true")

    # ── cache-list ──
    p_cache = sub.add_parser("cache-list", help="查看本地缓存")
    p_cache.add_argument("--json", action="store_true")

    args = parser.parse_args()

    dispatch = {
        "meetings": cmd_meetings,
        "races": cmd_races,
        "analyze": cmd_analyze,
        "quick": cmd_quick,
        "cache-list": cmd_cache_list,
    }

    handler = dispatch.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()


def _parse_manual_odds(odds_str: str) -> dict[int, float]:
    """Parse manual odds input. Accepts:
    - '1 5.2 2 12 3 8.5 ...' (alternating horse_no, odds)
    - '1=5.2,2=12,3=8.5'
    - A file path containing one of the above
    """
    text = odds_str.strip()
    p = Path(text)
    if p.exists() and p.is_file():
        text = p.read_text(encoding="utf-8").strip()
    result: dict[int, float] = {}
    parts = text.replace("=", " ").replace(",", " ").replace("\n", " ").split()
    if len(parts) >= 2 and len(parts) % 2 == 0:
        for i in range(0, len(parts), 2):
            try:
                result[int(parts[i])] = float(parts[i + 1])
            except (ValueError, IndexError):
                continue
    return result


if __name__ == "__main__":
    main()