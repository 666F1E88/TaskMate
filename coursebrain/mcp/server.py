"""MCP Server：FastMCP 薄包装，把用例暴露成标准工具。

安装 mcp 后可运行：python -m coursebrain.mcp.server
"""
from __future__ import annotations

import json

from ..container import build

app_container = build()

try:
    from mcp.server.fastmcp import FastMCP
    mcp = FastMCP("course-brain")
except ImportError:  # 未装 mcp 时模块仍可 import，不影响应用 Other 层
    mcp = None

UID = 1


def _c():
    return build()


if mcp is not None:

    @mcp.tool()
    def ask_course(question: str) -> str:
        """就课件内容提问，回答带页码；检索不到会拒答。"""
        c = _c()
        r = c.qa.execute(UID, question)
        return json.dumps({"answer": r.answer, "sources": r.source_pages}, ensure_ascii=False)

    @mcp.tool()
    def ingest_material(file_path: str) -> str:
        """解析并入库 PDF/PPTX/TXT 课件。"""
        c = _c()
        r = c.ingest.execute(UID, file_path)
        return json.dumps({"ok": r.ok, "pages": r.page_count, "error": r.error}, ensure_ascii=False)

    @mcp.tool()
    def make_flashcards(material_id: int, count: int = 5) -> str:
        """根据课件生成复习卡片（需真实大模型）。"""
        c = _c()
        r = c.cards.execute(UID, material_id, count)
        return json.dumps({"ok": r.ok, "count": len(r.cards), "error": r.error}, ensure_ascii=False)

    @mcp.tool()
    def extract_ddl() -> str:
        """识别课件中的截止日期。"""
        c = _c()
        items = c.ddl.detect(UID)
        return json.dumps([{"sentence": i.sentence, "deadline": i.deadline,
                            "page": i.page_num} for i in items], ensure_ascii=False)


if __name__ == "__main__":
    if mcp is None:
        raise SystemExit("请先 pip install mcp")
    mcp.run()
