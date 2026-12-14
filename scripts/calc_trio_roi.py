"""Calculate Trio betting ROI: banker (1st pick) + any 2 of legs (2nd-4th picks)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEW_PATH = ROOT / "data/reviews/2026-11-29_review.json"
CACHE_DIR = ROOT / "data/cache/results"


def parse_trio_dividend(html):
    """Parse TRIO dividend from HKJC results HTML."""
    table = re.search(
        r'<table[^>]*class="table_bd f_tac f_fs13[^"]*"[^>]*>(.*?)</table>',
        html, re.S
    )
    if not table:
        return None

    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table.group(1), re.S)
    current_pool = None

    for row in rows:
        cells = re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)
        cleaned = []
        for c in cells:
            c = re.sub(r'<[^>]+>', '', c).strip()
            cleaned.append(c)

        if len(cleaned) == 0:
            continue

        if len(cleaned) == 3:
            current_pool = cleaned[0].strip()
            combo_str = cleaned[1]
            div_str = cleaned[2]
        elif len(cleaned) == 2 and current_pool:
            combo_str = cleaned[0]
            div_str = cleaned[1]
        else:
            continue

        if current_pool != "TRIO":
            continue

        # Parse combo: "2,12,14"
        parts = combo_str.split(",")
        if len(parts) == 3:
            try:
                nums = tuple(sorted(int(p) for p in parts))
                return float(div_str)
            except (ValueError, IndexError):
                pass

    return None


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
        pred_top4 = r["predicted_top4"]  # [1st, 2nd, 3rd, 4th]
        banker = pred_top4[0]
        legs = pred_top4[1:4]  # 2nd, 3rd, 4th

        pred_scores = r.get("predicted_scores", [])
        names = {s["horse_no"]: s["horse_name"] for s in pred_scores}
        banker_name = names.get(banker, "?")
        leg_names = [names.get(l, "?") for l in legs]

        actual_top3 = set(r.get("actual_top3", []))
        actual_top3_list = r.get("actual_top3", [])

        # Trio: banker must be in top 3, and we need 2 legs in top 3
        # 3 combinations: banker+leg1+leg2, banker+leg1+leg3, banker+leg2+leg3
        # But Trio is any-order 3-horse combo, all 3 combos produce the same set if all hit
        # Actually each $10 bet is on a specific 3-horse combo (banker+2 legs)
        # If all 3 legs are in top 3, all 3 bets win with the same dividend

        legs_in_top3 = [l for l in legs if l in actual_top3]
        banker_in = banker in actual_top3

        # Load Trio dividend
        cache_file = CACHE_DIR / f"2026-11-29_ST_R{race_no}.html"
        trio_div = None
        if cache_file.exists():
            trio_div = parse_trio_dividend(cache_file.read_text("utf-8", errors="ignore"))

        race_return = 0
        combo_results = []

        # All 3 combos: C(3,2) = 3
        import itertools
        for leg_pair in itertools.combinations(legs, 2):
            total_bet += 10
            combo = tuple(sorted([banker, leg_pair[0], leg_pair[1]]))
            hit = banker_in and leg_pair[0] in actual_top3 and leg_pair[1] in actual_top3

            leg_str = "+".join(str(l) for l in leg_pair)
            name_str = "+".join(names.get(l, "?") for l in leg_pair)

            if hit and trio_div:
                race_return += trio_div
                combo_results.append(f"  {banker}+{leg_str} ({banker_name}+{name_str}) 中 ${trio_div:.1f}")
            elif hit:
                combo_results.append(f"  {banker}+{leg_str} ({banker_name}+{name_str}) 入前三但无TRIO派彩")
            else:
                combo_results.append(f"  {banker}+{leg_str} ({banker_name}+{name_str}) 不中")

        total_return += race_return

        actual_str = ", ".join(str(h) for h in actual_top3_list)
        details.append({
            "race_no": race_no,
            "race_name": r.get("race_name", ""),
            "banker": f"{banker}号 {banker_name}",
            "legs": ", ".join(f"{l}号 {names.get(l, '?')}" for l in legs),
            "actual_top3": actual_str,
            "banker_in_top3": banker_in,
            "legs_in_top3": [f"{l}号" for l in legs_in_top3],
            "race_return": race_return,
            "lines": combo_results,
        })

    roi = (total_return - total_bet) / total_bet * 100
    hits = sum(1 for d in details if d["race_return"] > 0)

    print("单T投注模拟 — 首选做胆，次选+三选+四选做脚")
    print("每注$10，每场C(3,2)=3注=$30")
    print("=" * 60)
    for d in details:
        status = "✅" if d["race_return"] > 0 else "❌"
        legs_info = f"胆入前三: {'是' if d['banker_in_top3'] else '否'}"
        if d["legs_in_top3"]:
            legs_info += f" | 腿入前三: {', '.join(d['legs_in_top3'])}"

        print(f"\nR{d['race_no']} {d['race_name']} {status}")
        print(f"  胆: {d['banker']}  | 脚: {d['legs']}")
        print(f"  {legs_info}")
        print(f"  实际前三: {d['actual_top3']}")
        for line in d["lines"]:
            print(line)
        if d["race_return"] > 0:
            print(f"  本场派彩: ${d['race_return']:.1f}")
        else:
            print(f"  本场派彩: $0")

    print()
    print("=" * 60)
    print(f"总投注: ${total_bet} ({total_bet // 30}场 x $30)")
    print(f"总派彩: ${total_return:.1f}")
    print(f"净盈亏: ${total_return - total_bet:.1f}")
    print(f"ROI: {roi:.0f}%")
    print(f"命中场次: {hits}/{len(details)}")


if __name__ == "__main__":
    main()