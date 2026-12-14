import json
from pathlib import Path

review = json.loads(Path("data/reviews/2026-11-29_review.json").read_text("utf-8"))
reviews = review["reviews"]

total_bet = 0
total_return = 0
details = []

for r in reviews:
    if "first_won" not in r:
        continue
    race_no = r["race_no"]
    first_pick = r["predicted_first"]

    pred_names = {s["horse_no"]: s["horse_name"] for s in r["predicted_scores"]}
    first_name = pred_names.get(first_pick, "?")

    results = r.get("results", [])
    result_by_no = {res["horse_no"]: res for res in results}
    horse_result = result_by_no.get(first_pick, {})
    win_odds = horse_result.get("win_odds")
    placing = horse_result.get("placing")

    bet = 10
    total_bet += bet

    if r["first_won"]:
        ret = round(bet * win_odds, 1) if win_odds else bet
        total_return += ret
        details.append(f'R{race_no}: {first_pick}号 {first_name} WIN  赔率 {win_odds}x  派彩 ${ret:.1f}')
    else:
        details.append(f'R{race_no}: {first_pick}号 {first_name} 第{placing}名  赔率 {win_odds}x  派彩 $0')

roi = (total_return - total_bet) / total_bet * 100

print("每场独赢 $10 投注模拟")
print("=" * 55)
for d in details:
    print(d)
print()
print(f"总投注: ${total_bet} ({total_bet // 10}场)")
print(f"总派彩: ${total_return:.1f}")
print(f"净盈亏: ${total_return - total_bet:.1f}")
print(f"ROI: {roi:.0f}%")