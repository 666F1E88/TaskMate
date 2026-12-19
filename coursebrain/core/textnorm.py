"""中文文本归一与切词：检索、问题改写共用同一套停用与去噪规则。

把"有哪/哪些/怎么/什么"这类疑问短语和"的、了、是"这类单字虚词先去掉，
再按 2-gram 切分，避免跨词噪声稀释相关度、拉低覆盖率。
"""
from __future__ import annotations

import re

STOPWORDS = set(
    "的了是在和与及或这那我你他她它们个把被从对为以之其有什么多少哪怎么请帮我一下问题请问关于".split()
)

# 单字虚词（切 2-gram 前逐字去掉）
STOP_CHARS = set("的地得了吗呢啊吧呀是在和与及或这那我你他她它们个把被从对为以之其有请帮")

# 疑问 / 追问 / 指代 / 语气短语（整词去掉，按"长词在前"排列）
NOISE_WORDS = [
    "为什么叫", "为什么", "怎么样", "怎么用", "怎么选", "怎么做", "怎么",
    "是什么", "什么", "有哪些", "哪些", "哪个", "哪里", "如何", "多少",
    "是否", "可以", "请问", "一下", "能不能", "有没有",
    "这个名字", "那个名字", "除了", "还有", "另外", "其它", "其他",
    "继续", "接着", "补充", "再讲", "第一点", "第二点", "第三点",
    "上面", "刚才", "前面", "这个", "那个", "这种", "这样", "它",
    "吗", "呢", "啊", "吧", "呀",
]

TOKEN_RE = re.compile(r"[\u4e00-\u9fff]+|[a-zA-Z0-9]+")


def strip_noise(text: str) -> str:
    """去掉疑问、追问、指代等短语，只留主题词。"""
    s = text.lower()
    for w in NOISE_WORDS:
        s = s.replace(w, " ")
    return " ".join(s.split())


def tokenize(text: str) -> list[str]:
    """中文按 2-gram 切分，英文/数字按词切分。"""
    tokens: list[str] = []
    for seg in TOKEN_RE.findall(strip_noise(text)):
        if re.match(r"[a-z0-9]", seg):
            if len(seg) > 1:
                tokens.append(seg)
            continue
        seg = "".join(ch for ch in seg if ch not in STOP_CHARS)
        if len(seg) == 1:
            tokens.append(seg)
        elif len(seg) > 1:
            tokens.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    return [t for t in tokens if t not in STOPWORDS]
