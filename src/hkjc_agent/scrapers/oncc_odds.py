"""Scrape live odds from racing.on.cc (東方日報馬經).

URL format: https://racing.on.cc/racing/rat/current/rjrata{race:04d}x0.html
Odds are in a regular HTML table: <table class="stable">
Each horse row: <td>no</td> <td><a>name</a></td> <td><font>win</font></td> <td><font>place</font></td>
"""
import re
from urllib.request import Request

from ..http_retry import http_get_text

BASE = "https://racing.on.cc/racing/rat/current/rjrata{race:04d}x0.html"


def fetch_oncc_odds(race_no: int) -> dict[int, dict]:
    """Fetch WIN/PLACE odds from on.cc for a given race number."""
    url = BASE.format(race=race_no)
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    html = http_get_text(req, timeout=15, retries=2, label="on.cc Odds", encoding="big5")
    return parse_oncc_html(html)


def parse_oncc_html(html: str) -> dict[int, dict]:
    """Parse on.cc odds page.

    The odds table uses ``<table class=\"stable\">`` with rows like::

        <tr class=\"trf\">
            <td>1</td>
            <td><A HREF=...>HORSE_NAME</A></td>
            <td><font color=\"...\">32</font></td>
            <td><font color=\"...\">8.9</font></td>
        </tr>

    Horse number is in the first <td>, WIN odds in the third, PLACE in the fourth.
    Rows with alternating ``trf`` / ``trs`` class are regular horse data rows.
    """
    odds: dict[int, dict] = {}

    # ── Step 1: find the odds table ──
    # Look for <table class="stable"> blocks
    tables = re.findall(r'<table[^>]*class="stable"[^>]*>(.*?)</table>', html, re.S | re.I)
    if not tables:
        return odds

    # ── Step 2: parse horse rows ──
    for table_html in tables:
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, re.S | re.I)
        for row_html in rows:
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row_html, re.S | re.I)
            if len(cells) < 4:
                continue

            # Clean cell 0 (horse_no)
            horse_no_text = re.sub(r"<[^>]+>", "", cells[0]).strip()
            if not horse_no_text.isdigit():
                continue
            horse_no = int(horse_no_text)
            if horse_no < 1 or horse_no > 14:
                continue

            # Clean cell 2 (win odds) - may contain <font> tags
            win_text = re.sub(r"<[^>]+>", "", cells[2]).strip()
            # Clean cell 3 (place odds)
            place_text = re.sub(r"<[^>]+>", "", cells[3]).strip()

            try:
                win = float(win_text)
                place = float(place_text)
            except ValueError:
                continue

            if win > 1.0:
                odds[horse_no] = {"win": win, "place": place}

    return odds

if __name__ == "__main__":
    import sys
    rn = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    o = fetch_oncc_odds(rn)
    print(f"R{rn}: {len(o)} horses")
    for k in sorted(o):
        print(f"  #{k:2d}: W{o[k]['win']:5.1f}  P{o[k]['place']:4.1f}")