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
# 测试固定走本地检索（离线），不受 .env 里 DEEPSEEK_API_KEY 影响：
# 否则有 key 时会调真模型，答案措辞不固定，且断言按离线抽取文案编写。
os.environ["USE_MOCK_LLM"] = "1"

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

    print("\n[9] 问题改写与追问（同义扩展 / 上下文）")
    from coursebrain.application.rewrite import is_followup, rewrite
    sample5 = ROOT / "demo" / "软件工程_第5章_测试与验收.txt"
    ing5 = c.ingest.execute(uid, str(sample5))
    check("第 5 章入库", ing5.ok, ing5.error)

    rw = rewrite("结构测试怎么用？")
    check("同义扩展：结构测试 → 白盒测试", "白盒测试" in rw.synonyms, str(rw.synonyms))
    check("意图补词：怎么用 → 用法/适用/方法", bool(rw.intents), str(rw.intents))
    check("改写保留原主题作为一条查询", any("结构测试" in q for q in rw.queries))
    ans_rw = c.qa.execute(uid, "结构测试怎么用？", persist=False)
    check("换个说法也能命中（结构测试→白盒）", ans_rw.hit and "白盒" in ans_rw.answer,
          ans_rw.answer[:40])
    check("改写说明标注同义扩展", "同义扩展" in ans_rw.rewrite_note, ans_rw.rewrite_note)

    ans_func = c.qa.execute(uid, "功能测试有哪些方法？", persist=False)
    check("功能测试 → 黑盒测试命中", ans_func.hit and "黑盒" in ans_func.answer)

    rw_why = rewrite("边界值分析为什么叫这个名字")
    check("「为什么叫这个名字」补定义意图", "定义" in rw_why.intents, str(rw_why.intents))
    ans_why = c.qa.execute(uid, "边界值分析为什么叫这个名字", persist=False)
    check("换问法仍命中边界值页", ans_why.hit and "边界值" in ans_why.answer)

    ans_miss = c.qa.execute(uid, "量子力学黑洞理论", persist=False)
    check("改写不放宽拒答", not ans_miss.hit and ans_miss.answer == settings.no_hit_message)

    check("追问识别：除了第一点还有吗", is_followup("除了第一点还有吗"))
    check("普通问题不误判为追问", not is_followup("用例图有哪些核心元素？"))
    rw_ctx = rewrite("除了第一点还有吗", "软件测试有哪些内容？")
    check("追问沿用上一问核心词", rw_ctx.is_followup and "软件测试" in rw_ctx.core,
          rw_ctx.core)

    q1 = c.qa.execute(uid, "软件测试有哪些内容？", persist=False)
    check("上一问命中第 5 章第 1 页", bool(q1.source_pages)
          and "第5章" in q1.source_pages[0] and "第 1 页" in q1.source_pages[0],
          str(q1.source_pages))
    q2 = c.qa.execute(uid, "除了第一点还有吗", persist=False,
                      prev_question="软件测试有哪些内容？", prev_answer=q1.answer,
                      prev_sources=q1.source_pages)
    check("追问不再拒答", q2.hit and bool(q2.source_pages))
    check("追问优先给上一轮没用过的页", bool(q2.source_pages) and "第 2 页" in q2.source_pages[0],
          str(q2.source_pages))
    check("追问答案来自新页", "按层次" in q2.answer or "单元测试" in q2.answer,
          q2.answer[:40])
    check("追问改写说明标注沿用上一问", "沿用上一问" in q2.rewrite_note, q2.rewrite_note)

    hits_bb = c.qa.retrieve_only(uid, "除了第一点还有吗", prev_question="黑盒测试有哪些方法")
    used_all = [f"{h.page.filename} 第 {h.page.page_num} 页" for h in hits_bb]
    ans_bb = c.qa.execute(uid, "黑盒测试有哪些方法", persist=False)
    first_pt = ans_bb.answer.splitlines()[0][2:].strip()
    ans_more = c.qa.execute(uid, "除了第一点还有吗", persist=False,
                            prev_question="黑盒测试有哪些方法",
                            prev_answer=f"- {first_pt}", prev_sources=used_all)
    check("同页还能补出剩余要点", "除了上面说过的" in ans_more.answer and first_pt not in ans_more.answer,
          ans_more.answer[:50])
    ans_none = c.qa.execute(uid, "还有吗", persist=False,
                            prev_question="黑盒测试有哪些方法",
                            prev_answer=ans_bb.answer, prev_sources=used_all)
    check("要点都列完时如实说明", "列完" in ans_none.answer or "没再提到" in ans_none.answer,
          ans_none.answer[:50])
    q3 = c.qa.execute(uid, "还有吗", persist=False,
                      prev_question="软件测试有哪些内容？",
                      prev_answer=q1.answer + "\n" + q2.answer,
                      prev_sources=q1.source_pages + q2.source_pages)
    check("连续追问仍优先同一份资料", bool(q3.source_pages) and "第5章" in q3.source_pages[0],
          str(q3.source_pages))

    print("\n[10] 登录注册与账号状态")
    ok_reg, msg_reg = c.db.register_user("beta_tester", "pass12345", "测试员")
    check("注册成功", ok_reg, msg_reg)
    ok_dup, _ = c.db.register_user("beta_tester", "pass12345")
    check("重名注册被拒", not ok_dup)
    ok_short, _ = c.db.register_user("ab", "pass12345")
    check("过短用户名被拒", not ok_short)
    ok_badname, _ = c.db.register_user("bad name!", "pass12345")
    check("非法字符用户名被拒", not ok_badname)
    ok_weak, _ = c.db.register_user("weak_pw", "123")
    check("短密码被拒", not ok_weak)
    u = c.db.verify_user("beta_tester", "pass12345")
    check("注册后能登录，默认学生角色", u is not None and u.role == "student" and u.status == "active")
    check("密码错误拒登", c.db.verify_user("beta_tester", "wrongpass") is None)
    check("不存在的账号拒登", c.db.verify_user("nobody_here", "pass12345") is None)
    admin = c.db.verify_user("admin", "admin123")
    check("管理员账号可登录", admin is not None and admin.role == "admin")
    c.db.set_user_status(u.user_id, "disabled")
    check("停用后无法登录", c.db.verify_user("beta_tester", "pass12345") is None)
    check("user_status 供登录页提示停用", c.db.user_status("beta_tester") == "disabled")
    check("user_of 反映停用状态", c.db.user_of(u.user_id).status == "disabled")
    c.db.set_user_status(u.user_id, "active")
    check("恢复启用后能登录", c.db.verify_user("beta_tester", "pass12345") is not None)

    print("\n[11] 后台管理统计与监控")
    stats = c.db.site_stats()
    check("统计含全部维度", all(k in stats for k in
          ("users", "active_users", "materials", "pages", "cards", "qa", "todos")), str(stats))
    check("用户数与库一致", stats["users"] == len(c.db.list_users()), str(stats["users"]))
    check("活跃用户数不超过总数", stats["active_users"] <= stats["users"])
    check("资料页数统计正确", stats["pages"] >= stats["materials"])
    users = c.db.list_users()
    check("用户列表带资料数与问答数",
          all("material_count" in x and "qa_count" in x for x in users))
    me_row = next(x for x in users if x["user_id"] == uid)
    check("当前用户资料计数正确", me_row["material_count"] >= 2, str(me_row["material_count"]))
    tester_row = next(x for x in users if x["username"] == "beta_tester")
    check("新注册用户计数为 0", tester_row["material_count"] == 0 and tester_row["qa_count"] == 0)
    admin_row = next(x for x in users if x["role"] == "admin")
    check("列表里有管理员", admin_row["username"] == "admin")
    all_mats = c.db.all_materials()
    check("全站资料列表带用户名", len(all_mats) >= 2 and all(x.get("username") for x in all_mats))
    all_qa_rows = c.db.all_qa()
    check("全站问答列表带用户名", len(all_qa_rows) >= 2 and all(x.get("username") for x in all_qa_rows))
    check("问答按编号倒序", all_qa_rows[0]["qa_id"] >= all_qa_rows[-1]["qa_id"])
    check("问答监控能看到拒答记录",
          any(settings.no_hit_message in (x.get("answer") or "") for x in all_qa_rows))

    print("\n[12] Word（docx）解析")
    import zipfile

    def _make_docx(path: Path, paras: list[str]) -> None:
        """用标准库造一个最小 docx（真实文件的简化版），测解析不用外部样例。"""
        body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
        xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<w:document '
               'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               f"<w:body>{body}</w:body></w:document>")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", xml)

    paras = ["## 第一章 概述"] + [f"第{i}条要点：分布式存储与计算的基本概念。" * 8 for i in range(1, 9)]
    paras.append("作业请在2026-12-20前提交，逾期不收。")
    docx_path = Path(TMP) / "beta_word.docx"
    _make_docx(docx_path, paras)
    prw = parse_file(docx_path)
    check("docx 解析成功", prw.ok, prw.error)
    n_pages = prw.page_count if hasattr(prw, "page_count") else len(prw.pages)
    check("长文档按 ~500 字分页", n_pages >= 3, f"实际 {n_pages} 页")
    joined = "\n".join(p.text for p in prw.pages)
    check("分页不丢内容", all(f"第{i}条要点" in joined for i in (1, 4, 8)))
    check("单页不超过 500 字加一个段落", all(len(p.text) <= 700 for p in prw.pages))
    check("docx 里识别到 DDL 页", any(p.is_ddl for p in prw.pages))
    ing_w = c.ingest.execute(uid, str(docx_path))
    check("docx 入库成功", ing_w.ok, ing_w.error)
    hits_w = c.qa.retrieve_only(uid, "分布式存储与计算的基本概念", material_ids=[ing_w.material.material_id])
    check("docx 内容可被检索", len(hits_w) > 0)
    bad_docx = Path(TMP) / "broken.docx"
    bad_docx.write_bytes(b"not a zip")
    pr_bad = parse_file(bad_docx)
    check("损坏 docx 明确报错不崩溃", not pr_bad.ok and "解析失败" in pr_bad.error, pr_bad.error[:40])

    print("\n" + "=" * 60)
    print(f"  结果：{PASS} 通过 / {FAIL} 失败")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
