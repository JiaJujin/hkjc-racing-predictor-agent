"""星島頭條名家貼士共识分 — 从racing-tips页面提取马评人推荐

URL: https://www.stheadline.com/racing-tips/名家專欄
格式: 「马名」在标题中，如 "馬觀微全日心水│「實力加」..."
"""
from __future__ import annotations
import re, json
from collections import defaultdict
from urllib.request import Request

from ..http_retry import http_get_text

TIPS_URL = "https://www.stheadline.com/racing-tips/%E5%90%8D%E5%AE%B6%E5%B0%88%E6%AC%84"


def fetch_tips_consensus(race_entries: dict[int, str]) -> dict[int, dict]:
    """抓取名家贴士并计算共识分。

    race_entries: {horse_no: horse_name} 当天所有马匹
    返回: {horse_no: {tipsters: [name], count: int, consensus_score: int}}
    """
    try:
        html = _fetch_html()
        tips = _extract_tips(html)
    except Exception:
        return {}

    # 建立马名→马号映射
    name_to_no: dict[str, int] = {}
    for hn, name in race_entries.items():
        name_to_no[name] = hn

    # 匹配
    consensus: dict[int, dict] = defaultdict(lambda: {"tipsters": [], "count": 0})
    for tipster, horse_name in tips:
        hn = name_to_no.get(horse_name)
        if hn:
            consensus[hn]["tipsters"].append(tipster)
            consensus[hn]["count"] = len(consensus[hn]["tipsters"])

    # 评分: 1人推=1分, 2人=3分, 3人+=5分
    for hn, info in consensus.items():
        cnt = info["count"]
        if cnt >= 3: info["consensus_score"] = 5
        elif cnt >= 2: info["consensus_score"] = 3
        else: info["consensus_score"] = 1

    return dict(consensus)


def _fetch_html() -> str:
    req = Request(TIPS_URL, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "text/html",
    })
    return http_get_text(req, timeout=15, retries=2, label="Tips Consensus")


def _extract_tips(html: str) -> list[tuple[str, str]]:
    """从HTML中提取(马评人, 马名)对"""
    tips = []

    # 找所有链接中的「马名」
    pattern = re.compile(
        r'<a[^>]*href="[^"]*racing-tips[^"]*"[^>]*>'
        r'(.*?)'  # 全部标题文本
        r'</a>',
        re.S | re.I
    )

    for m in pattern.finditer(html):
        title_raw = re.sub(r'<[^>]+>', '', m.group(1)).strip()
        title = title_raw.replace('&nbsp;', ' ').replace('&#39;', "'")

        # 提取「马名」
        horse_match = re.findall(r'「(.+?)」', title)
        if not horse_match:
            continue

        # 提取马评人（│前面的部分或标题开头）
        tipster_match = re.match(r'^(.+?)[│|]', title)
        tipster = tipster_match.group(1).strip() if tipster_match else "名家"

        for horse_name in horse_match:
            horse_name = horse_name.strip()
            if len(horse_name) >= 2 and len(horse_name) <= 6:
                tips.append((tipster, horse_name))

    return tips


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    # 测试: 用今天R1的马名
    test_entries = {
        1: "新力驕", 2: "靖哥哥", 3: "閃電星福", 4: "錶之無限",
        5: "同有運", 6: "魅力知福", 7: "萬里雲", 8: "高感",
        9: "傳承效應", 10: "爆熱", 11: "不勞而獲", 12: "怡昌奇兵",
        13: "鑽得勝", 14: "星之願",
    }
    # 加上其他场次的常见马名
    all_entries = {
        **test_entries,
        101: "實力加", 102: "星球勇士", 103: "我最好",
        104: "遨遊波士", 105: "天天更好", 106: "嘉應光彩",
        107: "首飾天空", 108: "超輕鬆", 109: "佰勝金龍",
        110: "光年程祥", 111: "明德輝煌", 112: "利高八斗",
    }

    consensus = fetch_tips_consensus(all_entries)
    print(f"名家贴士共识:")
    for hn, info in sorted(consensus.items(), key=lambda x: -x[1]["count"]):
        name = all_entries.get(hn, f"马{hn}")
        print(f"  {name}: {info['count']}人推 ({', '.join(info['tipsters'])}) 共识分={info['consensus_score']}")