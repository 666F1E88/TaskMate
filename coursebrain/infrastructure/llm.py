"""DeepSeek LLM 客户端：OpenAI 兼容协议，纯标准库 urllib 实现。

支持 Function Calling；无 key 时不构造客户端，由上层走本地检索。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

from ..config import settings


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[dict]


class LLMError(Exception):
    pass


class LLMClient:
    def __init__(self, api_key: str = "", base_url: str = "", model: str = ""):
        self.key = api_key or settings.api_key
        self.url = (base_url or settings.base_url).rstrip("/") + "/chat/completions"
        self.model = model or settings.model
        if not self.key:
            raise LLMError("未配置 DEEPSEEK_API_KEY，无法使用真实大模型")

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             temperature: float = 0.1) -> LLMResponse:
        payload = {"model": self.model, "messages": messages, "temperature": temperature}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            raise LLMError(f"HTTP {e.code}: {detail}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise LLMError(f"网络错误：{e}") from e

        msg = body["choices"][0]["message"]
        return LLMResponse(
            content=msg.get("content") or "",
            tool_calls=[
                {"id": tc["id"], "name": tc["function"]["name"],
                 "arguments": json.loads(tc["function"]["arguments"] or "{}")}
                for tc in msg.get("tool_calls", [])
            ],
        )

    def summarize(self, system: str, user: str) -> str:
        """二段式总结：把工具原文交给模型说成人话。"""
        return self.chat([
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]).content
