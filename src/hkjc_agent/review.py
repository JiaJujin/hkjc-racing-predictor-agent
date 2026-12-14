from __future__ import annotations


def review_prediction(scores: list[dict], results: list[dict]) -> dict:
    predicted = sorted(scores, key=lambda item: item.get("win_score", 0), reverse=True)
    predicted_top4 = [item["horse_no"] for item in predicted[:4]]
    predicted_top3 = predicted_top4[:3]
    predicted_first = predicted_top4[0] if predicted_top4 else None

    actual_top4 = [item["horse_no"] for item in results[:4]]
    actual_top3 = actual_top4[:3]
    actual_winner = actual_top4[0] if actual_top4 else None
    hit_top4 = [horse_no for horse_no in predicted_top4 if horse_no in actual_top4]
    hit_top3 = [horse_no for horse_no in predicted_top3 if horse_no in actual_top3]

    return {
        "predicted_first": predicted_first,
        "predicted_top3": predicted_top3,
        "predicted_top4": predicted_top4,
        "actual_winner": actual_winner,
        "actual_top3": actual_top3,
        "actual_top4": actual_top4,
        "first_won": predicted_first == actual_winner if predicted_first and actual_winner else False,
        "first_placed": predicted_first in actual_top3 if predicted_first else False,
        "first_top4": predicted_first in actual_top4 if predicted_first else False,
        "top3_hit_count": len(hit_top3),
        "top3_hits": hit_top3,
        "top4_hit_count": len(hit_top4),
        "top4_hits": hit_top4,
        "summary": _summary(predicted_first, actual_winner, actual_top3, actual_top4, hit_top4),
    }


def _summary(
    predicted_first: int | None,
    actual_winner: int | None,
    actual_top3: list[int],
    actual_top4: list[int],
    hit_top4: list[int],
) -> str:
    if not actual_top4:
        return "未取得赛果，暂不能复盘。"
    if predicted_first == actual_winner:
        lead = "首选命中头马。"
    elif predicted_first in actual_top3:
        lead = "首选入位但未赢。"
    elif predicted_first in actual_top4:
        lead = "首选跑入前四但未入三甲。"
    else:
        lead = "首选未入前四。"
    return f"{lead} 预测前四命中实际前四 {len(hit_top4)} 匹。"
