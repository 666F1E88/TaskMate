"""文本处理：脱敏与 DDL 句式识别。纯函数，易测。

脱敏规则针对中文场景做了修正：不用 \\b（Unicode 下中文也算 \\w），
改用数字前后断言，保证「学号3224004271」这种紧贴中文的写法也能命中。
"""
from __future__ import annotations

import re

# (正则, 替换文本)。顺序：长号码在前，避免短规则先截断。
SENSITIVE_RULES = [
    (re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "[身份证已脱敏]"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[手机号已脱敏]"),
    (re.compile(r"(?<!\d)\d{10}(?!\d)"), "[学号已脱敏]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[邮箱已脱敏]"),
]

# DDL 句式：日期 + 截止/交/提交，或 DDL/截止 关键词 + 日期
DDL_DATE_PATTERNS = [
    r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]",
    r"(\d{4})-(\d{1,2})-(\d{1,2})",
]
DDL_KEYWORDS = ("截止", "交作业", "提交", "ddl", "DDL", "deadline", "到期", "完成")


def desensitize(text: str) -> tuple[str, int]:
    """返回 (脱敏后文本, 替换次数)。"""
    hits = 0
    for pattern, replacement in SENSITIVE_RULES:
        text, n = pattern.subn(replacement, text)
        hits += n
    return text, hits


def normalize_date(month: int, day: int) -> str:
    """口语日期补年份：若日期已过则顺延到下一年，保证待办日期永远可用。"""
    from datetime import date
    today = date.today()
    year = today.year
    try:
        candidate = date(year, month, day)
    except ValueError:
        return f"{month}月{day}日"
    if candidate < today:
        candidate = date(year + 1, month, day)
    return candidate.strftime("%Y-%m-%d")


def find_ddl_dates(text: str) -> list[str]:
    """从一段文本里找出所有 DDL 日期，统一返回 YYYY-MM-DD。"""
    results = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in lines:
        if not any(k in line for k in DDL_KEYWORDS):
            continue
        for pat in DDL_DATE_PATTERNS:
            for m in re.finditer(pat, line):
                groups = m.groups()
                if len(groups) == 3:
                    date = f"{int(groups[0]):04d}-{int(groups[1]):02d}-{int(groups[2]):02d}"
                else:
                    date = normalize_date(int(groups[0]), int(groups[1]))
                if date not in results:
                    results.append(date)
    return results


def is_ddl_sentence(text: str) -> bool:
    return bool(find_ddl_dates(text))
