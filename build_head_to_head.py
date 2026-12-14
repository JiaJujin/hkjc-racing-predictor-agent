"""Build horse-vs-horse head-to-head matrix from Tianxi results CSVs.

For every race, record pairwise outcomes: horse A beat horse B if A placed ahead of B.
Output: data/head_to_head.json — keyed by sorted horse codes (e.g. "J076|K054").

Also builds jockey/trainer-vs-jockey/trainer within-race records for the "骑练内战" factor.
Output: data/jt_head_to_head.json
"""

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

TIANXI_DIR = Path("data/tianxi_raw")
OUT_H2H = Path("data/head_to_head.json")
OUT_JT_H2H = Path("data/jt_head_to_head.json")


def extract_code(name: str) -> str:
    """Extract HKJC horse code from tianxi name like '聖托里尼 (J076)' → 'J076'."""
    m = re.search(r'\(([A-Z]\d+)\)', name)
    return m.group(1) if m else name


def main():
    # ── Head-to-head: (horse_a, horse_b) → {a_wins, b_wins, races} ──
    h2h: dict[tuple, dict] = defaultdict(lambda: {"races": 0, "wins": {}})

    # ── JT head-to-head: (jockey|trainer) pair A vs pair B in same race ──
    jt_h2h: dict[tuple, dict] = defaultdict(lambda: {"races": 0, "wins": {}})

    files = sorted(TIANXI_DIR.glob("results_*.csv"))
    total_races = 0
    total_pairs = 0

    print(f"Processing {len(files)} tianxi result CSVs...", file=sys.stderr)

    for fp in files:
        # Group by (date, venue, race_no)
        race_map: dict[tuple, list[dict]] = defaultdict(list)
        try:
            with open(fp, encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    hn = row.get("horse_name", "").strip()
                    if not hn:
                        continue
                    place_str = row.get("place", "").strip()
                    if not place_str.isdigit():
                        continue
                    place = int(place_str)
                    race_key = (row["date"], row["venue"], int(row["race_no"]))

                    race_map[race_key].append({
                        "horse_code": extract_code(hn),
                        "horse_name": hn,
                        "place": place,
                        "jockey": (row.get("jockey") or "").strip(),
                        "trainer": (row.get("trainer") or "").strip(),
                    })
        except Exception as exc:
            print(f"  Skip {fp.name}: {exc}", file=sys.stderr)
            continue

        # Process each race's pairs
        for race_key, entries in race_map.items():
            total_races += 1
            n = len(entries)
            for i in range(n):
                for j in range(i + 1, n):
                    a = entries[i]
                    b = entries[j]

                    # ── Horse head-to-head (keyed by horse_code) ──
                    codes = sorted([a["horse_code"], b["horse_code"]])
                    hkey = (codes[0], codes[1])
                    h2h[hkey]["races"] += 1
                    if a["place"] < b["place"]:
                        h2h[hkey]["wins"][a["horse_code"]] = h2h[hkey]["wins"].get(a["horse_code"], 0) + 1
                    elif b["place"] < a["place"]:
                        h2h[hkey]["wins"][b["horse_code"]] = h2h[hkey]["wins"].get(b["horse_code"], 0) + 1

                    # ── JT head-to-head (jockey|trainer combo vs combo) ──
                    if a["jockey"] and a["trainer"] and b["jockey"] and b["trainer"]:
                        jt_a = f"{a['jockey']}|{a['trainer']}"
                        jt_b = f"{b['jockey']}|{b['trainer']}"
                        if jt_a != jt_b:
                            jt_combo = tuple(sorted([jt_a, jt_b]))
                            jt_h2h[jt_combo]["races"] += 1
                            if a["place"] < b["place"]:
                                jt_h2h[jt_combo]["wins"][jt_a] = jt_h2h[jt_combo]["wins"].get(jt_a, 0) + 1
                            elif b["place"] < a["place"]:
                                jt_h2h[jt_combo]["wins"][jt_b] = jt_h2h[jt_combo]["wins"].get(jt_b, 0) + 1

                    total_pairs += 1

    print(f"Processed {total_races} races, {total_pairs} horse pairs", file=sys.stderr)

    # ── Filter & format horse H2H ──
    h2h_out = {}
    for (ca, cb), data in h2h.items():
        if data["races"] < 2:
            continue
        wa = data["wins"].get(ca, 0)
        wb = data["wins"].get(cb, 0)
        total = wa + wb
        if total == 0:
            continue
        h2h_out[f"{ca}|{cb}"] = {
            "races": data["races"],
            "a": ca, "a_wins": wa,
            "b": cb, "b_wins": wb,
            "a_dominance": round(wa / total, 3) if total > 0 else 0,
        }

    # ── Filter & format JT H2H ──
    jt_out = {}
    for (ja, jb), data in jt_h2h.items():
        if data["races"] < 3:  # need more meetings for JT combos
            continue
        wa = data["wins"].get(ja, 0)
        wb = data["wins"].get(jb, 0)
        total = wa + wb
        if total == 0:
            continue
        jt_out[f"{ja}|{jb}"] = {
            "races": data["races"],
            "a": ja, "a_wins": wa,
            "b": jb, "b_wins": wb,
            "a_dominance": round(wa / total, 3) if total > 0 else 0,
        }

    OUT_H2H.parent.mkdir(parents=True, exist_ok=True)
    OUT_H2H.write_text(json.dumps(h2h_out, ensure_ascii=False), encoding="utf-8")
    OUT_JT_H2H.write_text(json.dumps(jt_out, ensure_ascii=False), encoding="utf-8")

    print(f"Horse H2H: {len(h2h_out)} pairs → {OUT_H2H}", file=sys.stderr)
    print(f"JT H2H: {len(jt_out)} pairs → {OUT_JT_H2H}", file=sys.stderr)

    # Show some samples
    print("\nTop 5 horse rivalries (most meetings):", file=sys.stderr)
    for i, (key, data) in enumerate(sorted(h2h_out.items(), key=lambda x: -x[1]["races"])[:5]):
        print(f"  {key}: {data['races']}次同场, {data['a']} {data['a_wins']}胜 vs {data['b']} {data['b_wins']}胜",
              file=sys.stderr)

    print("\nTop 5 JT rivalries:", file=sys.stderr)
    for i, (key, data) in enumerate(sorted(jt_out.items(), key=lambda x: -x[1]["races"])[:5]):
        print(f"  {key}: {data['races']}次同场", file=sys.stderr)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    main()