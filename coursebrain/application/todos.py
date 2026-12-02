"""待办清单读写：课件识别确认、自己添加、完成与删除都走这里。

待办库与主程序共用，表结构一致，界面添加与课件识别写同一张表。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from ..config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS todos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  done INTEGER DEFAULT 0, priority TEXT DEFAULT '中', duration TEXT DEFAULT '未知',
  deadline TEXT DEFAULT '无', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  source_material_id INTEGER DEFAULT 0, source_page INTEGER DEFAULT 0)
"""


def _connect() -> sqlite3.Connection:
    Path(settings.todo_db).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.todo_db)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    return conn


def list_todos() -> list[dict]:
    """未完成的在前，其余按截止日期从近到远。"""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, title, deadline, priority, done, source_material_id, source_page "
            "FROM todos ORDER BY done, deadline, id"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_todo(title: str, deadline: str, priority: str = "中",
             material_id: int = 0, page: int = 0) -> int:
    title = title.strip()
    if not title:
        return 0
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO todos(title, priority, deadline, source_material_id, source_page) "
            "VALUES(?,?,?,?,?)",
            (title[:80], priority, deadline, material_id, page),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def set_done(todo_id: int, done: bool = True) -> None:
    conn = _connect()
    try:
        conn.execute("UPDATE todos SET done=? WHERE id=?", (1 if done else 0, todo_id))
        conn.commit()
    finally:
        conn.close()


def remove_todo(todo_id: int) -> None:
    conn = _connect()
    try:
        conn.execute("DELETE FROM todos WHERE id=?", (todo_id,))
        conn.commit()
    finally:
        conn.close()
