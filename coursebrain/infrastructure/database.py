"""SQLite 仓储：8 张表的读写。线程安全，与设计基线的表结构一一对应。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from pathlib import Path

from ..config import settings
from ..core.models import Flashcard, Material, Page, QARecord, User, now

_LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  user_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL, nickname TEXT DEFAULT '', role TEXT DEFAULT 'student',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, status TEXT DEFAULT 'active');
CREATE TABLE IF NOT EXISTS materials (
  material_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
  filename TEXT NOT NULL, file_type TEXT NOT NULL, file_size INTEGER DEFAULT 0,
  page_count INTEGER DEFAULT 0, sha256 TEXT DEFAULT '', parse_status TEXT DEFAULT 'ok',
  upload_time TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS pages (
  page_id INTEGER PRIMARY KEY AUTOINCREMENT, material_id INTEGER NOT NULL,
  page_num INTEGER NOT NULL, text_content TEXT NOT NULL, is_ddl INTEGER DEFAULT 0,
  char_count INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_pages_mid ON pages(material_id);
CREATE TABLE IF NOT EXISTS flashcards (
  card_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, material_id INTEGER NOT NULL,
  question TEXT NOT NULL, answer TEXT NOT NULL, source_page INTEGER NOT NULL,
  mastery TEXT DEFAULT 'new', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS qa_records (
  qa_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, material_id INTEGER DEFAULT 0,
  question TEXT NOT NULL, answer TEXT NOT NULL, source_pages TEXT DEFAULT '[]',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS todos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER DEFAULT 0, title TEXT NOT NULL,
  done INTEGER DEFAULT 0, priority TEXT DEFAULT '中', duration TEXT DEFAULT '未知',
  deadline TEXT DEFAULT '无', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  source_material_id INTEGER DEFAULT 0, source_page INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS consents (
  consent_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
  material_id INTEGER NOT NULL, version TEXT NOT NULL, consent_time TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS admin_config (
  config_key TEXT PRIMARY KEY, config_value TEXT NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


class Database:
    """所有 SQL 集中在此。上层只调用语义化方法，不写 SQL。"""

    def __init__(self, db_path: str = ""):
        self.path = db_path or settings.course_db
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        return c

    # ---- 用户 ----
    def ensure_user(self, username: str = "demo", nickname: str = "本地用户") -> int:
        with _LOCK, self._conn() as c:
            row = c.execute("SELECT user_id FROM users WHERE username=?", (username,)).fetchone()
            if row:
                return int(row["user_id"])
            pw = hashlib.sha256(b"demo123").hexdigest()
            c.execute("INSERT INTO users(username,password_hash,nickname) VALUES(?,?,?)", (username, pw, nickname))
            return int(c.execute("SELECT last_insert_rowid()").fetchone()[0])

    # ---- 资料 ----
    def add_material(self, user_id: int, filename: str, file_type: str, file_size: int,
                     pages: list[Page], sha256: str) -> int:
        with _LOCK, self._conn() as c:
            cur = c.execute(
                "INSERT INTO materials(user_id,filename,file_type,file_size,page_count,sha256) VALUES(?,?,?,?,?,?)",
                (user_id, filename, file_type, file_size, len(pages), sha256))
            mid = int(cur.lastrowid)
            for pg in pages:
                c.execute("INSERT INTO pages(material_id,page_num,text_content,is_ddl,char_count) VALUES(?,?,?,?,?)",
                          (mid, pg.page_num, pg.text, int(pg.is_ddl), pg.char_count))
            c.execute("INSERT INTO consents(user_id,material_id,version) VALUES(?,?,?)", (user_id, mid, "v1.0"))
            return mid

    def find_by_hash(self, user_id: int, sha256: str) -> int | None:
        with _LOCK, self._conn() as c:
            row = c.execute("SELECT material_id FROM materials WHERE user_id=? AND sha256=?",
                            (user_id, sha256)).fetchone()
            return int(row["material_id"]) if row else None

    def delete_material(self, material_id: int) -> None:
        """删除一份资料及其派生数据，用于清理旧示例。"""
        with _LOCK, self._conn() as c:
            c.execute("DELETE FROM pages WHERE material_id=?", (material_id,))
            c.execute("DELETE FROM flashcards WHERE material_id=?", (material_id,))
            c.execute("DELETE FROM qa_records WHERE material_id=?", (material_id,))
            c.execute("DELETE FROM consents WHERE material_id=?", (material_id,))
            c.execute("DELETE FROM materials WHERE material_id=?", (material_id,))

    def pages_of(self, user_id: int, material_id: int | None = None) -> list[Page]:
        with _LOCK, self._conn() as c:
            if material_id:
                rows = c.execute("SELECT p.*, m.filename FROM pages p JOIN materials m ON p.material_id=m.material_id "
                                 "WHERE m.user_id=? AND p.material_id=? ORDER BY p.page_num",
                                 (user_id, material_id)).fetchall()
            else:
                rows = c.execute("SELECT p.*, m.filename FROM pages p JOIN materials m ON p.material_id=m.material_id "
                                 "WHERE m.user_id=? ORDER BY p.material_id, p.page_num", (user_id,)).fetchall()
            return [Page(page_num=r["page_num"], text=r["text_content"], material_id=r["material_id"],
                         filename=r["filename"] if "filename" in r.keys() else "",
                         is_ddl=bool(r["is_ddl"]), page_id=r["page_id"]) for r in rows]

    def materials_of(self, user_id: int) -> list[Material]:
        with _LOCK, self._conn() as c:
            rows = c.execute("SELECT * FROM materials WHERE user_id=? ORDER BY upload_time DESC", (user_id,)).fetchall()
            return [Material(r["material_id"], r["user_id"], r["filename"], r["file_type"],
                             r["file_size"], r["page_count"], r["sha256"], r["parse_status"], r["upload_time"])
                    for r in rows]

    # ---- 卡片 / 问答 ----
    def add_cards(self, user_id: int, material_id: int, cards: list[Flashcard]) -> int:
        with _LOCK, self._conn() as c:
            for card in cards:
                c.execute("INSERT INTO flashcards(user_id,material_id,question,answer,source_page) VALUES(?,?,?,?,?)",
                          (user_id, material_id, card.question, card.answer, card.source_page))
        return len(cards)

    def cards_of(self, user_id: int) -> list[Flashcard]:
        with _LOCK, self._conn() as c:
            rows = c.execute(
                "SELECT f.*, m.filename FROM flashcards f "
                "LEFT JOIN materials m ON f.material_id=m.material_id "
                "WHERE f.user_id=? ORDER BY f.card_id", (user_id,)
            ).fetchall()
            return [Flashcard(r["question"], r["answer"], r["source_page"], r["card_id"],
                              r["mastery"], r["material_id"], r["filename"] or "")
                    for r in rows]

    def add_qa(self, rec: QARecord) -> int:
        with _LOCK, self._conn() as c:
            cur = c.execute("INSERT INTO qa_records(user_id,material_id,question,answer,source_pages) VALUES(?,?,?,?,?)",
                            (rec.user_id, rec.material_id, rec.question, rec.answer,
                             json.dumps(rec.source_pages, ensure_ascii=False)))
            return int(cur.lastrowid)

    def qa_of(self, user_id: int) -> list[QARecord]:
        with _LOCK, self._conn() as c:
            rows = c.execute("SELECT * FROM qa_records WHERE user_id=? ORDER BY qa_id DESC", (user_id,)).fetchall()
            return [QARecord(r["question"], r["answer"], json.loads(r["source_pages"]),
                             r["user_id"], r["material_id"], r["qa_id"]) for r in rows]

    def clear_qa(self, user_id: int) -> int:
        """只清空历史问答，不删除资料和卡片。"""
        with _LOCK, self._conn() as c:
            cur = c.execute("DELETE FROM qa_records WHERE user_id=?", (user_id,))
            return int(cur.rowcount)

    def has_todo(self, user_id: int, title: str) -> bool:
        with _LOCK, self._conn() as c:
            row = c.execute("SELECT 1 FROM todos WHERE user_id=? AND title=?", (user_id, title)).fetchone()
            return row is not None

    # ---- 配置 / 标记 ----
    def get_config(self, key: str, default: str = "") -> str:
        with _LOCK, self._conn() as c:
            row = c.execute("SELECT config_value FROM admin_config WHERE config_key=?",
                            (key,)).fetchone()
            return str(row["config_value"]) if row else default

    def set_config(self, key: str, value: str) -> None:
        with _LOCK, self._conn() as c:
            c.execute(
                "INSERT INTO admin_config(config_key,config_value) VALUES(?,?) "
                "ON CONFLICT(config_key) DO UPDATE SET config_value=excluded.config_value, "
                "updated_at=CURRENT_TIMESTAMP", (key, value))

    def add_todo(self, user_id: int, title: str, deadline: str, priority: str = "中") -> None:
        with _LOCK, self._conn() as c:
            c.execute("INSERT INTO todos(user_id,title,priority,deadline) VALUES(?,?,?,?)",
                      (user_id, title, priority, deadline))

    # ---- 抹除 / 统计 ----
    def erase(self, user_id: int) -> int:
        with _LOCK, self._conn() as c:
            n = c.execute("SELECT COUNT(*) FROM materials WHERE user_id=?", (user_id,)).fetchone()[0]
            mids = [r[0] for r in c.execute("SELECT material_id FROM materials WHERE user_id=?", (user_id,))]
            for mid in mids:
                c.execute("DELETE FROM pages WHERE material_id=?", (mid,))
            for table in ("materials", "flashcards", "qa_records", "todos", "consents"):
                c.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
            return int(n)

    def stats(self, user_id: int) -> dict:
        with _LOCK, self._conn() as c:
            def one(sql, args=()):
                return int(c.execute(sql, args).fetchone()[0])
            return {
                "materials": one("SELECT COUNT(*) FROM materials WHERE user_id=?", (user_id,)),
                "pages": one("SELECT COUNT(*) FROM pages p JOIN materials m ON p.material_id=m.material_id WHERE m.user_id=?", (user_id,)),
                "cards": one("SELECT COUNT(*) FROM flashcards WHERE user_id=?", (user_id,)),
                "qa": one("SELECT COUNT(*) FROM qa_records WHERE user_id=?", (user_id,)),
            }
