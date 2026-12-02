"""示例数据：按软件工程课程内容准备课件与待办，替代旧 sample。

幂等：重复调用不会重复入库；只清理旧 sample 及其问答，不碰用户自己上传的资料。
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from ..config import settings
from ..core.models import QARecord
from ..infrastructure.database import Database
from .ingest import IngestUseCase

ROOT = Path(__file__).resolve().parent.parent.parent

SEED_FILES = (
    "软件工程_第3章_需求分析与UML建模.txt",
    "软件工程_第5章_测试与验收.txt",
)

LEGACY_FILES = {"sample_course.txt"}
LEGACY_QUESTIONS = {"请讲讲量子力学黑洞理论"}

SEED_TODOS = (
    ("第三次团队作业Alpha冲刺材料定稿", "2026-12-06", "高"),
    ("实验四：黑盒测试用例设计报告", "2026-12-09", "中"),
    ("第5章类图与设计模式课堂小测", "2026-12-10", "高"),
    ("Beta冲刺任务拆解与分工", "2026-12-12", "中"),
)

SEED_QA = (
    ("用例图有哪些核心元素？",
     "用例图由参与者、用例和系统边界组成。参与者是与系统交互的人、设备或外部系统；用例表示系统为参与者完成的一项完整服务；系统边界用于划分系统职责范围。",
     "软件工程_第3章_需求分析与UML建模.txt 第3页"),
    ("黑盒测试常用的用例设计方法有哪些？",
     "常用方法包括等价类划分、边界值分析和决策表。等价类划分用于选取代表性输入，边界值分析重点检查区间端点及邻近值，决策表适合处理多条件组合。",
     "软件工程_第5章_测试与验收.txt 第3页"),
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed_todo_db() -> int:
    """给待办库准备初始的课程待办。"""
    Path(settings.todo_db).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.todo_db)
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS todos (
              id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
              done INTEGER DEFAULT 0, priority TEXT DEFAULT '中', duration TEXT DEFAULT '未知',
              deadline TEXT DEFAULT '无', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
              source_material_id INTEGER DEFAULT 0, source_page INTEGER DEFAULT 0)
        """)
        # 清理早期整句落库造成的重复项
        conn.execute(
            "DELETE FROM todos WHERE title LIKE '本章作业安排%' OR title LIKE '%本章作业安排%' "
            "OR title LIKE '【第三次作业】%' OR title LIKE '【小测验】%'"
        )
        seen, dup_ids = set(), []
        for tid, title, deadline in conn.execute("SELECT id,title,deadline FROM todos ORDER BY id"):
            key = (title.strip(), deadline)
            if key in seen:
                dup_ids.append(tid)
            else:
                seen.add(key)
        for tid in dup_ids:
            conn.execute("DELETE FROM todos WHERE id=?", (tid,))

        added = 0
        for title, deadline, priority in SEED_TODOS:
            if conn.execute("SELECT 1 FROM todos WHERE title=? AND deadline=?", (title, deadline)).fetchone():
                continue
            conn.execute(
                "INSERT INTO todos(title,priority,deadline,duration,source_material_id,source_page) "
                "VALUES(?,?,?,?,?,?)",
                (title, priority, deadline, "未知", 0, 0),
            )
            added += 1
        conn.commit()
        return added
    finally:
        conn.close()


def seed_demo_data(force: bool = False) -> dict:
    """准备示例数据，返回本次新增/清理数量，便于命令行展示。

    force=True 用于 `python main.py demo`（重置示例数据）；
    界面启动时用默认值，只会种一次——用户清空问答或删掉待办后不会被重新塞回来。
    """
    db = Database()
    uid = db.ensure_user()

    if not force:
        if db.get_config("seeded") == "1":
            return {"removed_materials": 0, "removed_qa": 0,
                    "added_materials": 0, "added_todos": 0, "added_todo_rows": 0, "added_qa": 0}
        if db.materials_of(uid) or db.qa_of(uid):
            # 升级前就有数据的老库：认为已经种过，不再补问答
            db.set_config("seeded", "1")
            return {"removed_materials": 0, "removed_qa": 0,
                    "added_materials": 0, "added_todos": 0, "added_todo_rows": 0, "added_qa": 0}

    removed_materials = 0
    for material in db.materials_of(uid):
        if material.filename in LEGACY_FILES:
            db.delete_material(material.material_id)
            removed_materials += 1

    legacy_qa = any(
        "sample_course.txt" in " ".join(rec.source_pages)
        or rec.question.strip() in LEGACY_QUESTIONS
        for rec in db.qa_of(uid)
    )
    removed_qa = db.clear_qa(uid) if legacy_qa else 0

    ingest = IngestUseCase(db)
    added_materials = 0
    for name in SEED_FILES:
        path = ROOT / "demo" / name
        if not path.exists() or db.find_by_hash(uid, _sha256(path)) is not None:
            continue
        result = ingest.execute(uid, str(path))
        if result.ok:
            added_materials += 1

    added_todos = 0
    for title, deadline, priority in SEED_TODOS:
        if not db.has_todo(uid, title):
            db.add_todo(uid, title, deadline, priority)
            added_todos += 1

    added_qa = 0
    if not db.qa_of(uid):
        for question, answer, source in SEED_QA:
            db.add_qa(QARecord(question, answer, [source], uid))
            added_qa += 1

    added_todo_rows = seed_todo_db()
    db.set_config("seeded", "1")

    return {
        "removed_materials": removed_materials,
        "removed_qa": removed_qa,
        "added_materials": added_materials,
        "added_todos": added_todos,
        "added_todo_rows": added_todo_rows,
        "added_qa": added_qa,
    }
