"""BM25 检索 + 双阈值拒答。自实现、零依赖。

拒答是本项目的核心诚信机制：宁可说"资料里没提到这个"，也不编造。
双阈值 = 相关度分数阈值 + 问题实词覆盖率阈值，防止虚词微弱命中导致误答。

支持多查询合并检索：问题改写（同义扩展 / 追问补全 / 意图补词）后的
多条查询分别打分取最高，但覆盖率与拒答仍以原问题核心词为准，
保证"换个说法能命中"的同时不放宽拒答底线。
"""
from __future__ import annotations

import math
from collections import Counter

from ..config import settings
from ..core.models import Page, RetrievedPage
from ..core.textnorm import tokenize  # noqa: F401  （旧引用仍从本模块导入）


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


def retrieve_rewritten(queries: list[str], pages: list[Page],
                       core_query: str = "", top_k: int | None = None) -> list[RetrievedPage]:
    """多查询检索。

    queries      —— 原问题 + 同义扩展 + 意图补词 +（追问时的）上一问主题
    core_query   —— 原问题的核心词，只用于计算覆盖率（拒答判定不被改写放宽）
    """
    if not pages or not queries:
        return []
    k = top_k or settings.top_k
    bm = BM25().fit([p.text for p in pages])
    base_terms = set(tokenize(core_query)) or set(tokenize(queries[0]))
    scored: list[RetrievedPage] = []
    for i, page in enumerate(pages):
        score = max((bm.score(q, i) for q in queries), default=0.0)
        if score <= 0:
            continue
        page_terms = set(tokenize(page.text))
        cover = len(base_terms & page_terms) / max(len(base_terms), 1)
        if score >= settings.min_score and cover >= settings.min_term_cover:
            scored.append(RetrievedPage(page, score, cover))
    scored.sort(key=lambda r: -r.score)
    return scored[:k]


def retrieve(query: str, pages: list[Page], top_k: int | None = None) -> list[RetrievedPage]:
    """检索相关页（单查询入口，保留给旧调用方）。"""
    return retrieve_rewritten([query], pages, core_query=query, top_k=top_k)
