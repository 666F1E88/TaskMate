"""用例 2：溯源问答（主线 2）。问题改写 → BM25 检索 → 构造带证据的 Prompt → LLM 回答 → 强制页码。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import settings
from ..core.models import QARecord, Page, RetrievedPage
from ..infrastructure.database import Database
from ..infrastructure.llm import LLMClient, LLMError
from ..infrastructure.retriever import retrieve_rewritten
from .rewrite import RewriteResult, rewrite

SYSTEM_PROMPT = """你在帮同学复习这门课，回答问题像讲题，不像写报告。

1. 只依据【参考资料】说，资料里没有就直说"资料里没提到这个"，不要自己补。
2. 不要写页码或出处，界面会单独标出来。
3. 先给一句结论，再分点讲清楚。口语一点，别用"综上所述""值得注意的是"这类套话。
4. 涉及术语时用一句话解释，别整段照抄原文。"""

FOLLOWUP_PROMPT = "\n5. 用户是在追问，结合【上一轮回答】补充新的要点，不要重复已经说过的内容。"


def _split_points(text: str) -> list[str]:
    parts = [s.strip() for s in re.split(r"[。；;！!？?\n]+", text) if len(s.strip()) >= 10]
    if not parts:
        t = text.strip()
        return [t[:400]] if t else []
    return parts


def _excerpt(text: str, skip: set[str] | None = None, limit: int = 8) -> str:
    """没有模型时，把命中页整理成要点列表；skip 里的要点不再重复。"""
    parts = _split_points(text)
    if skip:
        parts = [p for p in parts if p not in skip]
    if not parts:
        return ""
    return "\n".join(f"- {p}" for p in parts[:limit])


def _source(hit: RetrievedPage) -> str:
    return f"{hit.page.filename} 第 {hit.page.page_num} 页"


def _answer_points(answer: str) -> set[str]:
    """把上一轮离线答案里的要点还原成集合，追问时跳过已说过的。"""
    out: set[str] = set()
    for line in (answer or "").splitlines():
        s = line.strip()
        if s.startswith(("- ", "· ")):
            s = s[2:].strip()
        if s:
            out.add(s)
    return out


def _offline_answer(rw: RewriteResult, hits: list[RetrievedPage],
                    prev_answer: str, prev_sources: list[str] | None) -> tuple[RetrievedPage, str]:
    """无模型时的回答：优先给上一轮没用过的页，没有新页就补同页剩下的要点。"""
    if rw.is_followup and prev_sources:
        used = set(prev_sources)
        unused = [h for h in hits if _source(h) not in used]
        if unused:
            # 同一份资料里没讲到的页优先，其次才是别的资料
            prev_files = {s.rsplit(" 第 ", 1)[0] for s in prev_sources}
            unused.sort(key=lambda h: 0 if h.page.filename in prev_files else 1)
            return unused[0], "接着上面，资料里还提到：\n" + _excerpt(unused[0].page.text)
        remaining = _excerpt(hits[0].page.text, skip=_answer_points(prev_answer))
        if remaining:
            return hits[0], "除了上面说过的，还有：\n" + remaining
        return hits[0], "这一页的要点刚才已经列完了，资料里没再提到别的。"
    return hits[0], _excerpt(hits[0].page.text)


@dataclass
class QaResult:
    answer: str
    source_pages: list[str]
    hit: bool
    mode: str
    rewrite_note: str = ""


class QaUseCase:
    def __init__(self, db: Database, llm: LLMClient | None):
        self.db = db
        self.llm = llm  # None = 未接入模型

    def _pages(self, user_id: int, material_ids: list[int] | None) -> list[Page]:
        if material_ids is None:
            return self.db.pages_of(user_id)
        pages: list[Page] = []
        for mid in material_ids:
            pages.extend(self.db.pages_of(user_id, mid))
        return pages

    def retrieve_only(self, user_id: int, question: str,
                      material_ids: list[int] | None = None,
                      prev_question: str = "") -> list[RetrievedPage]:
        rw = rewrite(question, prev_question)
        return retrieve_rewritten(rw.queries, self._pages(user_id, material_ids),
                                  core_query=rw.core)

    def build_context(self, hits: list[RetrievedPage]) -> str:
        return "\n\n".join(
            f"【第 {h.page.page_num} 页｜{h.page.filename}】\n{h.page.text}"
            for h in hits
        )

    def execute(self, user_id: int, question: str, persist: bool = True,
                material_ids: list[int] | None = None,
                prev_question: str = "", prev_answer: str = "",
                prev_sources: list[str] | None = None) -> QaResult:
        pages = self._pages(user_id, material_ids)
        rw = rewrite(question, prev_question or "")
        hits = retrieve_rewritten(rw.queries, pages, core_query=rw.core)
        if not hits:
            result = QaResult(settings.no_hit_message, [], False,
                              "已接入模型" if self.llm else "本地检索", rw.note)
            self._save(user_id, question, result, persist)
            return result

        sources = [_source(h) for h in hits]
        if self.llm is None:
            chosen, answer = _offline_answer(rw, hits, prev_answer, prev_sources or None)
            result = QaResult(answer, [_source(chosen)], True, "本地检索", rw.note)
        else:
            context = self.build_context(hits)
            system = SYSTEM_PROMPT + (FOLLOWUP_PROMPT if rw.is_followup and prev_question else "")
            user_txt = ""
            if rw.is_followup and prev_question:
                user_txt += (f"【上一轮问题】{prev_question}\n"
                             f"【上一轮回答】{(prev_answer or '').strip()[-300:]}\n\n")
            user_txt += f"【参考资料】\n{context}\n\n【问题】\n{question}"
            try:
                resp = self.llm.chat([
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_txt},
                ])
                answer = resp.content.strip() or settings.no_hit_message
                if settings.no_hit_message in answer:
                    sources = []
                    result = QaResult(settings.no_hit_message, [], False,
                                      "已接入模型", rw.note)
                else:
                    result = QaResult(answer, sources, True, "已接入模型", rw.note)
            except LLMError as e:
                result = QaResult(f"大模型调用失败：{e}", [], False,
                                  "真实大模型（调用失败）", rw.note)

        self._save(user_id, question, result, persist)
        return result

    def _save(self, user_id: int, question: str, result: QaResult, persist: bool) -> None:
        if persist:
            self.db.add_qa(QARecord(question, result.answer, result.source_pages, user_id))
