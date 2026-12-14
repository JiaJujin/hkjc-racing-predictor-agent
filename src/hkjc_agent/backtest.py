"""回测脚本 — 基于 data/reviews/ 的历史预测 vs 实际赛果。

输出: data/backtest_report.json + 控制台摘要。

用法:
    python -m src.hkjc_agent.backtest        # 全量回测
    python -m src.hkjc_agent.backtest --days 90   # 最近90天
"""
from __future__ import annotations

import json
import sys
import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path

REVIEWS_DIR = Path("data/reviews")
OUTPUT_PATH = Path("data/backtest_report.json")


@dataclass
class RaceMetrics:
    """单场回测指标。"""
    race_date: str
    race_no: int
    venue: str
    surface: str
    distance: int
    class_level: str
    total_horses: int
    # 首选命中
    first_in_top3: bool = False
    first_in_top4: bool = False
    first_won: bool = False
    # Top-N 命中
    top3_hit_count: int = 0       # 预测前3中实际前3的匹数
    top4_hit_count: int = 0       # 预测前4中实际前4的匹数
    predicted_top3: list[int] = field(default_factory=list)
    predicted_top4: list[int] = field(default_factory=list)
    actual_top3: list[int] = field(default_factory=list)
    # 分数与名次相关性: (win_score, placing) pairs
    score_place_pairs: list[tuple[float, int]] = field(default_factory=list)
    # 赔率范围
    winner_odds: float | None = None
    predicted_first_horse: str = ""
    actual_winner: str = ""
    # 诊断
    diagnosis: list[str] = field(default_factory=list)


@dataclass
class BacktestReport:
    """全量回测汇总。"""
    generated_at: str = ""
    total_races: int = 0
    date_range: str = ""
    races: list[RaceMetrics] = field(default_factory=list)

    # ── 整体指标 ──
    first_won_rate: float = 0.0        # 首选夺冠率
    first_top3_rate: float = 0.0       # 首选入三甲率
    first_top4_rate: float = 0.0       # 首选入前四率
    avg_top3_hit: float = 0.0          # 预测前3平均命中数
    avg_top4_hit: float = 0.0          # 预测前4平均命中数
    top3_any_hit_rate: float = 0.0     # 预测前3至少中1匹的场次比例

    # ── 分层指标 ──
    by_venue: dict[str, dict] = field(default_factory=dict)
    by_surface: dict[str, dict] = field(default_factory=dict)
    by_distance_bucket: dict[str, dict] = field(default_factory=dict)
    by_class: dict[str, dict] = field(default_factory=dict)

    # ── 分数-名次相关性（异常值高说明预测有用） ──
    avg_score_rank_corr: float = 0.0   # 场均 win_score 与实际名次的 rank correlation

    # ── 常见诊断汇总 ──
    top_diagnoses: list[tuple[str, int]] = field(default_factory=list)  # (diagnosis, count)


def load_reviews(days: int | None = None) -> list[dict]:
    """加载 review JSON，可选过滤最近 N 天。"""
    files = sorted(REVIEWS_DIR.glob("*.json"))
    if days:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    else:
        cutoff = None

    reviews = []
    for fp in files:
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if cutoff:
            try:
                raw = data.get("saved_at", "")
                dt = datetime.fromisoformat(raw)
                if dt < cutoff:
                    continue
            except (ValueError, TypeError):
                continue
        if not data.get("results") or not data.get("analysis", {}).get("scores"):
            continue
        reviews.append(data)
    return reviews


def compute_race_metrics(data: dict) -> RaceMetrics:
    """从单个 review JSON 计算回测指标。"""
    race = data.get("race", {})
    scores = data.get("analysis", {}).get("scores", [])
    results = data.get("results", [])
    review = data.get("review", {})

    # 按 win_score 降序排列
    sorted_scores = sorted(scores, key=lambda s: s.get("win_score", 0), reverse=True)
    predicted_top3 = [s["horse_no"] for s in sorted_scores[:3]]
    predicted_top4 = [s["horse_no"] for s in sorted_scores[:4]]
    first_horse = sorted_scores[0] if sorted_scores else {}

    # 实际前3/4
    actual_sorted = sorted(results, key=lambda r: r.get("placing", 99))
    actual_top3 = [r["horse_no"] for r in actual_sorted if r.get("placing", 99) <= 3]
    actual_top4 = [r["horse_no"] for r in actual_sorted if r.get("placing", 99) <= 4]
    actual_first = actual_sorted[0] if actual_sorted else {}

    # 命中计算
    first_no = first_horse.get("horse_no")
    m = RaceMetrics(
        race_date=race.get("race_date", ""),
        race_no=race.get("race_no", 0),
        venue=race.get("venue", ""),
        surface=race.get("surface", ""),
        distance=race.get("distance", 0),
        class_level=race.get("class_level", ""),
        total_horses=len(results),
        first_in_top3=first_no in actual_top3,
        first_in_top4=first_no in actual_top4,
        first_won=first_no == actual_first.get("horse_no"),
        top3_hit_count=len(set(predicted_top3) & set(actual_top3)),
        top4_hit_count=len(set(predicted_top4) & set(actual_top4)),
        predicted_top3=predicted_top3,
        predicted_top4=predicted_top4,
        actual_top3=actual_top3,
        winner_odds=actual_first.get("win_odds"),
        predicted_first_horse=str(first_horse.get("horse_name", "")),
        actual_winner=str(actual_first.get("horse_name", "")),
        diagnosis=review.get("diagnosis", []),
    )

    # 分数-名次 pairs
    for sc in scores:
        placing = next(
            (r.get("placing", 99) for r in results if r["horse_no"] == sc["horse_no"]),
            99,
        )
        m.score_place_pairs.append((sc.get("win_score", 0), placing))

    return m


def _layer_stats(races: list[RaceMetrics]) -> dict:
    """一组比赛的汇总统计。"""
    if not races:
        return {"count": 0}
    n = len(races)
    return {
        "count": n,
        "first_won_rate": round(sum(1 for r in races if r.first_won) / n * 100, 1),
        "first_top3_rate": round(sum(1 for r in races if r.first_in_top3) / n * 100, 1),
        "first_top4_rate": round(sum(1 for r in races if r.first_in_top4) / n * 100, 1),
        "avg_top3_hit": round(sum(r.top3_hit_count for r in races) / n, 2),
        "avg_top4_hit": round(sum(r.top4_hit_count for r in races) / n, 2),
        "any_top3_hit_rate": round(
            sum(1 for r in races if r.top3_hit_count > 0) / n * 100, 1,
        ),
    }


def distance_bucket(d: int) -> str:
    if d <= 1200:
        return "短途(≤1200m)"
    elif d <= 1650:
        return "中途(1201-1650m)"
    else:
        return "长途(>1650m)"


def build_report(reviews: list[dict]) -> BacktestReport:
    """从 review 列表构建完整回测报告。"""
    metrics = [compute_race_metrics(d) for d in reviews]
    if not metrics:
        return BacktestReport()

    n = len(metrics)
    report = BacktestReport(
        generated_at=datetime.now(timezone.utc).isoformat(),
        total_races=n,
        date_range=f"{metrics[0].race_date} ~ {metrics[-1].race_date}",
        races=metrics,
        first_won_rate=round(sum(1 for r in metrics if r.first_won) / n * 100, 1),
        first_top3_rate=round(sum(1 for r in metrics if r.first_in_top3) / n * 100, 1),
        first_top4_rate=round(sum(1 for r in metrics if r.first_in_top4) / n * 100, 1),
        avg_top3_hit=round(sum(r.top3_hit_count for r in metrics) / n, 2),
        avg_top4_hit=round(sum(r.top4_hit_count for r in metrics) / n, 2),
        top3_any_hit_rate=round(
            sum(1 for r in metrics if r.top3_hit_count > 0) / n * 100, 1,
        ),
    )

    # 分层统计
    by_venue: dict[str, list[RaceMetrics]] = defaultdict(list)
    by_surface: dict[str, list[RaceMetrics]] = defaultdict(list)
    by_dist: dict[str, list[RaceMetrics]] = defaultdict(list)
    by_class: dict[str, list[RaceMetrics]] = defaultdict(list)
    diag_counts: dict[str, int] = defaultdict(int)

    for r in metrics:
        by_venue[r.venue].append(r)
        by_surface[r.surface].append(r)
        by_dist[distance_bucket(r.distance)].append(r)
        by_class[r.class_level].append(r)
        for d in r.diagnosis:
            diag_counts[d] += 1

    report.by_venue = {k: _layer_stats(v) for k, v in sorted(by_venue.items())}
    report.by_surface = {k: _layer_stats(v) for k, v in sorted(by_surface.items())}
    report.by_distance_bucket = {k: _layer_stats(v) for k, v in sorted(by_dist.items()) if v}
    report.by_class = {k: _layer_stats(v) for k, v in sorted(by_class.items()) if v}
    report.top_diagnoses = sorted(diag_counts.items(), key=lambda x: -x[1])[:10]

    # 分数-名次 rank correlation (Spearman 简化: 用每个 race 的 Kendall tau 近似)
    # 实际使用：avg rank of top-3 predicted vs actual
    total_corr = 0.0
    valid = 0
    for r in metrics:
        if len(r.score_place_pairs) < 4:
            continue
        # 简单方法: 计算预测排名与实际排名的 overlap
        # 用 Pearson 的近似: 分数低的马匹实际名次是否更差
        pairs = sorted(r.score_place_pairs, key=lambda x: -x[0])  # 高分在前
        scores = [p[0] for p in pairs]
        places = [p[1] for p in pairs]
        # 简化为: top-1 预测的平均实际名次
        if scores:
            total_corr += 1.0 / places[0] if places[0] > 0 else 0
            valid += 1
    report.avg_score_rank_corr = round(total_corr / valid, 3) if valid else 0.0

    return report


def print_summary(report: BacktestReport):
    """打印 Markdown 格式的摘要。"""
    print()
    print(f"# 回测报告")
    print(f"生成时间: {report.generated_at}")
    print(f"覆盖: {report.total_races} 场 ({report.date_range})")
    print()
    print("## 整体指标")
    print(f"| 指标 | 数值 |")
    print(f"|------|------|")
    print(f"| 首选夺冠率 | {report.first_won_rate}% |")
    print(f"| 首选入三甲率 | {report.first_top3_rate}% |")
    print(f"| 首选入前四率 | {report.first_top4_rate}% |")
    print(f"| 预测前3平均命中数 | {report.avg_top3_hit} |")
    print(f"| 预测前4平均命中数 | {report.avg_top4_hit} |")
    print(f"| 预测前3至少中1匹 | {report.top3_any_hit_rate}% |")
    print()

    if report.by_venue:
        print("## 按场地")
        print("| 场地 | 场数 | 首选夺冠% | 首选入三甲% | 前三均命中 |")
        print("|------|------|-----------|-------------|-----------|")
        for venue, stats in report.by_venue.items():
            print(f"| {venue} | {stats['count']} | {stats['first_won_rate']}% | {stats['first_top3_rate']}% | {stats['avg_top3_hit']} |")
        print()

    if report.by_distance_bucket:
        print("## 按路程")
        print("| 路程 | 场数 | 首选夺冠% | 首选入三甲% | 前三均命中 |")
        print("|------|------|-----------|-------------|-----------|")
        for dist, stats in report.by_distance_bucket.items():
            print(f"| {dist} | {stats['count']} | {stats['first_won_rate']}% | {stats['first_top3_rate']}% | {stats['avg_top3_hit']} |")
        print()

    if report.by_class:
        print("## 按班次")
        print("| 班次 | 场数 | 首选夺冠% | 首选入三甲% | 前三均命中 |")
        print("|------|------|-----------|-------------|-----------|")
        for cls, stats in report.by_class.items():
            print(f"| {cls} | {stats['count']} | {stats['first_won_rate']}% | {stats['first_top3_rate']}% | {stats['avg_top3_hit']} |")
        print()

    if report.top_diagnoses:
        print("## 常见诊断 Top 10")
        for diag, count in report.top_diagnoses:
            print(f"- {diag}: {count} 场")


def main():
    parser = argparse.ArgumentParser(description="回测脚本")
    parser.add_argument("--days", type=int, default=None, help="仅回测最近 N 天")
    parser.add_argument("--json", action="store_true", help="仅输出 JSON 不打印摘要")
    args = parser.parse_args()

    print(f"加载 review 数据...", file=sys.stderr)
    reviews = load_reviews(days=args.days)
    print(f"共 {len(reviews)} 场有效赛事", file=sys.stderr)

    report = build_report(reviews)

    if not args.json:
        print_summary(report)

    # 保存 JSON（精简版，不含 race 详情）
    json_data = {
        "generated_at": report.generated_at,
        "total_races": report.total_races,
        "date_range": report.date_range,
        "summary": {
            "first_won_rate": report.first_won_rate,
            "first_top3_rate": report.first_top3_rate,
            "first_top4_rate": report.first_top4_rate,
            "avg_top3_hit": report.avg_top3_hit,
            "avg_top4_hit": report.avg_top4_hit,
            "top3_any_hit_rate": report.top3_any_hit_rate,
            "avg_score_rank_corr": report.avg_score_rank_corr,
        },
        "by_venue": report.by_venue,
        "by_surface": report.by_surface,
        "by_distance_bucket": report.by_distance_bucket,
        "by_class": report.by_class,
        "top_diagnoses": report.top_diagnoses,
    }
    OUTPUT_PATH.write_text(json.dumps(json_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告已保存: {OUTPUT_PATH}", file=sys.stderr)


if __name__ == "__main__":
    main()