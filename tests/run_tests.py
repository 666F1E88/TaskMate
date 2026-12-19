"""回归测试：针对真功能（解析/脱敏/检索/DDL/入库/卡片协议），不测 mock 返回值。

运行：python tests/run_tests.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 测试用独立数据库，不污染示例数据
TMP = tempfile.mkdtemp(prefix="coursebrain-test-")
os.environ["COURSE_DB_PATH"] = str(Path(TMP) / "test.db")
os.environ["TODO_DB_PATH"] = str(Path(TMP) / "todos.db")

from coursebrain.config import settings  # noqa: E402
from coursebrain.container import build  # noqa: E402
from coursebrain.infrastructure.database import Database  # noqa: E402
from coursebrain.infrastructure.parser import parse_file  # noqa: E402
from coursebrain.infrastructure.retriever import retrieve, tokenize  # noqa: E402
from coursebrain.infrastructure.text import desensitize, find_ddl_dates  # noqa: E402

PASS = FAIL = 0


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} {detail}")


def main():
    print("=" * 60)
    print("  CourseBrain 回归测试")
    print("=" * 60)

    print("\n[1] 脱敏（F6）")
    t, n = desensitize("学号3224004271 手机号13800138000 邮箱a@b.com 身份证110101199001011234")
    check("紧贴中文的学号脱敏", "3224004271" not in t and "[学号已脱敏]" in t)
    check("手机号脱敏", "13800138000" not in t)
    check("邮箱脱敏", "a@b.com" not in t)
    check("身份证脱敏", "110101199001011234" not in t)
    check("替换次数统计", n == 4, f"实际 {n}")

    print("\n[2] DDL 识别（A5）")
    d = find_ddl_dates("作业12月6日截止")
    check("X月X日+截止（补年份归一）", bool(d) and d[0].endswith("-12-06"), str(d))
    check("YYYY-MM-DD+提交", "2026-12-10" in find_ddl_dates("请在2026-12-10前提交"))
    check("普通句子不误判", not find_ddl_dates("今天天气很好"))
    check("无日期不误判", not find_ddl_dates("请尽快完成作业"))

    print("\n[3] 真实解析（A1）")
    sample = ROOT / "demo" / "软件工程_第3章_需求分析与UML建模.txt"
    pr = parse_file(sample)
    check("解析成功", pr.ok, pr.error)
    check("按页提取", pr.page_count >= 3 if hasattr(pr, "page_count") else len(pr.pages) >= 3)
    check("隐私被脱敏", pr.masked_count >= 2, f"实际 {pr.masked_count}")
    check("识别到 DDL 页", any(p.is_ddl for p in pr.pages))
    bad = parse_file(ROOT / "NOT_EXIST.txt")
    check("不存在文件明确报错", not bad.ok and "不存在" in bad.error)

    print("\n[4] 检索与拒答（A2/A4）")
    c = build()
    uid = c.db.ensure_user()
    ing = c.ingest.execute(uid, str(sample))
    check("入库成功", ing.ok, ing.error)
    hits = c.qa.retrieve_only(uid, "用例图有哪些核心元素")
    check("相关问题命中", len(hits) > 0)
    check("命中页带页码", hits[0].page.page_num > 0 if hits else False)
    miss = c.qa.retrieve_only(uid, "量子力学黑洞理论")
    check("无关问题拒答", len(miss) == 0)
    ans = c.qa.execute(uid, "用例图有哪些核心元素？")
    check("回答有内容", bool(ans.answer.strip()))
    ans2 = c.qa.execute(uid, "量子力学黑洞理论")
    check("拒答文案正确", ans2.answer == settings.no_hit_message, ans2.answer[:40])

    print("\n[5] 端到端（A3/A5/A6/A8）")
    cards = c.db.cards_of(uid)
    from coursebrain.core.models import Flashcard
    c.db.add_cards(uid, ing.material.material_id, [Flashcard("Q1", "A1", 1), Flashcard("Q2", "A2", 2)])
    check("卡片落库", len(c.db.cards_of(uid)) >= 2)
    ddl = c.ddl.detect(uid)
    check("DDL 识别到条目", len(ddl) >= 2, f"实际 {len(ddl)}")
    if ddl:
        r = c.ddl.sync(ddl[0])
        check("DDL 同步到待办库", r.ok)
        check("待办库有记录", Path(settings.todo_db).exists())
    other = c.db.ensure_user("other", "其他用户")
    check("用户隔离：他人无资料", len(c.db.materials_of(other)) == 0)
    check("用户隔离：他人检索为空", len(c.qa.retrieve_only(other, "用例图")) == 0)
    check("历史问答持久化", len(c.db.qa_of(uid)) >= 2)

    print("\n[6] 工具协议（Function Calling 契约）")
    from coursebrain.agent.tools import TOOL_SCHEMAS
    names = {t["function"]["name"] for t in TOOL_SCHEMAS}
    check("工具数量≥6", len(TOOL_SCHEMAS) >= 6, f"实际 {len(TOOL_SCHEMAS)}")
    check("核心工具齐全", {"ask_course", "ingest_material", "make_flashcards",
                       "extract_ddl", "sync_ddl_to_todo", "erase_user_data"} <= names)
    check("每个工具有描述", all(t["function"].get("description") for t in TOOL_SCHEMAS))

    print("\n[7] 卡片自测（掌握度）")
    from coursebrain.application.cards import mastery_stats
    mine = c.db.cards_of(uid)
    cid = mine[0].card_id
    check("新卡片默认未复习", all(x.mastery == "new" for x in mine))
    check("标记已掌握写库", c.db.set_card_mastery(uid, cid, "known")
          and next(x for x in c.db.cards_of(uid) if x.card_id == cid).mastery == "known")
    check("非法掌握度被拒", not c.db.set_card_mastery(uid, cid, "mastered"))
    check("不能改别人的卡片", not c.db.set_card_mastery(other, cid, "known"))
    st1 = mastery_stats(c.db.cards_of(uid))
    check("统计：已掌握 1 张", st1["known"] == 1 and st1["total"] == len(mine), str(st1))
    check("掌握率按 掌握/总数 计算", st1["rate"] == round(1 / st1["total"], 4), str(st1["rate"]))
    c.db.set_card_mastery(uid, cid, "unknown")
    st2 = mastery_stats(c.db.cards_of(uid))
    check("再点「还不会」→ 待巩固", st2["unknown"] == 1 and st2["known"] == 0, str(st2))
    reset = c.db.reset_mastery(uid)
    check("重置后全部回到未复习", reset >= 1 and all(x.mastery == "new" for x in c.db.cards_of(uid)))

    print("\n[8] 导出（卡片→Anki/CSV，问答→Markdown/CSV）")
    from coursebrain.application.export import (cards_to_anki, cards_to_csv,
                                                qa_to_csv, qa_to_markdown)
    c.db.set_card_mastery(uid, cid, "unknown")      # 让「待巩固」出现在导出内容里
    mine = c.db.cards_of(uid)
    anki = cards_to_anki(mine)
    rows = [x for x in anki.splitlines() if x and not x.startswith("#")]
    check("Anki 带 Tab 表头与 HTML 开关", anki.startswith("#separator:tab") and "#html:true" in anki)
    check("Anki 一卡一行、三列（问题/答案/标签）",
          len(rows) == len(mine) and all(len(x.split("\t")) == 3 for x in rows))
    check("Anki 答案带出处", all("出自第" in x for x in rows))
    check("Anki 给不会的卡打上待巩固标签", any("待巩固" in x for x in rows))
    csv_cards = cards_to_csv(mine)
    check("卡片 CSV 带 BOM（Excel 不乱码）", csv_cards.startswith("\ufeff"))
    check("卡片 CSV 有表头与内容", "问题" in csv_cards and "答案" in csv_cards and "Q1" in csv_cards)
    check("卡片 CSV 写中文掌握度", "待巩固" in csv_cards)

    recs = c.db.qa_history(uid)
    md = qa_to_markdown(recs, "demo")
    check("问答 Markdown 含问题与答案", "用例图" in md and "**答**" in md)
    check("问答 Markdown 含出处与编号", "第 3 页" in md and "QA-" in md)
    check("问答 Markdown 标出拒答条数", "拒答 1 条" in md, md.splitlines()[4] if len(md.splitlines()) > 4 else "")
    qcsv = qa_to_csv(recs)
    check("问答 CSV 带 BOM 且含是否命中列", qcsv.startswith("\ufeff") and "是否命中" in qcsv and "否" in qcsv)
    check("空数据导出不报错", cards_to_anki([]).startswith("#separator:tab")
          and cards_to_csv([]).startswith("\ufeff") and qa_to_markdown([]).startswith("# "))

    print("\n" + "=" * 60)
    print(f"  结果：{PASS} 通过 / {FAIL} 失败")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
