"""导出：复习卡片 → Anki / CSV；历史问答 → Markdown / CSV。

纯函数（不依赖 Streamlit、不碰数据库），方便单测；以后想从命令行导出也能直接复用。
"""
from __future__ import annotations

import csv
import html
import io
import json
from datetime import datetime

from ..core.models import Flashcard

MASTERY_LABELS = {"new": "未复习", "known": "已掌握", "unknown": "待巩固"}
MISS_TEXT = "资料里没提到这个"


def _clean(text: str) -> str:
    """把空白压成单空格（CSV 单元格里不塞裸换行）。"""
    return " ".join((text or "").split())


def _html_field(text: str) -> str:
    """Anki 走 HTML：先转义再换行变 <br>，答案里的 < > 才不会被当成标签。"""
    return html.escape((text or "").strip(), quote=False).replace("\n", "<br>")


def _pages_of(record: dict) -> list[str]:
    """出处在库里存的是 JSON 字符串（列表则原样用）。"""
    pages = record.get("source_pages") or []
    if isinstance(pages, str):
        try:
            pages = json.loads(pages)
        except ValueError:
            pages = [pages]
    return [str(p) for p in pages]


def _missed(record: dict) -> bool:
    return MISS_TEXT in (record.get("answer") or "")


# ---------------------------------------------------------------- 卡片
def cards_to_anki(cards: list[Flashcard]) -> str:
    """生成 Anki「文本文件导入」格式：Tab 分隔三列（Front / Back / Tags）。

    用法：Anki → 文件 → 导入 → 选这个 .txt → 分隔符选 Tab、勾选允许 HTML。
    """
    lines = [
        "#separator:tab",
        "#html:true",
        "#columns:Front\tBack\tTags",
        "#tags column:3",
    ]
    for card in cards:
        front = _html_field(_clean(card.question))
        back = _html_field(card.answer)
        if card.source_page:
            back += f"<br><br>出自第 {card.source_page} 页"
        tags = "课程卡片"
        if card.mastery == "unknown":
            tags += " 待巩固"
        lines.append(f"{front}\t{back}\t{tags}")
    return "\n".join(lines) + "\n"


def cards_to_csv(cards: list[Flashcard]) -> str:
    """卡片 CSV，带 BOM（Excel 双击打开中文不乱码）。"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["编号", "问题", "答案", "出处页码", "所属资料", "掌握度"])
    for card in cards:
        writer.writerow([
            card.card_id, _clean(card.question), _clean(card.answer), card.source_page,
            card.filename or "", MASTERY_LABELS.get(card.mastery, "未复习"),
        ])
    return "\ufeff" + buf.getvalue()


# ---------------------------------------------------------------- 历史问答
def qa_to_markdown(records: list[dict], username: str = "") -> str:
    """把 qa_history 的记录导成 Markdown（时间从新到旧），方便贴进笔记或交作业。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    missed = sum(1 for r in records if _missed(r))
    lines = ["# 历史问答导出", ""]
    if username:
        lines.append(f"- 账号：{username}")
    lines.append(f"- 导出时间：{now}")
    lines.append(f"- 共 {len(records)} 条（其中拒答 {missed} 条）")
    lines.append("")
    for i, r in enumerate(records, 1):
        lines += ["---", "", f"## {i}. {_clean(r.get('question', ''))}", ""]
        lines.append(f"- 时间：{str(r.get('created_at', ''))[:16]}")
        lines.append(f"- 问答编号：QA-{int(r.get('qa_id') or 0):04d}")
        pages = _pages_of(r)
        if pages:
            lines.append("- 出处：" + "；".join(pages))
        if _missed(r):
            lines.append("- 说明：资料里没找到，按规则拒答")
        lines += ["", "**答**", ""]
        for para in (r.get("answer") or "").splitlines():
            lines.append(f"> {para}" if para.strip() else ">")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def qa_to_csv(records: list[dict]) -> str:
    """问答记录 CSV（带 BOM）。"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["编号", "提问时间", "问题", "答案", "出处", "是否命中"])
    for r in records:
        writer.writerow([
            f"QA-{int(r.get('qa_id') or 0):04d}", str(r.get("created_at", ""))[:19],
            _clean(r.get("question", "")), _clean(r.get("answer", "")),
            "；".join(_pages_of(r)), "否" if _missed(r) else "是",
        ])
    return "\ufeff" + buf.getvalue()
