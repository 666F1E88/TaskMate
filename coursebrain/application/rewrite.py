"""问题改写：同义扩展 + 追问补全 + 意图补词（纯规则，离线可用）。

做的事：
1. 换个说法也能命中 —— "功能测试" 自动补 "黑盒测试"，"结构测试" 补 "白盒测试"。
2. "为什么叫这个名字" 这类问法 —— 去掉疑问外壳，补"定义/概念"类意图词。
3. 追问 —— "除了第一点还有吗" 沿用上一问的主题词再检索，避免因没有实词被拒答。

只改写检索查询；展示给用户、落库与历史记录仍是用户原话。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..core.textnorm import strip_noise

# 领域同义词组：任一词出现，就把同组其他词一起加入检索
SYNONYM_GROUPS: list[tuple[str, ...]] = [
    ("黑盒测试", "功能测试"),
    ("白盒测试", "结构测试", "逻辑覆盖"),
    ("需求规格说明书", "需求说明书", "需求文档", "SRS"),
    ("需求分析", "需求工程", "需求规格"),
    ("系统设计", "概要设计", "详细设计", "架构设计"),
    ("等价类划分", "等价类"),
    ("边界值分析", "边界值"),
    ("用例图", "用例", "参与者"),
    ("类图", "实体类", "边界类", "控制类"),
    ("单元测试", "模块测试"),
    ("集成测试", "接口测试"),
    ("验收测试", "确认测试"),
    ("缺陷报告", "缺陷"),
    ("UML", "统一建模语言"),
]

# 追问信号：出现这些词说明句子省略了主语，要接上一问
FOLLOWUP_WORDS = ("还有", "另外", "其它", "其他", "继续", "接着", "补充", "再讲",
                  "除了", "第一点", "第二点", "第三点", "后面")
# 指代信号：这个/那个/它/这个名字 等，单独出现时也依赖上文
CONTEXT_WORDS = ("这个名字", "那个名字", "它", "这个", "那个", "这种", "这样",
                 "上面", "刚才", "前面")

# 只有意图、没有主题的词；清理后若只剩这些，也去借上一问
PURE_INTENT = {"定义", "概念", "含义", "作用", "特点", "原因", "方法", "区别",
               "不同", "对比", "步骤", "流程", "分类", "类型", "包括", "包含"}

# 问句意图 → 检索补充词（帮助命中"定义/方法/原因"这类原文表述）
INTENT_RULES: list[tuple[re.Pattern, list[str]]] = [
    (re.compile(r"为什么叫|为什么是这个名字|名字的由来|名称由来"), ["定义", "概念", "含义"]),
    (re.compile(r"是什么|什么是|指的是|定义|概念"), ["定义", "概念"]),
    (re.compile(r"区别|不同|对比|比较|异同"), ["区别", "对比"]),
    (re.compile(r"怎么用|如何使用|怎么选|如何选|选哪个|适用于|什么时候用"), ["用法", "适用", "方法"]),
    (re.compile(r"有哪些|包括什么|包含什么|由什么组成|组成|分类|分为|分哪|类型"),
     ["包括", "包含", "分类", "类型"]),
    (re.compile(r"步骤|流程|怎么做|如何做|过程|原理|怎么工作"), ["步骤", "流程"]),
    (re.compile(r"为什么"), ["原因"]),
]

PUNCT_RE = re.compile(r"[，。？！、；：\"“”‘’'（）()【】\[\]?.!;:,~—\-]+")


def clean_core(text: str) -> str:
    """去掉标点、疑问与指代短语，留下主题词。"""
    return " ".join(PUNCT_RE.sub(" ", strip_noise(text)).split())


def is_followup(question: str) -> bool:
    """是否依赖上文的追问（含追问词或指代词）。"""
    q = question.strip()
    return any(w in q for w in FOLLOWUP_WORDS) or any(w in q for w in CONTEXT_WORDS)


def _intents(question: str) -> list[str]:
    out: list[str] = []
    for pat, words in INTENT_RULES:
        if pat.search(question):
            for w in words:
                if w not in out:
                    out.append(w)
    return out


def _expand(core: str) -> tuple[list[str], list[str]]:
    """返回 (扩展词, 展示用对照 '原词 → 扩展词')。"""
    syns: list[str] = []
    pairs: list[str] = []
    for group in SYNONYM_GROUPS:
        hit = [t for t in group if t in core]
        if not hit:
            continue
        add = [t for t in group if t not in core]
        for t in add:
            if t not in syns:
                syns.append(t)
        if add:
            pairs.append(f"{hit[0]} → {add[0]}")
    return syns, pairs


@dataclass
class RewriteResult:
    original: str
    core: str
    queries: list[str]
    synonyms: list[str] = field(default_factory=list)
    pairs: list[str] = field(default_factory=list)
    intents: list[str] = field(default_factory=list)
    context: str = ""            # 沿用的上一问（空 = 未用上文）
    is_followup: bool = False

    @property
    def note(self) -> str:
        """给界面看的一行改写说明（没有改写时为空）。"""
        parts: list[str] = []
        if self.context:
            ctx = self.context if len(self.context) <= 18 else self.context[:18] + "…"
            parts.append(f"沿用上一问：{ctx}")
        if self.pairs:
            parts.append("同义扩展：" + "；".join(self.pairs))
        return "；".join(parts)


def rewrite(question: str, prev_question: str = "") -> RewriteResult:
    """把用户问法改写成多条检索查询。"""
    original = question.strip()
    follow = is_followup(original)
    core = clean_core(original)
    context = ""

    # 追问 / 指代问题没有（或几乎没有）自己的主题词 → 沿用上一问核心词
    if prev_question and follow:
        prev_core = clean_core(prev_question)
        if prev_core and (len(core) < 2 or core in PURE_INTENT):
            core = prev_core
            context = prev_question.strip()

    # 没有上文可借、且本身没实词时，退回原句，正常走拒答
    if not core:
        core = clean_core(original) or original

    intents = _intents(original)
    synonyms, pairs = _expand(core)

    queries: list[str] = []

    def add(q: str) -> None:
        q = " ".join(q.split())
        if q and q not in queries:
            queries.append(q)

    add(core)
    if synonyms:
        add(core + " " + " ".join(synonyms))
    if intents:
        add(core + " " + " ".join(intents))

    return RewriteResult(
        original=original, core=core, queries=queries,
        synonyms=synonyms, pairs=pairs, intents=intents,
        context=context, is_followup=follow,
    )
