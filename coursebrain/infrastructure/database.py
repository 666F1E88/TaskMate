"""SQLite 仓储：8 张表的读写。线程安全，与设计基线的表结构一一对应。"""
from __future__ import annotations

import hashlib
import json
import re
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
        self.ensure_admin()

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

    # ---- 认证（登录/注册） ----
    @staticmethod
    def _hash_pw(password: str) -> str:
        return hashlib.sha256(password.encode("utf-8")).hexdigest()

    def register_user(self, username: str, password: str, nickname: str = "") -> tuple[bool, str]:
        """注册学生账号。返回 (是否成功, 提示语)。"""
        username = username.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", username):
            return False, "用户名要 3-20 位，只能是字母、数字或下划线"
        if len(password) < 6:
            return False, "密码至少 6 位"
        with _LOCK, self._conn() as c:
            if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                return False, "这个用户名已经被注册了"
            c.execute("INSERT INTO users(username,password_hash,nickname) VALUES(?,?,?)",
                      (username, self._hash_pw(password), nickname.strip() or username))
        return True, "注册成功，去登录吧"

    def verify_user(self, username: str, password: str) -> User | None:
        """校验用户名密码；账号被停用时视为校验失败。"""
        with _LOCK, self._conn() as c:
            row = c.execute("SELECT * FROM users WHERE username=?", (username.strip(),)).fetchone()
            if not row or row["password_hash"] != self._hash_pw(password):
                return None
            if row["status"] != "active":
                return None
            return User(row["user_id"], row["username"], row["nickname"], row["role"],
                        row["status"])

    def user_status(self, username: str) -> str:
        """给登录页区分「密码不对」和「账号被停用」。"""
        with _LOCK, self._conn() as c:
            row = c.execute("SELECT status FROM users WHERE username=?", (username.strip(),)).fetchone()
            return str(row["status"]) if row else ""

    def user_of(self, user_id: int) -> User | None:
        with _LOCK, self._conn() as c:
            row = c.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
            return (User(row["user_id"], row["username"], row["nickname"], row["role"],
                         row["status"]) if row else None)

    def ensure_admin(self) -> None:
        """保证系统里有一个管理员账号（admin / admin123），幂等。"""
        with _LOCK, self._conn() as c:
            if not c.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
                c.execute("INSERT INTO users(username,password_hash,nickname,role) VALUES(?,?,?,'admin')",
                          ("admin", self._hash_pw("admin123"), "系统管理员"))

    # ---- 后台管理查询 ----
    def site_stats(self) -> dict:
        """全站统计，不限用户。"""
        with _LOCK, self._conn() as c:
            def one(sql, args=()):
                return int(c.execute(sql, args).fetchone()[0])
            return {
                "users": one("SELECT COUNT(*) FROM users"),
                "active_users": one("SELECT COUNT(*) FROM users WHERE status='active'"),
                "materials": one("SELECT COUNT(*) FROM materials"),
                "pages": one("SELECT COUNT(*) FROM pages"),
                "cards": one("SELECT COUNT(*) FROM flashcards"),
                "qa": one("SELECT COUNT(*) FROM qa_records"),
                "todos": one("SELECT COUNT(*) FROM todos"),
            }

    def list_users(self) -> list[dict]:
        """用户列表，附带资料数与问答数，供后台用户管理。"""
        with _LOCK, self._conn() as c:
            rows = c.execute(
                "SELECT u.*, "
                "(SELECT COUNT(*) FROM materials m WHERE m.user_id=u.user_id) AS material_count, "
                "(SELECT COUNT(*) FROM qa_records q WHERE q.user_id=u.user_id) AS qa_count "
                "FROM users u ORDER BY u.user_id"
            ).fetchall()
            return [dict(r) for r in rows]

    def set_user_status(self, user_id: int, status: str) -> None:
        with _LOCK, self._conn() as c:
            c.execute("UPDATE users SET status=? WHERE user_id=?", (status, user_id))

    def all_materials(self) -> list[dict]:
        """全站资料列表，附带所属用户名。"""
        with _LOCK, self._conn() as c:
            rows = c.execute(
                "SELECT m.*, u.username FROM materials m "
                "LEFT JOIN users u ON m.user_id=u.user_id ORDER BY m.upload_time DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def all_qa(self, limit: int = 300) -> list[dict]:
        """全站问答记录，附带用户名，供后台问答监控。"""
        with _LOCK, self._conn() as c:
            rows = c.execute(
                "SELECT q.*, u.username FROM qa_records q "
                "LEFT JOIN users u ON q.user_id=u.user_id ORDER BY q.qa_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["source_pages"] = json.loads(d["source_pages"] or "[]")
                out.append(d)
            return out

    def qa_history(self, user_id: int) -> list[dict]:
        """某个用户的问答历史（含时间），用于历史问答页。"""
        with _LOCK, self._conn() as c:
            rows = c.execute(
                "SELECT * FROM qa_records WHERE user_id=? ORDER BY qa_id DESC", (user_id,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["source_pages"] = json.loads(d["source_pages"] or "[]")
                out.append(d)
            return out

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

    def set_card_mastery(self, user_id: int, card_id: int, mastery: str) -> bool:
        """记录一张卡片的自测结果：known 会了 / unknown 还不会 / new 重置。

        只允许改自己的卡片（WHERE 带 user_id），返回是否真的改到一行。
        """
        if mastery not in ("new", "known", "unknown"):
            return False
        with _LOCK, self._conn() as c:
            cur = c.execute("UPDATE flashcards SET mastery=? WHERE card_id=? AND user_id=?",
                            (mastery, card_id, user_id))
            return cur.rowcount > 0

    def reset_mastery(self, user_id: int, material_ids: list[int] | None = None) -> int:
        """把自测记录清回「未复习」；给了 material_ids 就只清这个范围。返回受影响行数。"""
        with _LOCK, self._conn() as c:
            if material_ids:
                marks = ",".join("?" * len(material_ids))
                cur = c.execute(
                    f"UPDATE flashcards SET mastery='new' WHERE user_id=? AND material_id IN ({marks})",
                    (user_id, *material_ids))
            else:
                cur = c.execute("UPDATE flashcards SET mastery='new' WHERE user_id=?", (user_id,))
            return int(cur.rowcount)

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
