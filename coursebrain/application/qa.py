"""用例 2：溯源问答（主线 2）。BM25 检索 → 构造带证据的 Prompt → LLM 回答 → 强制页码。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import settings
from ..core.models import Material, QARecord, RetrievedPage
from ..infrastructure.database import Database
from ..infrastructure.llm import LLMClient, LLMError
from ..infrastructure.retriever import retrieve

SYSTEM_PROMPT = """你在帮同学复习这门课，回答问题像讲题，不像写报告。

1. 只依据【参考资料】说，资料里没有就直说"资料里没提到这个"，不要自己补。
2. 不要写页码或出处，界面会单独标出来。
3. 先给一句结论，再分点讲清楚。口语一点，别用"综上所述""值得注意的是"这类套话。
4. 涉及术语时用一句话解释，别整段照抄原文。"""


def _excerpt(text: str) -> str:
    """没有模型时，把命中页整理成要点列表；一页最多 8 条，基本覆盖整页内容。"""
    parts = [s.strip() for s in re.split(r"[。；;！!？?\n]+", text) if len(s.strip()) >= 10]
    if not parts:
        return text[:400].strip()
    return "\n".join(f"- {p}" for p in parts[:8])


@dataclass
class QaResult:
    answer: str
    source_pages: list[str]
    hit: bool
    mode: str


class QaUseCase:
    def __init__(self, db: Database, llm: LLMClient | None):
        self.db = db
        self.llm = llm  # None = 未接入模型

    def retrieve_only(self, user_id: int, question: str,
                      material_ids: list[int] | None = None) -> list[RetrievedPage]:
        if material_ids is None:
            pages = self.db.pages_of(user_id)
        else:
            pages = []
            for mid in material_ids:
                pages.extend(self.db.pages_of(user_id, mid))
        return retrieve(question, pages)

    def build_context(self, hits: list[RetrievedPage]) -> str:
        return "\n\n".join(
            f"【第 {h.page.page_num} 页｜{h.page.filename}】\n{h.page.text}"
            for h in hits
        )

    def execute(self, user_id: int, question: str, persist: bool = True,
                material_ids: list[int] | None = None) -> QaResult:
        hits = self.retrieve_only(user_id, question, material_ids)
        if not hits:
            result = QaResult(settings.no_hit_message, [], False,
                              "已接入模型" if self.llm else "本地检索")
            self._save(user_id, question, result, persist)
            return result

        sources = [f"{h.page.filename} 第 {h.page.page_num} 页" for h in hits]
        if self.llm is None:
            answer = _excerpt(hits[0].page.text)
            result = QaResult(answer, sources, True, "本地检索")
        else:
            context = self.build_context(hits)
            try:
                resp = self.llm.chat([
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"【参考资料】\n{context}\n\n【问题】\n{question}"},
                ])
                answer = resp.content.strip() or settings.no_hit_message
                if settings.no_hit_message in answer:
                    sources = []
                    result = QaResult(settings.no_hit_message, [], False, "已接入模型")
                else:
                    result = QaResult(answer, sources, True, "已接入模型")
            except LLMError as e:
                result = QaResult(f"大模型调用失败：{e}", [], False, "真实大模型（调用失败）")

        self._save(user_id, question, result, persist)
        return result

    def _save(self, user_id: int, question: str, result: QaResult, persist: bool) -> None:
        if persist:
            self.db.add_qa(QARecord(question, result.answer, result.source_pages, user_id))
