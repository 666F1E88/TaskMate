"""用例 4：DDL 联动。识别 → 用户确认 → 写回待办库。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..core.models import DdlItem
from ..infrastructure.database import Database
from ..infrastructure.text import DDL_DATE_PATTERNS, find_ddl_dates, normalize_date

PREFIX_RE = re.compile(r"^(?:本章|本节)?作业安排[:：]\s*")
DATE_TOKEN_RE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}\s*月\s*\d{1,2}\s*[日号]")
CLAUSE_SPLIT_RE = re.compile(r"[。；;！!？?\n]+")
SUBMIT_RE = re.compile(r"(?:需要)?(?:提交|交作业|截止|到期|完成)")


@dataclass
class DdlResult:
    ok: bool
    message: str
    item: DdlItem | None = None


def _clause_title(clause: str) -> str:
    """把一整句课件原文压成可入待办的短任务名，避免整段重复。"""
    text = PREFIX_RE.sub("", clause.strip())
    text = DATE_TOKEN_RE.sub("", text)
    text = SUBMIT_RE.split(text, maxsplit=1)[0]
    text = re.sub(r"^(?:请在|请提前|提前|请)+", "", text)
    text = text.strip(" ，,、：:；;。")
    return text[:60] or "课程作业"


def _similar_title(a: str, b: str) -> bool:
    """同一截止日期下，用二元组重合度判断是否同一条待办。"""
    def bigrams(text: str) -> set[str]:
        norm = re.sub(r"[^\w\u4e00-\u9fff]", "", text)
        return {norm[i:i + 2] for i in range(len(norm) - 1)}

    left, right = bigrams(a), bigrams(b)
    if not left or not right:
        return False
    return len(left & right) / min(len(left), len(right)) >= 0.6


def _dates_with_positions(text: str) -> list[tuple[int, str]]:
    """返回 (日期在句中的起始位置, 归一化日期)，用于把日期和前面的任务名配对。"""
    found = []
    for pat in DDL_DATE_PATTERNS:
        for m in re.finditer(pat, text):
            groups = m.groups()
            if len(groups) == 3:
                date = f"{int(groups[0]):04d}-{int(groups[1]):02d}-{int(groups[2]):02d}"
            else:
                date = normalize_date(int(groups[0]), int(groups[1]))
            found.append((m.start(), date))
    return sorted(set(found))


def _title_before_date(clause: str, pos: int) -> str:
    """取日期之前的短语作为任务名；逗号前的内容也算同一句作业安排。"""
    prefix = clause[:pos]
    parts = [p.strip() for p in re.split(r"[，,]", prefix) if p.strip()]
    if not parts:
        return "课程作业"
    return _clause_title(parts[-1] if parts[-1] else parts[-2])


class DdlUseCase:
    """识别与同步分离：识别自动做，同步必须用户确认后调用（A5 的确认环节）。"""

    def __init__(self, db: Database, todo_db_path: str):
        self.db = db
        self.todo_db_path = todo_db_path

    def detect(self, user_id: int, material_ids: list[int] | None = None) -> list[DdlItem]:
        items = []
        seen = set()
        pages = []
        if material_ids is None:
            pages = self.db.pages_of(user_id)
        else:
            for mid in material_ids:
                pages.extend(self.db.pages_of(user_id, mid))
        for page in pages:
            if not page.is_ddl:
                continue
            for line in page.text.splitlines():
                for clause in CLAUSE_SPLIT_RE.split(line):
                    clause = clause.strip()
                    if not clause or not find_ddl_dates(clause):
                        continue
                    for pos, date in _dates_with_positions(clause):
                        title = _title_before_date(clause, pos)
                        key = (title, date)
                        if key in seen:
                            continue
                        seen.add(key)
                        items.append(DdlItem(title, date, page.page_num, page.material_id))
        return items

    def sync(self, item: DdlItem, priority: str = "高") -> DdlResult:
        """用户点确认后调用：写入待办库。"""
        import sqlite3
        from pathlib import Path

        Path(self.todo_db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.todo_db_path)
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS todos (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                  done INTEGER DEFAULT 0, priority TEXT DEFAULT '中', duration TEXT DEFAULT '未知',
                  deadline TEXT DEFAULT '无', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                  source_material_id INTEGER DEFAULT 0, source_page INTEGER DEFAULT 0)
            """)
            old_titles = [r[0] for r in conn.execute(
                "SELECT title FROM todos WHERE deadline=?", (item.deadline,)
            ).fetchall()]
            for old in old_titles:
                if _similar_title(old, item.sentence):
                    return DdlResult(True, f"待办已存在：{old}（截止 {item.deadline}）", item)
            conn.execute(
                "INSERT INTO todos(title,priority,deadline,source_material_id,source_page) VALUES(?,?,?,?,?)",
                (item.sentence, priority, item.deadline, item.material_id, item.page_num))
            conn.commit()
        finally:
            conn.close()
        return DdlResult(True, f"已加入待办：{item.sentence}（截止 {item.deadline}）", item)
