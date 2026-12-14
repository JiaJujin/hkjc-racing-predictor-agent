"""
FastAPI 包装层 — HTTP API 调分析引擎。

三个端点:
  POST /analyze        → 完整分析
  POST /analyze/scores  → 只要评分（轻量，不跑报告生成）
  GET  /health          → 健康检查

启动: uvicorn src.hkjc_agent.scoring_api:app --port 5679
"""

from __future__ import annotations

import dataclasses
from typing import Any

try:
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
except ImportError:
    FastAPI = object
    CORSMiddleware = object

from .models import Race, HorseEntry
from .scoring import analyze_horse
from .report import generate_report
from .analyzer import analyze_race, predict_race
from .value_detector import detect_value
from .betting_advisor import recommend_bets

app = FastAPI(title="赛马分析引擎", version="4.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "engine": "direct",
        "version": "4.0",
    }


@app.post("/analyze")
def analyze(race_dict: dict) -> dict:
    """完整分析 — 直接调分析函数链。

    传入 Race JSON，返回 scores + report + value_detect + ranks 全套。
    """
    race = Race.from_dict(race_dict)
    has_odds = any(
        entry.win_odds is not None and entry.win_odds > 0
        for entry in race.entries
    )

    analysis = analyze_race(race)
    report = generate_report(analysis)

    value_result = {}
    if has_odds:
        value_result = detect_value(analysis.horse_analyses)

    return {
        "scores": [dataclasses.asdict(h) for h in analysis.horse_analyses],
        "report": report,
        "missing_fields": analysis.missing_fields,
        "race_context": analysis.race_context,
        "key_factors": analysis.key_factors,
        "pace_summary": analysis.pace_summary,
        "pace_beneficiaries": analysis.pace_beneficiaries,
        "pace_risks": analysis.pace_risks,
        "value_detect": value_result,
        "has_odds": has_odds,
    }


@app.post("/analyze/scores")
def scores_only(race_dict: dict) -> dict:
    """只要评分 — 不跑报告生成，适合批量/预览场景。"""
    race = Race.from_dict(race_dict)
    analyses = [analyze_horse(race, entry) for entry in race.entries]
    return {
        "scores": [
            {
                "horse_no": h.horse_no,
                "horse_name": h.horse_name,
                "win_score": h.win_score,
                "place_score": h.place_score,
                "value_score": h.value_score,
                "risk_score": h.risk_score,
                "positive_tags": h.positive_tags,
                "risk_tags": h.risk_tags,
                "short_reason": h.short_reason,
            }
            for h in analyses
        ],
        "count": len(analyses),
    }


@app.post("/analyze/value")
def value_only(race_dict: dict, scores: list[dict]) -> dict:
    """值博检测 — 对比评分排名 vs 赔率排名，找低估/高估马。"""
    from .models import HorseAnalysis

    analyses = [
        HorseAnalysis(
            horse_no=h["horse_no"],
            horse_name=h["horse_name"],
            win_score=h.get("win_score", 0),
            place_score=h.get("place_score", 0),
            value_score=h.get("value_score", 0),
            risk_score=h.get("risk_score", 0),
            positive_tags=h.get("positive_tags", []),
            risk_tags=h.get("risk_tags", []),
            short_reason=h.get("short_reason", ""),
        )
        for h in scores
    ]
    return detect_value(analyses)


@app.post("/analyze/bets")
def betting_plan(race_dict: dict, scores: list[dict]) -> dict:
    """投注建议 — 凯利公式 + 组合优化。"""
    race = Race.from_dict(race_dict)
    from .models import HorseAnalysis

    analyses = [
        HorseAnalysis(
            horse_no=h["horse_no"],
            horse_name=h["horse_name"],
            win_score=h.get("win_score", 0),
            place_score=h.get("place_score", 0),
            value_score=h.get("value_score", 0),
            risk_score=h.get("risk_score", 0),
            positive_tags=h.get("positive_tags", []),
            risk_tags=h.get("risk_tags", []),
            short_reason=h.get("short_reason", ""),
        )
        for h in scores
    ]
    return recommend_bets(analyses, race)


@app.post("/analyze/predict")
def predict_endpoint(race_date: str, course: str, race_no: int, odds_source: str = "auto") -> dict:
    """一键预测 — 抓排位→抓赔率→分析→保存，全流程。

    新增端点，替代之前的 /analyze（需要先自己拼 Race JSON 再调）。
    """
    race, analysis, odds, save_result = predict_race(
        race_date=race_date,
        course=course,
        race_no=race_no,
        odds_source=odds_source,
    )
    return {
        "scores": [
            {
                "horse_no": h.horse_no,
                "horse_name": h.horse_name,
                "win_score": h.win_score,
                "place_score": h.place_score,
                "value_score": h.value_score,
                "risk_score": h.risk_score,
                "short_reason": h.short_reason,
            }
            for h in sorted(analysis.horse_analyses, key=lambda x: x.win_score, reverse=True)
        ],
        "missing_fields": analysis.missing_fields,
        "odds_provider": odds.provider_label,
        "odds_status": odds.source_status,
        "save_result": save_result,
    }


if __name__ == "__main__":
    import uvicorn
    print("启动分析引擎: http://localhost:5679")
    print("健康检查: http://localhost:5679/health")
    uvicorn.run(app, host="0.0.0.0", port=5679)