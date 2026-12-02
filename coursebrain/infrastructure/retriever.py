"""BM25 检索 + 双阈值拒答。自实现、零依赖。

拒答是本项目的核心诚信机制：宁可说"资料里没提到这个"，也不编造。
双阈值 = 相关度分数阈值 + 问题实词覆盖率阈值，防止虚词微弱命中导致误答。
"""
from __future__ import annotations

import math
import re
from collections import Counter

from ..core.models import Page, RetrievedPage
from ..config import settings

STOPWORDS = set("的了是在和与及或这那我你他她它们个把被从对为以之其有什么多少哪怎么请帮我一下问题请问关于".split())
TOKEN_RE = re.compile(r"[\u4e00-\u9fff]+|[a-zA-Z0-9]+")


def tokenize(text: str) -> list[str]:
    """中文按 2-gram 切分，英文/数字按词切分。"""
    tokens = []
    for seg in TOKEN_RE.findall(text.lower()):
        if re.match(r"[a-z0-9]", seg):
            if len(seg) > 1:
                tokens.append(seg)
        elif len(seg) == 1:
            tokens.append(seg)
        else:
            tokens.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    return [t for t in tokens if t not in STOPWORDS]


class BM25:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs: list[Counter] = []
        self.df: Counter = Counter()
        self.avg_len = 0.0

    def fit(self, texts: list[str]) -> "BM25":
        self.docs = [Counter(tokenize(t)) for t in texts]
        self.df = Counter()
        for doc in self.docs:
            self.df.update(doc.keys())
        self.avg_len = sum(sum(d.values()) for d in self.docs) / max(len(self.docs), 1)
        return self

    def score(self, query: str, idx: int) -> float:
        doc = self.docs[idx]
        doc_len = sum(doc.values())
        total = 0.0
        for term in set(tokenize(query)):
            tf = doc.get(term, 0)
            if not tf:
                continue
            n = self.df.get(term, 0)
            idf = math.log(1 + (len(self.docs) - n + 0.5) / (n + 0.5))
            denom = tf + self.k1 * (1 - self.b + self.b * doc_len / max(self.avg_len, 1))
            total += idf * (tf * (self.k1 + 1)) / denom
        return total


def retrieve(query: str, pages: list[Page], top_k: int | None = None) -> list[RetrievedPage]:
    """检索相关页。分数过低或问题实词覆盖率过低 → 返回空（触发拒答）。"""
    if not pages:
        return []
    k = top_k or settings.top_k
    bm = BM25().fit([p.text for p in pages])
    query_terms = set(tokenize(query))
    scored = []
    for i, page in enumerate(pages):
        score = bm.score(query, i)
        if score <= 0:
            continue
        page_terms = set(tokenize(page.text))
        cover = len(query_terms & page_terms) / max(len(query_terms), 1)
        if score >= settings.min_score and cover >= settings.min_term_cover:
            scored.append(RetrievedPage(page, score, cover))
    scored.sort(key=lambda r: -r.score)
    return scored[:k]
