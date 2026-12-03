"""工具定义与执行：11 个工具的 JSON Schema + 分发器。

关键：工具描述就是写给大模型看的 API 文档，决定它能否在正确时机调用。
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from ..application.cards import FlashcardUseCase
from ..application.ddl import DdlUseCase
from ..application.ingest import IngestUseCase
from ..application.qa import QaUseCase
from ..infrastructure.database import Database

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "ingest_material",
        "description": "把用户上传的课件（PDF/PPTX/DOCX/TXT）解析入库。当用户说'上传''解析''我传了课件'时调用。",
        "parameters": {"type": "object", "properties": {
            "file_path": {"type": "string", "description": "本机文件路径"}},
            "required": ["file_path"]}}},
    {"type": "function", "function": {
        "name": "ask_course",
        "description": "基于已入库课件回答问题，回答自动带页码出处；检索不到会拒答。用户就课件内容提问时调用。",
        "parameters": {"type": "object", "properties": {
            "question": {"type": "string", "description": "用户的问题"}},
            "required": ["question"]}}},
    {"type": "function", "function": {
        "name": "make_flashcards",
        "description": "根据课件生成复习卡片（问题+答案+来源页）。用户说'生成卡片''考点''复习'时调用。",
        "parameters": {"type": "object", "properties": {
            "material_id": {"type": "integer", "description": "资料 ID"},
            "count": {"type": "integer", "description": "卡片数量，默认5"}},
            "required": ["material_id"]}}},
    {"type": "function", "function": {
        "name": "extract_ddl",
        "description": "识别课件中提到的截止日期。用户问'有哪些DDL''截止时间''什么时候交'时调用。只识别不写库。",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "sync_ddl_to_todo",
        "description": "把用户已确认的截止日期写进待办库。仅在用户明确说'同步''加入待办'后调用。",
        "parameters": {"type": "object", "properties": {
            "sentence": {"type": "string", "description": "含截止日期的原句"},
            "deadline": {"type": "string", "description": "日期 YYYY-MM-DD 或 X月X日"},
            "priority": {"type": "string", "description": "优先级：高/中/低"}},
            "required": ["sentence", "deadline"]}}},
    {"type": "function", "function": {
        "name": "erase_user_data",
        "description": "一键抹除当前用户的全部资料、卡片与问答记录。用户明确要求删除全部数据时调用。",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
]


@dataclass
class ToolResult:
    content: str
    for_summary: bool = True


class ToolDispatcher:
    """把模型发起的工具调用转成实际动作。所有写操作都需要用户确认的由上层控制。"""

    def __init__(self, db: Database, qa: QaUseCase, ingest: IngestUseCase,
                 cards: FlashcardUseCase, ddl: DdlUseCase):
        self.db = db
        self.qa = qa
        self.ingest = ingest
        self.cards = cards
        self.ddl = ddl

    def call(self, name: str, args: dict, user_id: int) -> ToolResult:
        try:
            return self._dispatch(name, args, user_id)
        except Exception as e:
            return ToolResult(f"工具执行失败：{e}", for_summary=False)

    def _dispatch(self, name: str, args: dict, uid: int) -> ToolResult:
        if name == "ingest_material":
            r = self.ingest.execute(uid, args["file_path"])
            return ToolResult(json.dumps({"ok": r.ok, "pages": r.page_count,
                                          "ddl": r.ddl_count, "error": r.error}, ensure_ascii=False))
        if name == "ask_course":
            r = self.qa.execute(uid, args["question"], persist=False)
            return ToolResult(json.dumps({"hit": r.hit, "answer": r.answer,
                                          "sources": r.source_pages}, ensure_ascii=False))
        if name == "make_flashcards":
            r = self.cards.execute(uid, int(args.get("material_id", 0)), int(args.get("count", 5)))
            return ToolResult(json.dumps({"ok": r.ok, "count": len(r.cards),
                                          "error": r.error}, ensure_ascii=False))
        if name == "extract_ddl":
            items = self.ddl.detect(uid)
            return ToolResult(json.dumps([{"sentence": i.sentence, "deadline": i.deadline,
                                           "page": i.page_num} for i in items], ensure_ascii=False))
        if name == "sync_ddl_to_todo":
            from ..core.models import DdlItem
            item = DdlItem(args["sentence"], args["deadline"], 0, 0)
            r = self.ddl.sync(item, args.get("priority", "高"))
            return ToolResult(r.message)
        if name == "erase_user_data":
            n = self.db.erase(uid)
            return ToolResult(f"已抹除 {n} 份资料及全部相关记录")
        return ToolResult(f"未知工具：{name}", for_summary=False)
