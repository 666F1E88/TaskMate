"""依赖组装：一个工厂把所有层接起来。上层只依赖这个容器，不直接 new 各层。"""
from __future__ import annotations

from dataclasses import dataclass

from .agent.agent import CourseAgent
from .agent.tools import ToolDispatcher
from .application.cards import FlashcardUseCase
from .application.ddl import DdlUseCase
from .application.ingest import IngestUseCase
from .application.qa import QaUseCase
from .config import apply_db_overrides, settings
from .infrastructure.database import Database
from .infrastructure.llm import LLMClient, LLMError


@dataclass
class Container:
    db: Database
    qa: QaUseCase
    ingest: IngestUseCase
    cards: FlashcardUseCase
    ddl: DdlUseCase
    agent: CourseAgent
    mode: str

    @property
    def is_real_ai(self) -> bool:
        return not settings.use_mock


def build() -> Container:
    db = Database()
    apply_db_overrides(db)
    llm = None
    if not settings.use_mock:
        try:
            llm = LLMClient()
        except LLMError:
            llm = None

    qa = QaUseCase(db, llm)
    ingest = IngestUseCase(db)
    cards = FlashcardUseCase(db, llm)
    ddl = DdlUseCase(db, settings.todo_db)
    dispatcher = ToolDispatcher(db, qa, ingest, cards, ddl)
    agent = CourseAgent(db, dispatcher, llm)
    return Container(db, qa, ingest, cards, ddl, agent, settings.mode_label)
