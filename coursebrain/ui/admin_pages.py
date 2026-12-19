"""后台管理端：对应原型 P9-P13。

只有 role == "admin" 的账号能进；从主页面「后台管理」入口或 ?page=admin_home 进入。
五个页面：管理首页 / 用户管理 / 资料管理 / 问答监控 / 系统配置。
"""
from __future__ import annotations

import html
import os
from pathlib import Path

import streamlit as st

from ..config import RUNTIME_KEYS, settings, update_runtime
from ..container import Container
from .auth import page_href

ADMIN_PAGES = [
    ("admin_home", "管理首页"),
    ("admin_users", "用户管理"),
    ("admin_materials", "资料管理"),
    ("admin_qa", "问答监控"),
    ("admin_settings", "系统配置"),
]

CONFIG_LABELS = {
    "model": "大模型",
    "min_score": "BM25 检索阈值（低于即拒答）",
    "min_term_cover": "关键词覆盖率下限",
    "top_k": "检索返回页数 top_k",
    "max_file_mb": "文件大小上限（MB）",
}


def _guard() -> bool:
    """非管理员访问后台时拦截。"""
    if st.session_state.get("role") == "admin":
        return True
    st.markdown('<div class="empty-box"><div class="empty-title">这里只有管理员能进</div>'
                '<div class="empty-sub">用管理员账号登录后再来。'
                f'<a class="inline-link" href="{page_href("home")}" target="_self">回主页面 →</a>'
                '</div></div>', unsafe_allow_html=True)
    return False


def _admin_nav(active: str) -> None:
    """后台顶部导航条 + 返回前台入口。"""
    links = "".join(
        f'<a class="inline-link" style="margin-right:18px;'
        f'{"color:#111827;border-bottom:2px solid #4F46E5;padding-bottom:2px;" if key == active else ""}"'
        f' href="{page_href(key)}" target="_self">{label}</a>'
        for key, label in ADMIN_PAGES)
    st.markdown(
        f'<div style="margin-bottom:16px;">{links}'
        f'<a class="inline-link" style="float:right;" href="{page_href("home")}" target="_self">← 回前台</a>'
        f'</div>', unsafe_allow_html=True)


def _stat_row(items) -> None:
    cols = st.columns(len(items))
    for col, (kind, value, label, note) in zip(cols, items):
        with col:
            st.markdown(
                f'<div class="stat {kind}"><div class="stat-num">{value}</div>'
                f'<div class="stat-lbl">{label}</div>'
                f'<div class="stat-note">{html.escape(note)}</div></div>',
                unsafe_allow_html=True)


# ---------- P9 管理首页 ----------
def page_admin_home(c: Container) -> None:
    if not _guard():
        return
    _admin_nav("admin_home")
    s = c.db.site_stats()
    st.markdown('<div class="page-title">管理首页</div>'
                '<div class="page-sub">全站运营总览，数据实时读库。</div>',
                unsafe_allow_html=True)
    _stat_row([
        ("indigo", f"{s['users']} 人", "注册用户", f"启用中 {s['active_users']} 人"),
        ("teal", f"{s['materials']} 份", "全站资料", f"共 {s['pages']} 页"),
        ("amber", f"{s['qa']} 次", "问答次数", "每条都带页码出处"),
        ("rose", f"{s['cards']} 张", "复习卡片", f"待办 {s['todos']} 条"),
    ])

    st.write("")
    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True):
            st.markdown('<div class="panel-title">系统状态</div>', unsafe_allow_html=True)
            for name, path in (("主数据库", settings.course_db), ("待办库", settings.todo_db)):
                size = os.path.getsize(path) / 1024 if os.path.exists(path) else 0
                st.markdown(
                    f'<div class="mat-line" style="padding:7px 0;border-bottom:1px solid #F1F3F8;">'
                    f'<b style="font-size:12.5px;">{name}</b>'
                    f'<span style="color:#0D9488;">● 正常</span>'
                    f'<span style="color:#9AA6B8;margin-left:10px;">{size:.1f} KB</span></div>',
                    unsafe_allow_html=True)
            st.markdown(
                f'<div class="mat-line" style="padding:7px 0;">'
                f'<b style="font-size:12.5px;">运行模式</b>'
                f'<span style="color:#475569;">{html.escape(c.mode)} · 模型 {html.escape(settings.model)}</span>'
                f'</div>', unsafe_allow_html=True)
    with right:
        with st.container(border=True):
            st.markdown('<div class="panel-title">最新上传</div>'
                        '<div class="panel-sub">全站最近 5 份资料</div>', unsafe_allow_html=True)
            mats = c.db.all_materials()[:5]
            if not mats:
                st.caption("还没有人上传资料。")
            for m in mats:
                st.markdown(
                    f'<div class="mat-line" style="padding:6px 0;border-bottom:1px solid #F1F3F8;">'
                    f'<b style="font-size:12.5px;">{html.escape(m["filename"])}</b>'
                    f'<span style="color:#9AA6B8;">{m["username"] or "?"} · {m["page_count"]} 页 · '
                    f'{str(m["upload_time"])[:16]}</span></div>',
                    unsafe_allow_html=True)


# ---------- P10 用户管理 ----------
def page_admin_users(c: Container) -> None:
    if not _guard():
        return
    _admin_nav("admin_users")
    users = c.db.list_users()
    st.markdown('<div class="page-title">用户管理</div>'
                f'<div class="page-sub">共 {len(users)} 个注册用户。停用后该账号无法登录，数据保留。</div>',
                unsafe_allow_html=True)

    keyword = st.text_input("搜索", placeholder="按用户名或昵称过滤", key="admin_user_kw",
                            label_visibility="collapsed")
    if keyword.strip():
        kw = keyword.strip().lower()
        users = [u for u in users if kw in u["username"].lower() or kw in (u["nickname"] or "").lower()]

    with st.container(border=True):
        if not users:
            st.caption("没有匹配的用户。")
        me = st.session_state.get("uid")
        for u in users:
            row, act = st.columns([6.4, 1], vertical_alignment="center")
            with row:
                status = ('<span class="pri low">已停用</span>' if u["status"] != "active"
                          else '<span class="pri mid" style="background:#ECFDF5;color:#047857;">启用中</span>')
                role = ('<span class="pri mid">管理员</span>' if u["role"] == "admin"
                        else '<span class="pri low">学生</span>')
                st.markdown(
                    f'<div class="todo-item"><div class="ti-title">{html.escape(u["username"])}'
                    f'<span style="color:#9AA6B8;font-weight:500;">（{html.escape(u["nickname"] or "-")}）</span></div>'
                    f'<div class="ti-meta">{role}{status}'
                    f'<span class="src-chip">资料 {u["material_count"]} 份 · 问答 {u["qa_count"]} 次 · '
                    f'注册于 {str(u["created_at"])[:10]}</span></div></div>',
                    unsafe_allow_html=True)
            with act:
                cant = u["user_id"] == me or u["role"] == "admin"
                if u["status"] == "active":
                    if st.button("停用", key=f"ban_{u['user_id']}", use_container_width=True,
                                 disabled=cant, help="管理员和自己不能停用" if cant else None):
                        c.db.set_user_status(u["user_id"], "disabled")
                        st.toast(f"已停用 {u['username']}")
                        st.rerun()
                else:
                    if st.button("启用", key=f"unban_{u['user_id']}", use_container_width=True):
                        c.db.set_user_status(u["user_id"], "active")
                        st.toast(f"已恢复 {u['username']}")
                        st.rerun()


# ---------- P11 资料管理 ----------
def page_admin_materials(c: Container) -> None:
    if not _guard():
        return
    _admin_nav("admin_materials")
    mats = c.db.all_materials()
    st.markdown('<div class="page-title">资料管理</div>'
                f'<div class="page-sub">全站共 {len(mats)} 份资料。删除会连带清掉它的页面、卡片和问答，不可恢复。</div>',
                unsafe_allow_html=True)

    with st.container(border=True):
        if not mats:
            st.caption("还没有资料。")
            return
        for m in mats:
            row, act = st.columns([6.4, 1], vertical_alignment="center")
            status_cls = {"ok": "", "parsing": "mid", "failed": "high"}.get(m["parse_status"], "")
            status_txt = {"ok": "解析完成", "parsing": "解析中", "failed": "解析失败"}.get(
                m["parse_status"], m["parse_status"])
            # 兼容 Python 3.10/3.11：f-string 表达式里不能出现反斜杠（原写法会 SyntaxError），
            # 所以把这段 style 提前算好，再拼进模板。
            status_style = '' if status_cls else ' style="background:#ECFDF5;color:#047857;"'
            with row:
                st.markdown(
                    f'<div class="todo-item"><div class="ti-title">{html.escape(m["filename"])}</div>'
                    f'<div class="ti-meta"><span class="pri {status_cls or "low"}"{status_style}>'
                    f'{status_txt}</span>'
                    f'<span class="src-chip">{html.escape(m["username"] or "?")} · '
                    f'{m["file_type"].upper()} · {m["page_count"]} 页 · {str(m["upload_time"])[:16]}</span>'
                    f'</div></div>',
                    unsafe_allow_html=True)
            with act:
                confirm_key = f"confirm_del_{m['material_id']}"
                if st.session_state.get(confirm_key):
                    if st.button("确认删除", key=f"del2_{m['material_id']}", type="primary",
                                 use_container_width=True):
                        c.db.delete_material(m["material_id"])
                        st.session_state.pop(confirm_key, None)
                        st.toast(f"已删除 {m['filename']}")
                        st.rerun()
                else:
                    if st.button("删除", key=f"del_{m['material_id']}", use_container_width=True):
                        st.session_state[confirm_key] = True
                        st.warning(f"再点一次「确认删除」，就会删掉 {m['filename']} 及其派生数据。")


# ---------- P12 问答监控 ----------
def page_admin_qa(c: Container) -> None:
    if not _guard():
        return
    _admin_nav("admin_qa")
    records = c.db.all_qa()
    no_hit = sum(1 for r in records if settings.no_hit_message in r["answer"])
    st.markdown('<div class="page-title">问答监控</div>'
                f'<div class="page-sub">全站最近 {len(records)} 条问答，其中 {no_hit} 条触发未命中拒答。</div>',
                unsafe_allow_html=True)

    keyword = st.text_input("搜索", placeholder="按用户或问题过滤", key="admin_qa_kw",
                            label_visibility="collapsed")
    if keyword.strip():
        kw = keyword.strip().lower()
        records = [r for r in records
                   if kw in r["question"].lower() or kw in (r["username"] or "").lower()]

    if not records:
        st.markdown('<div class="empty-box"><div class="empty-title">还没有问答记录</div>'
                    '<div class="empty-sub">有学生提问后，这里会逐条列出。</div></div>',
                    unsafe_allow_html=True)
        return
    for r in records:
        missed = settings.no_hit_message in r["answer"]
        badge = ('<span class="pri high">未命中·已拒答</span>' if missed
                 else '<span class="pri mid" style="background:#ECFDF5;color:#047857;">已溯源</span>')
        srcs = "".join(f'<span class="source-chip">{html.escape(s)}</span>'
                       for s in r["source_pages"]) or '<span class="src-chip">无出处</span>'
        with st.expander(f'{r["username"] or "?"}：{r["question"][:38]}'
                         f'{"…" if len(r["question"]) > 38 else ""}'):
            st.markdown(f'{badge}<span class="src-chip">QA-{r["qa_id"]:04d} · '
                        f'{str(r["created_at"])[:16]}</span>', unsafe_allow_html=True)
            st.write(r["answer"])
            st.markdown(srcs, unsafe_allow_html=True)


# ---------- P13 系统配置 ----------
def page_admin_settings(c: Container) -> None:
    if not _guard():
        return
    _admin_nav("admin_settings")
    st.markdown('<div class="page-title">系统配置</div>'
                '<div class="page-sub">改动保存后立即生效（写入 admin_config 表，重启也会保留）。</div>',
                unsafe_allow_html=True)

    defaults = {"model": settings.model, "min_score": settings.min_score,
                "min_term_cover": settings.min_term_cover, "top_k": settings.top_k,
                "max_file_mb": settings.max_file_mb}

    with st.container(border=True):
        with st.form("admin_cfg_form"):
            model = st.text_input(CONFIG_LABELS["model"], value=str(defaults["model"]))
            min_score = st.slider(CONFIG_LABELS["min_score"], 0.1, 1.0,
                                  float(defaults["min_score"]), 0.05)
            min_cover = st.slider(CONFIG_LABELS["min_term_cover"], 0.05, 1.0,
                                  float(defaults["min_term_cover"]), 0.05)
            col_a, col_b = st.columns(2)
            top_k = col_a.number_input(CONFIG_LABELS["top_k"], 1, 10, int(defaults["top_k"]))
            max_mb = col_b.number_input(CONFIG_LABELS["max_file_mb"], 1, 50,
                                        int(defaults["max_file_mb"]))
            privacy_ver = st.text_input("隐私声明版本号",
                                        value=c.db.get_config("privacy_version", "v1.0"))
            save = st.form_submit_button("保存配置", type="primary", use_container_width=True)

        if save:
            values = {"model": model.strip() or defaults["model"],
                      "min_score": min_score, "min_term_cover": min_cover,
                      "top_k": int(top_k), "max_file_mb": int(max_mb)}
            for key, value in values.items():
                c.db.set_config(f"runtime_{key}", str(value))
            c.db.set_config("privacy_version", privacy_ver.strip() or "v1.0")
            update_runtime(**values)
            st.toast("配置已保存，立即生效")
            st.rerun()

    with st.container(border=True):
        st.markdown('<div class="panel-title">配置说明</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="hint">· 检索阈值调高更保守（少幻觉但可能误拒答），调低更宽松；<br>'
            '· 文件上限与解析服务内存相关，建议保持 10MB；<br>'
            '· 隐私声明版本号会展示在登录/注册页的勾选文案里；<br>'
            '· 模型名需兼容 OpenAI 接口，切换后要重新验证问答链路。</div>',
            unsafe_allow_html=True)
