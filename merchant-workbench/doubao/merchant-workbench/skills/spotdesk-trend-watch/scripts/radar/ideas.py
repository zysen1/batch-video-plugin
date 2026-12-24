"""本地标题匹配。只提供拍摄灵感，不预测流量。"""

import json
from pathlib import Path
import re

# 与浏览器版共用检索词、标题规则和镜头建议。检索词依次为英语、德语、日语。
_DATA = json.loads(Path(__file__).with_name("ideas.json").read_text(encoding="utf-8"))


def localize(market, query):
    terms = _DATA["searchTerms"].get(query)
    return terms[{"DE": 1, "JP": 2}.get(market, 0)] if terms else query


def _pattern(words):
    # 拉丁文词匹配边界，汉字和假名可直接在句子中匹配。
    return re.compile("|".join(
        re.escape(word) if re.search(r"[\u3040-\u9fff]", word)
        else r"(?<!\w)" + re.escape(word) + r"(?!\w)"
        for word in words.split("|")
    ), re.IGNORECASE)


_RULES = [(_pattern(row["words"]), row["visual"], row["idea"], row["products"])
          for row in _DATA["scenes"]]
_SENSITIVE = _pattern(_DATA["sensitive"])


def suggest_visual(title):
    """仅匹配给定文本。无依据或涉及负面事件的标题不自动给出建议。"""
    if not _SENSITIVE.search(title):
        rules = _RULES
        if "トレーニングキャンプ" in title or "春季キャンプ" in title:
            rules = (rule for rule in _RULES if rule[1] != "背包视角")
        for pattern, scene, idea, products in rules:
            matches = pattern.findall(title)
            if matches:
                return dict(visual=scene, idea=idea, products=products.copy(),
                            matched=list(dict.fromkeys(matches))[:4])
    return dict(visual="", idea="", products=[], matched=[])
