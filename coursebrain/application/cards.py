"""用例 3：复习卡片（主线 3）。有模型时提炼考点，没配模型时就地抽取要点，都能出卡。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from ..core.models import Flashcard, Page
from ..infrastructure.database import Database
from ..infrastructure.llm import LLMClient, LLMError

SYSTEM_PROMPT = """你是复习卡片生成器。根据课件内容生成问答卡片，严格返回 JSON 数组：
[{"question":"问题","answer":"简洁答案","source_page":页码}]
要求：
1. 只针对课件中的实质性考点，不要生成"请简述标题"这种空话。
2. source_page 必须是该考点所在页的页码数字。
3. 至少 3 张，最多 8 张。只输出 JSON，不要任何解释文字。"""

# 没配模型时，按句式抽取"主题：定义/分类/用途"就地成卡，离线也能用。
TOPIC_RULES = (
    (re.compile(r"^([^，,。；;：:]{2,14}?)(?:是指|指的是)"), "{}指的是什么？"),
    (re.compile(r"^([^，,。；;：:]{2,14}?)(?:包括|包含)"), "{}包括哪些内容？"),
    (re.compile(r"^([^，,。；;：:]{2,14}?)(?:分为|分成)"), "{}分为哪几类？"),
    (re.compile(r"^([^，,。；;：:]{2,14}?)(?:用于|用来)"), "{}用来做什么？"),
    (re.compile(r"^([^，,。；;：:]{2,10}?)(?:是)"), "{}是什么？"),
)
SENTENCE_SPLIT_RE = re.compile(r"[。；;！!？?\n]+")


@dataclass
class CardResult:
    ok: bool
    cards: list[Flashcard]
    error: str = ""
    reused: int = 0
    added: int = 0      # 本次真正生成卡片的资料份数
    skipped: int = 0    # 之前就整理过、这次跳过的份数


def local_cards(pages: list[Page], limit: int = 6) -> list[Flashcard]:
    """从原文里挑出"X 包括…""X 用于…"这类句子，做成问答卡。"""
    cards: list[Flashcard] = []
    seen: set[str] = set()
    for page in pages:
        for sentence in SENTENCE_SPLIT_RE.split(page.text):
            text = sentence.strip()
            if not 12 <= len(text) <= 160:
                continue
            for pattern, template in TOPIC_RULES:
                match = pattern.match(text)
                if not match:
                    continue
                topic = match.group(1).strip(" 的：:").rstrip("应要需")
                if len(topic) < 2 or topic in seen:
                    break
                seen.add(topic)
                cards.append(Flashcard(template.format(topic), text, page.page_num))
                break
            if len(cards) >= limit:
                return cards
    return cards


MASTERY_LABELS = {"new": "未复习", "known": "已掌握", "unknown": "待巩固"}


def mastery_stats(cards: list[Flashcard]) -> dict:
    """统计一组卡片的掌握情况（自测用）：总数 / 已掌握 / 待巩固 / 未复习 / 掌握率。"""
    total = len(cards)
    known = sum(1 for c in cards if c.mastery == "known")
    unknown = sum(1 for c in cards if c.mastery == "unknown")
    new = sum(1 for c in cards if c.mastery not in ("known", "unknown"))
    return {
        "total": total,
        "known": known,
        "unknown": unknown,
        "new": new,
        "rate": round(known / total, 4) if total else 0.0,
    }


class FlashcardUseCase:
    def __init__(self, db: Database, llm: LLMClient | None):
        self.db = db
        self.llm = llm

    def execute(self, user_id: int, material_id: int, count: int = 5) -> CardResult:
        done = [c for c in self.db.cards_of(user_id) if c.material_id == material_id]
        if done:
            return CardResult(True, done, reused=len(done))

        pages: list[Page] = [p for p in self.db.pages_of(user_id, material_id) if len(p.text.strip()) > 15]
        if not pages:
            return CardResult(False, [], "这份资料内容太少，提不出卡片")

        if self.llm is None:
            cards = local_cards(pages)
            if not cards:
                return CardResult(False, [], "这份资料句式比较散，暂时提不出成型的卡片")
            self.db.add_cards(user_id, material_id, cards)
            return CardResult(True, cards)

        # 分批送，避免单页过长；取前 12 页
        sample = "\n\n".join(f"【第 {p.page_num} 页】\n{p.text[:600]}" for p in pages[:12])
        try:
            resp = self.llm.chat([
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"课件内容：\n{sample}\n\n请生成 {count} 张卡片。"},
            ])
            cards = self._parse(resp.content, pages)
        except LLMError as e:
            return CardResult(False, [], f"这次没连上模型（{e}），稍后再试")
        except (json.JSONDecodeError, ValueError):
            return CardResult(False, [], "这次的结果没解析出来，再点一次试试")

        if len(cards) < 3:
            return CardResult(False, [], "生成的卡片太少，再点一次试试")
        self.db.add_cards(user_id, material_id, cards)
        return CardResult(True, cards)

    def execute_all(self, user_id: int, material_ids: list[int]) -> CardResult:
        """一次把多份资料都过一遍，已有卡片的资料自动跳过。"""
        existing = {c.material_id for c in self.db.cards_of(user_id)}
        cards: list[Flashcard] = []
        errors, reused, added, skipped = [], 0, 0, 0
        for mid in material_ids:
            had = mid in existing
            result = self.execute(user_id, mid)
            reused += result.reused
            if had:
                skipped += 1
            if result.ok:
                cards.extend(result.cards)
                if not had:
                    added += 1
            else:
                errors.append(result.error)
        if not cards:
            return CardResult(False, [], errors[0] if errors else "还没生成出卡片")
        return CardResult(True, cards, "；".join(errors), reused, added, skipped)

    def _parse(self, raw: str, pages: list[Page]) -> list[Flashcard]:
        text = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("cards", [])
        valid_pages = {p.page_num for p in pages}
        cards = []
        for item in data:
            page = int(item.get("source_page", 0))
            if page not in valid_pages:
                page = pages[0].page_num
            cards.append(Flashcard(str(item.get("question", "")).strip(),
                                   str(item.get("answer", "")).strip(), page))
        return [c for c in cards if c.question and c.answer]
