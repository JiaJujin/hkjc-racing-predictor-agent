from __future__ import annotations

import json
import csv
import io
from datetime import datetime
from pathlib import Path
from typing import Any


PREDICTIONS_DIR = Path("data") / "predictions"
REVIEWS_DIR = Path("data") / "reviews"


def save_prediction(payload: dict[str, Any]) -> dict[str, str]:
    race = payload.get("race") or {}
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    race_date = _safe_part(str(race.get("race_date") or "unknown-date"))
    race_no = _safe_part(str(race.get("race_no") or "unknown-race"))
    filename = f"{race_date}_R{race_no}_{timestamp}.json"
    PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
    path = PREDICTIONS_DIR / filename

    record = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "race": race,
        "analysis": payload.get("analysis") or {},
    }
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"path": str(path), "filename": filename}


def list_predictions(limit: int = 30) -> list[dict[str, Any]]:
    PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for path in sorted(PREDICTIONS_DIR.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        race = record.get("race") or {}
        analysis = record.get("analysis") or {}
        scores = analysis.get("scores") or []
        top = scores[0] if scores else {}
        items.append(
            {
                "filename": path.name,
                "saved_at": record.get("saved_at") or "",
                "race_date": race.get("race_date") or "",
                "race_no": race.get("race_no") or "",
                "venue": race.get("venue") or "",
                "race_name": race.get("race_name") or "",
                "top_horse_no": top.get("horse_no"),
                "top_horse_name": top.get("horse_name") or "",
            }
        )
        if len(items) >= limit:
            break
    return items


def load_prediction(filename: str) -> dict[str, Any]:
    path = (PREDICTIONS_DIR / filename).resolve()
    root = PREDICTIONS_DIR.resolve()
    if not str(path).startswith(str(root)) or path.suffix != ".json" or not path.exists():
        raise FileNotFoundError("prediction file not found")
    return json.loads(path.read_text(encoding="utf-8"))


def save_review(payload: dict[str, Any]) -> dict[str, str]:
    race = payload.get("race") or {}
    review = payload.get("review") or {}
    analysis = payload.get("analysis") or {}
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    race_date = _safe_part(str(race.get("race_date") or "unknown-date"))
    race_no = _safe_part(str(race.get("race_no") or "unknown-race"))
    filename = f"{race_date}_R{race_no}_{timestamp}.json"
    REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    path = REVIEWS_DIR / filename

    record = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "prediction_filename": payload.get("prediction_filename") or "",
        "race": race,
        "analysis": analysis,
        "results": payload.get("results") or [],
        "review": {
            **review,
            "diagnosis": _diagnose_review(review, analysis, race),
        },
    }
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"path": str(path), "filename": filename}


def list_reviews(limit: int = 30) -> list[dict[str, Any]]:
    REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for path, record in _load_review_record_items(dedupe=True):
        race = record.get("race") or {}
        review = record.get("review") or {}
        analysis = record.get("analysis") or {}
        diagnosis = review.get("diagnosis") or _diagnose_review(review, analysis, race)
        items.append(
            {
                "filename": path.name,
                "saved_at": record.get("saved_at") or "",
                "prediction_filename": record.get("prediction_filename") or "",
                "race_date": race.get("race_date") or "",
                "race_no": race.get("race_no") or "",
                "venue": race.get("venue") or "",
                "race_name": race.get("race_name") or "",
                "predicted_first": review.get("predicted_first"),
                "actual_winner": review.get("actual_winner"),
                "first_won": bool(review.get("first_won")),
                "first_placed": bool(review.get("first_placed")),
                "first_top4": bool(review.get("first_top4")),
                "top3_hit_count": review.get("top3_hit_count") or 0,
                "top4_hit_count": review.get("top4_hit_count") or review.get("top3_hit_count") or 0,
                "summary": review.get("summary") or "",
                "diagnosis": diagnosis,
            }
        )
        if len(items) >= limit:
            break
    return items


def review_stats() -> dict[str, Any]:
    reviews = list_reviews(limit=10000)
    total = len(reviews)
    first_wins = sum(1 for item in reviews if item["first_won"])
    first_places = sum(1 for item in reviews if item["first_placed"])
    first_top4 = sum(1 for item in reviews if item["first_top4"])
    top4_hits = sum(int(item["top4_hit_count"]) for item in reviews)
    perfect_top4 = sum(1 for item in reviews if int(item["top4_hit_count"]) >= 4)
    return {
        "total_reviews": total,
        "first_win_rate": _rate(first_wins, total),
        "first_place_rate": _rate(first_places, total),
        "first_top4_rate": _rate(first_top4, total),
        "avg_top4_hit_count": round(top4_hits / total, 2) if total else 0,
        "perfect_top4_rate": _rate(perfect_top4, total),
        "avg_top3_hit_count": round(top4_hits / total, 2) if total else 0,
        "perfect_top3_rate": _rate(perfect_top4, total),
        "first_wins": first_wins,
        "first_places": first_places,
        "first_top4": first_top4,
        "perfect_top4": perfect_top4,
        "perfect_top3": perfect_top4,
    }


def review_patterns() -> dict[str, Any]:
    reviews = list_reviews(limit=10000)
    total = len(reviews)
    counts: dict[str, int] = {}
    for item in reviews:
        for tag in item.get("diagnosis") or []:
            counts[tag] = counts.get(tag, 0) + 1
    return {
        "total_reviews": total,
        "patterns": [
            {
                "label": tag,
                "count": count,
                "rate": _rate(count, total),
                "advice": _pattern_advice(tag),
            }
            for tag, count in sorted(counts.items(), key=lambda pair: pair[1], reverse=True)
        ],
    }


def tuning_suggestions() -> dict[str, Any]:
    stats = review_stats()
    patterns = review_patterns()
    suggestions: list[dict[str, Any]] = []
    total = int(stats["total_reviews"])

    if not total:
        return {
            "total_reviews": 0,
            "suggestions": [
                {
                    "priority": "\u5f85\u89c2\u5bdf",
                    "title": "\u9700\u8981\u5148\u79ef\u7d2f\u590d\u76d8\u6837\u672c",
                    "detail": "\u6682\u65e0\u771f\u5b9e\u590d\u76d8\u8bb0\u5f55\uff0c\u4e0d\u5efa\u8bae\u8c03\u6743\u91cd\u3002\u5148\u79ef\u7d2f 20 \u573a\u4ee5\u4e0a\u518d\u770b\u7a33\u5b9a\u504f\u5dee\u3002",
                }
            ],
        }

    if stats["first_win_rate"] < 15 and stats["first_place_rate"] >= 35:
        suggestions.append(
            {
                "priority": "\u9ad8",
                "title": "\u9996\u9009\u80fd\u5165\u4f4d\u4f46\u80dc\u51fa\u4e0d\u8db3",
                "detail": "\u4f4d\u7f6e\u5224\u65ad\u53ef\u80fd\u5c1a\u53ef\uff0c\u4f46\u5934\u9a6c\u6392\u5e8f\u9700\u52a0\u5f3a\u7206\u53d1\u529b\u3001\u6b65\u901f\u53d7\u60e0\u548c\u8d54\u7387\u8fc7\u70ed\u6263\u5206\u3002",
            }
        )
    if stats["avg_top4_hit_count"] < 2:
        suggestions.append(
            {
                "priority": "\u9ad8",
                "title": "\u524d\u56db\u6838\u5fc3\u5708\u8986\u76d6\u4e0d\u8db3",
                "detail": "\u5148\u8c03\u521d\u7b5b\u800c\u4e0d\u662f\u8c03\u9996\u9009\uff0c\u91cd\u70b9\u68c0\u67e5\u6863\u4f4d\u3001\u8def\u7a0b\u9002\u6027\u3001\u4e0a\u4ed7\u53d7\u963b\u53cd\u5f39\u548c\u503c\u535a\u51b7\u95e8\u6f0f\u9632\u3002",
            }
        )
    if stats["perfect_top4_rate"] >= 25:
        suggestions.append(
            {
                "priority": "\u4e2d",
                "title": "\u524d\u56db\u7b5b\u9009\u5df2\u6709\u53ef\u7528\u4fe1\u53f7",
                "detail": "\u5982\u679c\u524d\u56db\u5168\u4e2d\u7387\u7a33\u5b9a\uff0c\u6682\u65f6\u4e0d\u5927\u6539\u521d\u7b5b\u903b\u8f91\uff0c\u4f18\u5148\u4f18\u5316\u9996\u9009\u6392\u5e8f\u3002",
            }
        )

    for pattern in patterns["patterns"][:5]:
        label = pattern["label"]
        if label == "\u9996\u9009\u5224\u65ad\u504f\u5dee":
            suggestions.append(
                {
                    "priority": "\u9ad8",
                    "title": "\u964d\u4f4e\u9996\u9009\u504f\u5dee",
                    "detail": "\u9996\u9009\u5931\u624b\u9891\u7e41\u65f6\uff0c\u68c0\u67e5\u662f\u5426\u8fc7\u5ea6\u76f8\u4fe1\u8fd1\u7ee9\u3001\u540d\u9a91\u5e08\u6216\u70ed\u95e8\u8d54\u7387\u3002",
                }
            )
        elif label == "\u524d\u56db\u8986\u76d6\u4e0d\u8db3":
            suggestions.append(
                {
                    "priority": "\u9ad8",
                    "title": "\u6269\u5927\u6709\u6761\u4ef6\u7684\u521d\u7b5b\u8303\u56f4",
                    "detail": "\u524d\u56db\u6f0f\u5f97\u591a\uff0c\u4f18\u5148\u63d0\u9ad8\u964d\u73ed\u3001\u56de\u7a0b\u3001\u53d7\u963b\u53cd\u5f39\u548c\u8d54\u7387\u503c\u535a\u6807\u7b7e\u7684\u521d\u7b5b\u6743\u91cd\u3002",
                }
            )
        elif label == "\u8d44\u6599\u4e0d\u8db3\u5f71\u54cd\u5224\u65ad":
            suggestions.append(
                {
                    "priority": "\u4e2d",
                    "title": "\u5148\u8865\u6570\u636e\uff0c\u540e\u8c03\u6743\u91cd",
                    "detail": "\u8d44\u6599\u7f3a\u5931\u9891\u7e41\u65f6\uff0c\u4e0d\u8981\u6025\u7740\u8c03\u89c4\u5219\uff0c\u5148\u8865\u9f50\u8d54\u7387\u3001\u4e0a\u4ed7\u6cbf\u9014\u548c\u914d\u5907\u53d8\u5316\u3002",
                }
            )
        elif label == "\u5934\u9a6c\u5728\u6838\u5fc3\u5708\u4f46\u6392\u5e8f\u9519":
            suggestions.append(
                {
                    "priority": "\u9ad8",
                    "title": "\u5148\u8c03\u9996\u9009\u6392\u5e8f",
                    "detail": "\u5934\u9a6c\u5df2\u8fdb\u524d\u56db\u4f46\u6ca1\u6392\u4e0a\u9996\u9009\uff0c\u8bf4\u660e\u521d\u7b5b\u53ef\u7528\uff0c\u91cd\u70b9\u8c03\u80dc\u51fa\u5206\u4e0e\u6b65\u901f\u53d7\u60e0\u6743\u91cd\u3002",
                }
            )
        elif label in {"\u521d\u7b5b\u6f0f\u6389\u5934\u9a6c", "\u5934\u9a6c\u8bc4\u5206\u504f\u4f4e"}:
            suggestions.append(
                {
                    "priority": "\u9ad8",
                    "title": "\u56de\u770b\u521d\u7b5b\u95e8\u69db",
                    "detail": "\u5934\u9a6c\u6ca1\u8fdb\u6838\u5fc3\u5708\u6216\u8bc4\u5206\u504f\u4f4e\uff0c\u9700\u52a0\u5f3a\u964d\u73ed\u3001\u56de\u7a0b\u3001\u53d7\u963b\u53cd\u5f39\u548c\u503c\u535a\u4fe1\u53f7\u7684\u521d\u7b5b\u6743\u91cd\u3002",
                }
            )
        elif label == "\u8d54\u7387\u8d44\u6599\u7f3a\u5931":
            suggestions.append(
                {
                    "priority": "\u4e2d",
                    "title": "\u4f18\u5148\u63a5\u5165\u8d54\u7387\u6293\u53d6",
                    "detail": "\u7f3a\u8d54\u7387\u65f6\u503c\u535a\u5224\u65ad\u4f1a\u53d8\u7c97\uff0c\u540e\u9762\u5e94\u628a\u76f4\u63a5\u8d54\u7387\u6293\u53d6\u653e\u5230\u6570\u636e\u5c42\u4f18\u5148\u7ea7\u3002",
                }
            )
        elif label == "\u70ed\u95e8\u8fc7\u70ed\u98ce\u9669":
            suggestions.append(
                {
                    "priority": "\u4e2d",
                    "title": "\u52a0\u5927\u4f4e\u8d54\u7387\u6263\u5206",
                    "detail": "\u5982\u679c\u70ed\u95e8\u8fc7\u70ed\u5931\u624b\u53cd\u590d\u51fa\u73b0\uff0c\u72ec\u8d62\u4f4e\u4e8e 2.5 \u65f6\u5e94\u964d\u4f4e\u503c\u535a\u548c\u9996\u9009\u7a33\u5b9a\u6027\u3002",
                }
            )
        elif label in {"\u503c\u535a\u9a6c\u8bc6\u522b\u4e0d\u8db3", "\u503c\u535a\u5206\u6709\u4fe1\u53f7\u4f46\u672a\u8fdb\u6838\u5fc3\u5708"}:
            suggestions.append(
                {
                    "priority": "\u4e2d",
                    "title": "\u8c03\u6574\u503c\u535a\u5230\u6392\u540d\u7684\u8f6c\u6362",
                    "detail": "\u503c\u535a\u4fe1\u53f7\u4e0d\u53ea\u5e94\u51fa\u73b0\u5728\u62a5\u544a\u91cc\uff0c\u5f53\u6761\u4ef6\u6210\u7acb\u65f6\u4e5f\u8981\u80fd\u628a\u9a6c\u63a8\u5165\u524d\u56db\u6838\u5fc3\u5708\u3002",
                }
            )
        elif label == "\u98ce\u9669\u6263\u5206\u4e0d\u8db3":
            suggestions.append(
                {
                    "priority": "\u4e2d",
                    "title": "\u8ba9\u98ce\u9669\u5206\u5f71\u54cd\u6700\u7ec8\u6392\u540d",
                    "detail": "\u9ad8\u98ce\u9669\u9a6c\u5982\u679c\u5e38\u8fdb\u524d\u56db\u4f46\u8dd1\u4e0d\u51fa\uff0c\u4e0b\u4e00\u6b65\u8981\u628a risk_score \u66f4\u76f4\u63a5\u5730\u7eb3\u5165\u6392\u540d\u3002",
                }
            )

    return {
        "total_reviews": total,
        "suggestions": _dedupe_suggestions(suggestions)[:6],
    }


def training_samples() -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for record in _load_review_records():
        race = record.get("race") or {}
        analysis = record.get("analysis") or {}
        scores = analysis.get("scores") or []
        results = record.get("results") or []
        placing_by_horse = {item.get("horse_no"): item.get("placing") for item in results}
        result_by_horse = {item.get("horse_no"): item for item in results}
        entries = race.get("entries") or []
        entry_by_horse = {item.get("horse_no"): item for item in entries}
        odds_rank_by_horse = _odds_rank(entries)

        for rank, item in enumerate(sorted(scores, key=lambda row: row.get("win_score", 0), reverse=True), start=1):
            horse_no = item.get("horse_no")
            placing = placing_by_horse.get(horse_no)
            entry = entry_by_horse.get(horse_no) or {}
            result = result_by_horse.get(horse_no) or {}
            win_odds = _to_float(entry.get("win_odds"))
            place_odds = _to_float(entry.get("place_odds"))
            final_win_odds = _to_float(result.get("win_odds"))
            odds_source = "pre_race" if win_odds is not None else "final_result" if final_win_odds is not None else "missing"
            model_win_odds = win_odds if win_odds is not None else final_win_odds
            odds_rank = odds_rank_by_horse.get(horse_no)
            value_gap = _value_gap(item.get("value_score"), model_win_odds)
            samples.append(
                {
                    "race_date": race.get("race_date") or "",
                    "race_no": race.get("race_no") or "",
                    "venue": race.get("venue") or "",
                    "surface": race.get("surface") or "",
                    "rail_position": race.get("rail_position") or "",
                    "distance": race.get("distance") or "",
                    "class_level": race.get("class_level") or "",
                    "going": race.get("going") or "",
                    "race_name": race.get("race_name") or "",
                    "horse_no": horse_no,
                    "horse_name": item.get("horse_name") or "",
                    "draw": entry.get("draw"),
                    "weight": entry.get("weight"),
                    "rating": entry.get("rating"),
                    "jockey": entry.get("jockey") or "",
                    "trainer": entry.get("trainer") or "",
                    "recent_run_count": len(entry.get("recent_runs") or []),
                    "body_weight": entry.get("body_weight"),
                    "win_odds": model_win_odds,
                    "place_odds": place_odds,
                    "final_win_odds": final_win_odds,
                    "odds_source": odds_source,
                    "odds_missing_at_prediction": 1 if win_odds is None else 0,
                    "odds_rank": odds_rank,
                    "is_favorite": 1 if odds_rank == 1 else 0,
                    "is_overheated": 1 if model_win_odds is not None and model_win_odds <= 2.5 else 0,
                    "odds_value_gap": value_gap,
                    "predicted_rank": rank,
                    "win_score": item.get("win_score") or 0,
                    "place_score": item.get("place_score") or 0,
                    "value_score": item.get("value_score") or 0,
                    "risk_score": item.get("risk_score") or 0,
                    "positive_tag_count": len(item.get("positive_tags") or []),
                    "risk_tag_count": len(item.get("risk_tags") or []),
                    "actual_placing": placing,
                    "is_winner": 1 if placing == 1 else 0,
                    "is_top4": 1 if isinstance(placing, int) and placing <= 4 else 0,
                }
            )
    return samples


def training_sample_summary() -> dict[str, Any]:
    samples = training_samples()
    total = len(samples)
    winners = sum(item["is_winner"] for item in samples)
    top4 = sum(item["is_top4"] for item in samples)
    pre_race_odds = sum(1 for item in samples if item.get("odds_source") == "pre_race")
    final_result_odds = sum(1 for item in samples if item.get("odds_source") == "final_result")
    return {
        "total_samples": total,
        "winner_samples": winners,
        "top4_samples": top4,
        "winner_rate": _rate(winners, total),
        "top4_rate": _rate(top4, total),
        "pre_race_odds_samples": pre_race_odds,
        "final_result_odds_samples": final_result_odds,
        "odds_coverage_rate": _rate(pre_race_odds + final_result_odds, total),
    }


def training_samples_csv() -> str:
    samples = training_samples()
    output = io.StringIO()
    fields = [
        "race_date",
        "race_no",
        "venue",
        "surface",
        "rail_position",
        "distance",
        "class_level",
        "going",
        "race_name",
        "horse_no",
        "horse_name",
        "draw",
        "weight",
        "rating",
        "jockey",
        "trainer",
        "recent_run_count",
        "body_weight",
        "win_odds",
        "place_odds",
        "final_win_odds",
        "odds_source",
        "odds_missing_at_prediction",
        "odds_rank",
        "is_favorite",
        "is_overheated",
        "odds_value_gap",
        "predicted_rank",
        "win_score",
        "place_score",
        "value_score",
        "risk_score",
        "positive_tag_count",
        "risk_tag_count",
        "actual_placing",
        "is_winner",
        "is_top4",
    ]
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(samples)
    return output.getvalue()


def _load_review_records() -> list[dict[str, Any]]:
    return [record for _path, record in _load_review_record_items(dedupe=True)]


def _load_review_record_items(dedupe: bool = False) -> list[tuple[Path, dict[str, Any]]]:
    REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    records: list[tuple[Path, dict[str, Any]]] = []
    seen_races: set[str] = set()
    for path in sorted(REVIEWS_DIR.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if dedupe:
            key = _review_race_key(record)
            if key in seen_races:
                continue
            seen_races.add(key)
        records.append((path, record))
    return records


def _review_race_key(record: dict[str, Any]) -> str:
    race = record.get("race") or {}
    return "|".join(
        [
            str(race.get("race_date") or ""),
            str(race.get("venue") or race.get("course") or ""),
            str(race.get("race_no") or ""),
        ]
    )


def _dedupe_suggestions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        title = item["title"]
        if title in seen:
            continue
        seen.add(title)
        result.append(item)
    return result


def _safe_part(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in value)


def _rate(count: int, total: int) -> float:
    return round(count / total * 100, 1) if total else 0.0


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _odds_rank(entries: list[dict[str, Any]]) -> dict[int, int]:
    ranked = sorted(
        (
            (int(item["horse_no"]), float(item["win_odds"]))
            for item in entries
            if item.get("horse_no") is not None and _to_float(item.get("win_odds")) is not None
        ),
        key=lambda pair: pair[1],
    )
    return {horse_no: index for index, (horse_no, _odds) in enumerate(ranked, start=1)}


def _value_gap(value_score: Any, win_odds: float | None) -> float | None:
    if win_odds is None:
        return None
    try:
        return round(float(value_score or 0) - (100 / win_odds), 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _diagnose_review(
    review: dict[str, Any],
    analysis: dict[str, Any],
    race: dict[str, Any] | None = None,
) -> list[str]:
    tags: list[str] = []
    missing_fields = analysis.get("missing_fields") or []
    scores = sorted(analysis.get("scores") or [], key=lambda row: row.get("win_score", 0), reverse=True)
    race = race or {}
    entries = race.get("entries") or []
    entry_by_horse = {item.get("horse_no"): item for item in entries}
    score_by_horse = {item.get("horse_no"): item for item in scores}
    rank_by_horse = {item.get("horse_no"): index for index, item in enumerate(scores, start=1)}
    predicted_top4 = review.get("predicted_top4") or review.get("predicted_top3") or []
    actual_winner = review.get("actual_winner")
    top4_hit_count = int(review.get("top4_hit_count") or review.get("top3_hit_count") or 0)

    if review.get("first_won"):
        tags.append("\u9996\u9009\u65b9\u5411\u6b63\u786e")
    elif review.get("first_placed"):
        tags.append("\u9996\u9009\u6709\u4f4d\u7f6e\u4f46\u8d62\u9762\u4e0d\u8db3")
    elif review.get("first_top4"):
        tags.append("\u9996\u9009\u63a5\u8fd1\u4f46\u672a\u5165\u4e09\u7532")
    else:
        tags.append("\u9996\u9009\u5224\u65ad\u504f\u5dee")

    if top4_hit_count >= 3:
        tags.append("\u6838\u5fc3\u5708\u547d\u4e2d\u5c1a\u53ef")
    elif top4_hit_count >= 2:
        tags.append("\u524d\u56db\u8986\u76d6\u4e00\u822c")
    else:
        tags.append("\u524d\u56db\u8986\u76d6\u4e0d\u8db3")

    if actual_winner:
        winner_rank = rank_by_horse.get(actual_winner)
        if actual_winner in predicted_top4 and not review.get("first_won"):
            tags.append("\u5934\u9a6c\u5728\u6838\u5fc3\u5708\u4f46\u6392\u5e8f\u9519")
        elif winner_rank is None:
            tags.append("\u521d\u7b5b\u6f0f\u6389\u5934\u9a6c")
        elif winner_rank > 4:
            tags.append("\u5934\u9a6c\u8bc4\u5206\u504f\u4f4e")

    if not entries or any(_to_float(item.get("win_odds")) is None for item in entries):
        tags.append("\u8d54\u7387\u8d44\u6599\u7f3a\u5931")

    first_no = review.get("predicted_first")
    first_entry = entry_by_horse.get(first_no) if first_no is not None else None
    first_win_odds = _to_float((first_entry or {}).get("win_odds"))
    if first_win_odds is not None and first_win_odds <= 2.5 and not review.get("first_won"):
        tags.append("\u70ed\u95e8\u8fc7\u70ed\u98ce\u9669")

    if actual_winner:
        winner_entry = entry_by_horse.get(actual_winner) or {}
        winner_score = score_by_horse.get(actual_winner) or {}
        winner_win_odds = _to_float(winner_entry.get("win_odds"))
        winner_value_score = _to_float(winner_score.get("value_score"))
        if winner_win_odds is not None and winner_win_odds >= 8 and actual_winner not in predicted_top4:
            tags.append("\u503c\u535a\u9a6c\u8bc6\u522b\u4e0d\u8db3")
        if winner_value_score is not None and winner_value_score >= 58 and actual_winner not in predicted_top4:
            tags.append("\u503c\u535a\u5206\u6709\u4fe1\u53f7\u4f46\u672a\u8fdb\u6838\u5fc3\u5708")

    for item in scores[:4]:
        if item.get("risk_score", 0) >= 55 and item.get("horse_no") not in (review.get("actual_top4") or []):
            tags.append("\u98ce\u9669\u6263\u5206\u4e0d\u8db3")
            break

    if missing_fields:
        tags.append("\u8d44\u6599\u4e0d\u8db3\u5f71\u54cd\u5224\u65ad")
    if not review.get("actual_top4") and not review.get("actual_top3"):
        tags.append("\u8d5b\u679c\u8d44\u6599\u4e0d\u8db3")
    return list(dict.fromkeys(tags))


def _pattern_advice(tag: str) -> str:
    advice = {
        "\u9996\u9009\u65b9\u5411\u6b63\u786e": "\u4fdd\u7559\u5f53\u524d\u9996\u9009\u903b\u8f91\uff0c\u89c2\u5bdf\u662f\u5426\u80fd\u7a33\u5b9a\u590d\u73b0\u3002",
        "\u9996\u9009\u6709\u4f4d\u7f6e\u4f46\u8d62\u9762\u4e0d\u8db3": "\u9700\u52a0\u5f3a\u5934\u9a6c\u7206\u53d1\u529b\u548c\u8d62\u9762\u6743\u91cd\u3002",
        "\u9996\u9009\u63a5\u8fd1\u4f46\u672a\u5165\u4e09\u7532": "\u68c0\u67e5\u6b65\u901f\u3001\u6863\u4f4d\u6216\u8d1f\u78c5\u662f\u5426\u62d6\u4f4e\u5b9e\u6218\u8868\u73b0\u3002",
        "\u9996\u9009\u5224\u65ad\u504f\u5dee": "\u590d\u67e5\u9996\u9009\u6743\u91cd\uff0c\u7279\u522b\u662f\u8fd1\u7ee9\u3001\u70ed\u95e8\u8d54\u7387\u548c\u9a91\u5e08\u9a6c\u623f\u52a0\u5206\u3002",
        "\u6838\u5fc3\u5708\u547d\u4e2d\u5c1a\u53ef": "\u524d\u56db\u7b5b\u9009\u6709\u6548\uff0c\u4e0b\u4e00\u6b65\u91cd\u70b9\u4f18\u5316\u9996\u9009\u6392\u5e8f\u3002",
        "\u524d\u56db\u8986\u76d6\u4e00\u822c": "\u68c0\u67e5\u662f\u5426\u6f0f\u6389\u53cd\u5f39\u9a6c\u6216\u503c\u535a\u9a6c\u3002",
        "\u524d\u56db\u8986\u76d6\u4e0d\u8db3": "\u4f18\u5148\u8c03\u6574\u521d\u7b5b\u903b\u8f91\uff0c\u91cd\u770b\u6863\u4f4d\u3001\u8def\u7a0b\u548c\u4e0a\u4ed7\u4e8b\u4ef6\u6743\u91cd\u3002",
        "\u5934\u9a6c\u5728\u6838\u5fc3\u5708\u4f46\u6392\u5e8f\u9519": "\u521d\u7b5b\u65b9\u5411\u6ca1\u5927\u9519\uff0c\u91cd\u70b9\u8c03\u6574\u9996\u9009\u6392\u5e8f\u548c\u8d62\u9762\u6743\u91cd\u3002",
        "\u521d\u7b5b\u6f0f\u6389\u5934\u9a6c": "\u5934\u9a6c\u6ca1\u8fdb\u5206\u6790\u6838\u5fc3\uff0c\u5148\u68c0\u67e5\u539f\u59cb\u6392\u4f4d\u3001\u8d44\u6599\u6293\u53d6\u548c\u521d\u7b5b\u95e8\u69db\u3002",
        "\u5934\u9a6c\u8bc4\u5206\u504f\u4f4e": "\u5934\u9a6c\u6709\u8bc4\u5206\u4f46\u88ab\u538b\u4f4e\uff0c\u68c0\u67e5\u662f\u5426\u4f4e\u4f30\u6b65\u901f\u3001\u6863\u4f4d\u3001\u964d\u73ed\u6216\u53cd\u5f39\u56e0\u7d20\u3002",
        "\u8d54\u7387\u8d44\u6599\u7f3a\u5931": "\u7f3a\u8d54\u7387\u65f6\u4e0d\u8981\u8fc7\u5ea6\u89e3\u8bfb\u503c\u535a\uff0c\u540e\u7eed\u5e94\u4f18\u5148\u63a5\u5165\u76f4\u63a5\u8d54\u7387\u6293\u53d6\u3002",
        "\u70ed\u95e8\u8fc7\u70ed\u98ce\u9669": "\u70ed\u95e8\u5931\u624b\u504f\u591a\u65f6\uff0c\u5e94\u63d0\u9ad8\u4f4e\u8d54\u7387\u98ce\u9669\u6263\u5206\uff0c\u907f\u514d\u628a\u5e02\u573a\u70ed\u5ea6\u5f53\u6210\u786e\u5b9a\u6027\u3002",
        "\u503c\u535a\u9a6c\u8bc6\u522b\u4e0d\u8db3": "\u4e2d\u9ad8\u8d54\u5934\u9a6c\u88ab\u6f0f\u6389\uff0c\u68c0\u67e5\u53d7\u963b\u53cd\u5f39\u3001\u56de\u7a0b\u3001\u964d\u73ed\u548c\u914d\u5907\u53d8\u5316\u6743\u91cd\u3002",
        "\u503c\u535a\u5206\u6709\u4fe1\u53f7\u4f46\u672a\u8fdb\u6838\u5fc3\u5708": "\u503c\u535a\u5206\u6355\u6349\u5230\u7ebf\u7d22\uff0c\u4f46\u80dc\u51fa\u5206\u672a\u8ddf\u4e0a\uff0c\u9700\u68c0\u67e5\u503c\u535a\u5230\u80dc\u51fa\u7684\u8f6c\u6362\u89c4\u5219\u3002",
        "\u98ce\u9669\u6263\u5206\u4e0d\u8db3": "\u9ad8\u98ce\u9669\u9a6c\u4ecd\u7136\u8fdb\u6838\u5fc3\u5708\uff0c\u9700\u63d0\u9ad8\u98ce\u9669\u5206\u5bf9\u6700\u7ec8\u6392\u540d\u7684\u5f71\u54cd\u3002",
        "\u8d44\u6599\u4e0d\u8db3\u5f71\u54cd\u5224\u65ad": "\u4f18\u5148\u8865\u9f50\u8d54\u7387\u3001\u4e0a\u4ed7\u6cbf\u9014\u3001\u8bd5\u95f8\u548c\u914d\u5907\u53d8\u5316\u3002",
        "\u8d5b\u679c\u8d44\u6599\u4e0d\u8db3": "\u8be5\u573a\u4e0d\u5b9c\u7eb3\u5165\u6743\u91cd\u8c03\u6574\u6837\u672c\u3002",
    }
    return advice.get(tag, "\u6301\u7eed\u89c2\u5bdf\u8be5\u504f\u5dee\u662f\u5426\u7a33\u5b9a\u51fa\u73b0\u3002")
