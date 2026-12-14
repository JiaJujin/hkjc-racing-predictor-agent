"""Parse QP dividends from all 11 cached results and compare against predictions."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEW_PATH = ROOT / "data/reviews/2026-11-29_review.json"
CACHE_DIR = ROOT / "data/cache/results"


def parse_qp_dividends(html):
    """Parse QUINELLA PLACE dividends, handling rowspan."""
    table = re.search(
        r'<table[^>]*class="table_bd f_tac f_fs13[^"]*"[^>]*>(.*?)</table>',
        html, re.S
    )
    if not table:
        return {}

    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table.group(1), re.S)
    current_pool = None
    dividends = {}

    for row in rows:
        cells = re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)
        cleaned = []
        for c in cells:
            c = re.sub(r'<[^>]+>', '', c).strip()
            cleaned.append(c)

        if len(cleaned) == 0:
            continue

        # If 3 cells, it's a new pool row
        if len(cleaned) == 3:
            current_pool = cleaned[0].strip()
            combo_str = cleaned[1]
            div_str = cleaned[2]
        elif len(cleaned) == 2 and current_pool:
            # continuation row (rowspan)
            combo_str = cleaned[0]
            div_str = cleaned[1]
        else:
            continue

        if current_pool != "QUINELLA PLACE":
            continue

        # Parse combo
        parts = combo_str.split(",")
        if len(parts) >= 2:
            try:
                h1, h2 = int(parts[0]), int(parts[1])
                key = tuple(sorted([h1, h2]))
                dividends[key] = float(div_str)
            except (ValueError, IndexError):
                pass

    return dividends


def main():
    review = json.loads(REVIEW_PATH.read_text("utf-8"))
    reviews = review["reviews"]

    total_bet = 0
    total_return = 0
    details = []

    for r in reviews:
        if "first_won" not in r:
            continue
        race_no = r["race_no"]
        pred_top3 = r["predicted_top3"]
        banker = pred_top3[0]
        legs = [pred_top3[1], pred_top3[2]]

        pred_scores = r.get("predicted_scores", [])
        names = {s["horse_no"]: s["horse_name"] for s in pred_scores}
        banker_name = names.get(banker, "?")
        leg_names = [names.get(l, "?") for l in legs]

        actual_top3 = set(r.get("actual_top3", []))

        # Load QP dividends
        cache_file = CACHE_DIR / f"2026-11-29_ST_R{race_no}.html"
        qp_divs = {}
        if cache_file.exists():
            qp_divs = parse_qp_dividends(cache_file.read_text("utf-8", errors="ignore"))

        race_return = 0
        bet_lines = []

        for leg, leg_name in zip(legs, leg_names):
            combo = tuple(sorted([banker, leg]))
            hit = banker in actual_top3 and leg in actual_top3
            div = qp_divs.get(combo, 0)

            total_bet += 10
            if hit and div > 0:
                race_return += div
                bet_lines.append(f"  {banker}+{leg} ({banker_name}+{leg_name}) 中 ${div:.1f}")
            elif hit:
                bet_lines.append(f"  {banker}+{leg} ({banker_name}+{leg_name}) 入前三但无QP派彩")
            else:
                bet_lines.append(f"  {banker}+{leg} ({banker_name}+{leg_name}) 不中")

        total_return += race_return

        actual_str = ", ".join(str(h) for h in r.get("actual_top3", []))
        details.append({
            "race_no": race_no,
            "race_name": r.get("race_name", ""),
            "banker": f"{banker}号 {banker_name}",
            "legs": f"{legs[0]}号 {leg_names[0]} + {legs[1]}号 {leg_names[1]}",
            "actual_top3": actual_str,
            "race_return": race_return,
            "lines": bet_lines,
        })

    roi = (total_return - total_bet) / total_bet * 100
    hits = sum(1 for d in details if d["race_return"] > 0)

    print("位罝Q投注模拟 — 首选做胆，次选+三选做脚")
    print("每注$10，每场2注=$20")
    print("=" * 60)
    for d in details:
        print(f"\nR{d['race_no']} {d['race_name']}")
        print(f"  胆: {d['banker']}  脚: {d['legs']}")
        print(f"  实际前三: {d['actual_top3']}")
        for line in d["lines"]:
            print(line)
        print(f"  本场派彩: ${d['race_return']:.1f}" if d["race_return"] > 0 else "  本场派彩: $0")

    print()
    print("=" * 60)
    print(f"总投注: ${total_bet} ({total_bet // 20}场 x $20)")
    print(f"总派彩: ${total_return:.1f}")
    print(f"净盈亏: ${total_return - total_bet:.1f}")
    print(f"ROI: {roi:.0f}%")
    print(f"命中场次: {hits}/{len(details)}")


if __name__ == "__main__":
    main()