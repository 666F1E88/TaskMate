"""领域模型：用 dataclass 表达业务实体，替代散落的 dict。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class User:
    user_id: int
    username: str
    nickname: str = ""
    role: str = "student"
    status: str = "active"


@dataclass
class Page:
    """资料的一页。页码溯源的最小单位。"""

    page_num: int
    text: str
    material_id: int = 0
    filename: str = ""
    is_ddl: bool = False
    page_id: int = 0

    @property
    def char_count(self) -> int:
        return len(self.text)


@dataclass
class Material:
    material_id: int
    user_id: int
    filename: str
    file_type: str
    file_size: int
    page_count: int
    sha256: str
    parse_status: str = "ok"
    upload_time: str = field(default_factory=now)


@dataclass
class RetrievedPage:
    """检索命中页及其相关度分数。"""

    page: Page
    score: float
    term_cover: float


@dataclass
class Flashcard:
    question: str
    answer: str
    source_page: int
    card_id: int = 0
    mastery: str = "new"
    material_id: int = 0
    filename: str = ""


@dataclass
class QARecord:
    question: str
    answer: str
    source_pages: list[str] = field(default_factory=list)
    user_id: int = 0
    material_id: int = 0
    qa_id: int = 0


@dataclass
class DdlItem:
    """从课件识别出的一个截止日期。"""

    sentence: str
    deadline: str
    page_num: int
    material_id: int


@dataclass
class ToolCall:
    """大模型发起的一次工具调用。"""

    id: str
    name: str
    arguments: dict


@dataclass
class AgentResult:
    """智能体一次对话的完整结果：回答 + 轨迹 + 出处。"""

    answer: str
    trace: list[dict] = field(default_factory=list)
    source_pages: list[str] = field(default_factory=list)
    mode: str = ""
