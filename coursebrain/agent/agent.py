"""Agent 大脑：真实 Function Calling 多轮循环。

流程：用户问题 → 模型决策 → 执行工具 → 把结果回灌模型 → 模型给最终回答。
工具调用由模型决定。没有配置 key 时回退到本地检索。
"""
from __future__ import annotations

from datetime import datetime

from ..config import settings
from ..core.models import AgentResult
from ..infrastructure.database import Database
from ..infrastructure.llm import LLMClient, LLMError
from .tools import TOOL_SCHEMAS, ToolDispatcher

SYSTEM_PROMPT = """你是 TaskMate 课程资料第二大脑，帮学生复习课件。
当前真实时间：{now}
规则：
1. 就课件提问必须先调用 ask_course，基于返回结果回答，禁止凭空编造。
2. 回答必须带页码出处；ask_course 返回 hit=false 时，如实说"资料里没提到这个"。
3. 用户要求生成卡片/识别DDL/抹除数据时，调用对应工具。
4. 涉及删除或同步待办的写操作，先向用户确认再调用。
5. 简洁、分点、中文。"""


class CourseAgent:
    def __init__(self, db: Database, dispatcher: ToolDispatcher, llm: LLMClient | None):
        self.db = db
        self.dispatcher = dispatcher
        self.llm = llm
        self.histories: dict[int, list[dict]] = {}

    @property
    def mode(self) -> str:
        return settings.mode_label

    def chat(self, user_id: int, text: str, max_rounds: int = 4) -> AgentResult:
        if self.llm is None:
            return AgentResult(
                "还没有配置模型 key（DEEPSEEK_API_KEY）。\n"
                "在 .env 里填上后重启，就能用大模型回答问题、生成卡片。"
                "没有 key 也可以先在「课程问答」页用本地检索，或在「待办助手」看识别结果。",
                mode="本地检索")

        history = self.histories.setdefault(user_id, [])
        history.append({"role": "user", "content": text})
        history = history[-settings.history_turns * 2:]
        messages = [{"role": "system", "content": SYSTEM_PROMPT.format(now=datetime.now().strftime("%Y年%m月%d日 %H:%M:%S"))}] + history
        trace: list[dict] = []
        sources: list[str] = []

        for _ in range(max_rounds):
            try:
                resp = self.llm.chat(messages, tools=TOOL_SCHEMAS)
            except LLMError as e:
                return AgentResult(f"大模型调用失败：{e}", trace, sources, "真实大模型（调用失败）")

            if not resp.tool_calls:
                answer = resp.content.strip() or "（模型未返回内容）"
                history.append({"role": "assistant", "content": answer})
                self.histories[user_id] = history
                return AgentResult(answer, trace, sources, "真实大模型")

            # 把 assistant 的工具调用消息放进上下文（标准 Function Calling 协议）
            messages.append({"role": "assistant", "content": resp.content or "",
                             "tool_calls": [
                                 {"id": tc["id"], "type": "function",
                                  "function": {"name": tc["name"],
                                               "arguments": __import__("json").dumps(tc["arguments"], ensure_ascii=False)}}
                                 for tc in resp.tool_calls]})
            for tc in resp.tool_calls:
                result = self.dispatcher.call(tc["name"], tc["arguments"], user_id)
                trace.append({"tool": tc["name"], "args": tc["arguments"], "result": result.content[:300]})
                if tc["name"] == "ask_course":
                    import json
                    try:
                        data = json.loads(result.content)
                        sources = data.get("sources", []) if data.get("hit") else []
                    except Exception:
                        sources = []
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result.content})

        # 达到最大轮数仍没给出最终回答，强制收尾
        messages.append({"role": "user", "content": "请基于以上工具结果，直接给出最终回答。"})
        try:
            answer = self.llm.chat(messages).content.strip()
        except LLMError as e:
            answer = f"大模型调用失败：{e}"
        self.histories[user_id] = history + [{"role": "assistant", "content": answer}]
        return AgentResult(answer, trace, sources, "真实大模型")
