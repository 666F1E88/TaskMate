"""CourseBrain 命令行入口。

用法：
    python main.py demo     跑一遍完整流程（解析→问答→卡片→DDL→历史）
    python main.py web      启动 Streamlit 界面
    python main.py chat     对话模式（需真实 key）
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from coursebrain.application.seed import seed_demo_data  # noqa: E402
from coursebrain.config import settings  # noqa: E402
from coursebrain.container import build  # noqa: E402


def demo() -> None:
    seeded = seed_demo_data(force=True)
    c = build()
    uid = c.db.ensure_user()
    print("=" * 64)
    print("  TaskMate 课程资料第二大脑 | 任务搭子小队")
    print(f"  运行模式：{settings.mode_label}")
    print("=" * 64)

    print(f"\n[0] 示例数据准备：新增资料 {seeded['added_materials']} 份、"
          f"课程待办 {seeded['added_todo_rows']} 条、问答 {seeded['added_qa']} 条"
          f"（清理旧示例 {seeded['removed_materials']} 份）")

    sample = ROOT / "demo" / "软件工程_第3章_需求分析与UML建模.txt"
    print(f"\n[1] 解析入库：{sample.name}")
    r = c.ingest.execute(uid, str(sample))
    if not r.ok:
        print("  失败：", r.error)
        return
    print(f"  {r.page_count} 页，识别 {r.ddl_count} 处 DDL，脱敏 {r.masked_count} 处"
          + ("（去重命中）" if r.duplicated else ""))

    print("\n[2] 脱敏验证")
    pages = c.db.pages_of(uid, r.material.material_id)
    priv = next((p for p in pages if "已脱敏" in p.text), None)
    print("  " + (priv.text.replace("\n", " ")[:120] if priv else "未找到隐私标记页"))
    print("  学号/手机号已脱敏：", bool(priv and "3224004271" not in priv.text and "13800138000" not in priv.text))

    print("\n[3] 溯源问答")
    for q in ("用例图有哪些核心元素？", "请讲讲量子力学黑洞理论"):
        ans = c.qa.execute(uid, q)
        print(f"  问：{q}")
        print(f"  答：{ans.answer[:160].replace(chr(10), ' ')}")
        print(f"  出处：{ans.source_pages} | 模式：{ans.mode}")

    print("\n[4] 复习卡片")
    cr = c.cards.execute(uid, r.material.material_id)
    if cr.ok:
        for card in cr.cards[:3]:
            print(f"  Q: {card.question[:60]}")
            print(f"  A: {card.answer[:60]}（第 {card.source_page} 页）")
    else:
        print("  提示：", cr.error)

    print("\n[5] DDL 识别与同步")
    items = c.ddl.detect(uid)
    for item in items[:2]:
        print(f"  识别：{item.sentence[:50]} → {item.deadline}")
        print("    " + c.ddl.sync(item).message)
    print("  待办库：")
    try:
        import sqlite3
        conn = sqlite3.connect(settings.todo_db)
        for row in conn.execute("SELECT title,deadline FROM todos ORDER BY id DESC LIMIT 5"):
            print(f"    - {row[0][:45]} | {row[1]}")
        conn.close()
    except Exception as e:
        print("   ", e)

    print("\n[6] 历史问答")
    print(f"  共 {len(c.db.qa_of(uid))} 条已落库")
    print("\n结束。")


def web() -> None:
    import subprocess
    app = ROOT / "coursebrain" / "ui" / "app.py"
    subprocess.run([sys.executable, "-m", "streamlit", "run", str(app),
                    "--server.port", "8520", "--server.headless", "true"])


def chat() -> None:
    c = build()
    if not c.is_real_ai:
        print("还没有配置模型 key（DEEPSEEK_API_KEY）。在 .env 里填上后重试，对话功能才会启用。")
        return
    uid = c.db.ensure_user()
    print("开始对话，输入 exit 退出。")
    while True:
        try:
            q = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in ("exit", "quit", "退出"):
            break
        ans = c.agent.chat(uid, q)
        print("回答：" + ans.answer)
        for t in ans.trace:
            print(f"  [工具] {t['tool']}({t['args']})")


if __name__ == "__main__":
    {"demo": demo, "web": web, "chat": chat}.get(sys.argv[1] if len(sys.argv) > 1 else "demo", demo)()
