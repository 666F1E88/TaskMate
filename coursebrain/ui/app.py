"""Streamlit 前台：课程资料第二大脑。

启动：python main.py web  → http://localhost:8520
兼容 Streamlit 1.30+（Anaconda 自带 1.37 亦可）。

资料是全局的：任何页面都能添加上传，问答、卡片、待办读的是同一批文件。
"""
from __future__ import annotations

import html
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from coursebrain.application.ddl import _similar_title  # noqa: E402
from coursebrain.application.cards import mastery_stats  # noqa: E402
from coursebrain.application.export import (  # noqa: E402
    cards_to_anki, cards_to_csv, qa_to_csv, qa_to_markdown,
)
from coursebrain.application.rewrite import clean_core  # noqa: E402
from coursebrain.ui.admin_pages import (  # noqa: E402
    page_admin_home, page_admin_materials, page_admin_qa,
    page_admin_settings, page_admin_users,
)
from coursebrain.ui.auth import (  # noqa: E402
    page_href, render_auth, resolve_token, revoke_token,
)
from coursebrain.application.seed import seed_demo_data  # noqa: E402
from coursebrain.application.todos import (  # noqa: E402
    add_todo, list_todos, remove_todo, set_done,
)
from coursebrain.config import settings  # noqa: E402
from coursebrain.container import build  # noqa: E402

st.set_page_config(
    page_title="课程资料第二大脑", page_icon="", layout="wide",
    initial_sidebar_state="collapsed",
)

PAGE_KEYS = {"home", "qa", "cards", "ddl", "parse", "history",
             "admin_home", "admin_users", "admin_materials", "admin_qa", "admin_settings"}
ADMIN_KEYS = {"admin_home", "admin_users", "admin_materials", "admin_qa", "admin_settings"}
DEFAULT_PAGE = "home"

CUSTOM_CSS = """
<style>
  [data-testid="stAppViewContainer"] {background:#F5F7FB;color:#1F2937;}
  [data-testid="stSidebar"], [data-testid="collapsedControl"] {display:none !important;}
  [data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"],
  #MainMenu, footer {display:none !important;}
  .block-container {padding-top:2.6rem;padding-bottom:2.6rem;max-width:1400px;}

  /* 页头 */
  .back {display:inline-block;font-size:12px;color:#98A1B2;text-decoration:none;
         margin-bottom:8px;font-weight:600;}
  .back:hover {color:#4F46E5;}
  .page-title {font-size:23px;font-weight:800;color:#111827;letter-spacing:.2px;}
  .page-sub {font-size:13px;color:#818C9E;margin:6px 0 18px 0;line-height:1.7;}

  /* 首页 */
  .hero {background:linear-gradient(118deg,#312E81 0%,#4F46E5 55%,#6D6AF0 100%);
         color:white;padding:30px 34px;border-radius:22px;margin-bottom:20px;
         box-shadow:0 14px 34px rgba(49,46,129,.20);position:relative;overflow:hidden;}
  .hero:after {content:"";position:absolute;right:-50px;top:-80px;width:270px;height:270px;
               border-radius:50%;background:rgba(255,255,255,.07);}
  .hero-title {font-size:28px;font-weight:800;letter-spacing:.3px;}
  .hero-sub {font-size:13.5px;opacity:.93;margin-top:9px;max-width:620px;line-height:1.8;}
  .hero-badge {display:inline-block;padding:5px 13px;border-radius:999px;font-size:11.5px;
               font-weight:700;background:rgba(255,255,255,.18);color:#fff;margin-top:15px;
               letter-spacing:.4px;}

  .feature-grid {display:grid;grid-template-columns:repeat(3,1fr);gap:16px;}
  .feature-card {display:block;background:#fff;border:1px solid #E7EAF2;border-radius:18px;
      padding:22px 24px 20px;text-decoration:none;color:inherit;
      box-shadow:0 3px 14px rgba(15,23,42,.045);transition:all .16s ease;}
  .feature-card:hover {transform:translateY(-3px);border-color:#C7D2FE;
      box-shadow:0 14px 30px rgba(79,70,229,.14);}
  .feature-icon {width:36px;height:36px;border-radius:11px;display:flex;align-items:center;
      justify-content:center;font-size:14px;font-weight:800;margin-bottom:13px;}
  .fi-indigo {background:#EEF2FF;color:#4F46E5;}
  .fi-amber {background:#FEF3C7;color:#B45309;}
  .fi-teal {background:#CCFBF1;color:#0D9488;}
  .feature-title {font-size:16.5px;font-weight:800;color:#111827;}
  .feature-desc {font-size:12.5px;color:#8A94A6;margin-top:7px;line-height:1.7;min-height:42px;}
  .feature-go {font-size:12px;font-weight:750;color:#4F46E5;margin-top:12px;}

  .home-foot {font-size:12px;color:#A2ABBB;margin-top:20px;line-height:1.7;}

  /* 资料条 */
  .mat-wrap {border-left:3px solid #C7D2FE;padding:2px 0 2px 15px;}
  .mat-line {font-size:12.5px;color:#8A94A6;line-height:1.7;}
  .mat-line b {color:#111827;font-size:13.5px;font-weight:750;margin-right:10px;}
  .mat-chips {margin-top:7px;}
  .mat-chip {display:inline-block;background:#F3F5FA;border:1px solid #E6E9F2;color:#475569;
             padding:3px 11px;border-radius:999px;font-size:11.5px;margin-right:7px;}
  .mat-chip i {font-style:normal;color:#9AA6B8;margin-left:7px;}
  .mat-more {font-size:11.5px;color:#9AA6B8;}
  /* 资料多选：淡靛蓝标签，别太扎眼 */
  [data-testid="stMultiSelect"] span[data-baseweb="tag"] {
      background:#EEF2FF !important;color:#4338CA !important;
      border:1px solid #DDE3FB;border-radius:8px;font-size:12px;}
  [data-testid="stMultiSelect"] span[data-baseweb="tag"] span {color:#4338CA;}
  [data-testid="stMultiSelect"] input {font-size:12.5px;}

  /* 卡片 / 面板 */
  /* 只给真正带边框的容器加卡片样式，普通分块保持透明 */
  [data-testid="stVerticalBlockBorderWrapper"]:not(.st-emotion-cache-0) {
      background:#FFFFFF;border:1px solid #E7EAF2;border-radius:16px;
      box-shadow:0 3px 14px rgba(15,23,42,.04);}
  .panel-title {font-size:15.5px;font-weight:800;color:#111827;}
  .panel-sub {font-size:12px;color:#98A1B2;margin-top:4px;line-height:1.6;}
  .card-title {font-size:15px;font-weight:800;color:#111827;margin:0 0 4px 0;}
  .card-sub {font-size:12px;color:#98A1B2;margin:0 0 4px 0;line-height:1.6;}
  .inline-link {font-size:12.5px;color:#4F46E5;font-weight:700;text-decoration:none;}
  .inline-link:hover {text-decoration:underline;}

  /* 统计 */
  .stat {background:#fff;border:1px solid #E7EAF2;border-radius:16px;padding:22px 20px 18px;
         box-shadow:0 3px 14px rgba(15,23,42,.04);position:relative;overflow:hidden;}
  .stat:before {content:"";position:absolute;left:0;top:0;width:100%;height:4px;}
  .stat.indigo:before {background:linear-gradient(90deg,#4F46E5,#818CF8);}
  .stat.teal:before {background:linear-gradient(90deg,#0D9488,#2DD4BF);}
  .stat.amber:before {background:linear-gradient(90deg,#D97706,#FBBF24);}
  .stat.rose:before {background:linear-gradient(90deg,#E11D48,#FB7185);}
  .stat-num {font-size:28px;font-weight:800;color:#111827;line-height:1.1;}
  .stat-lbl {font-size:12.5px;color:#6B7280;margin-top:6px;font-weight:650;}
  .stat-note {font-size:11.5px;color:#A2ABBB;margin-top:3px;}

  /* 标签 */
  .ddl-chip {display:inline-block;background:#FFF7ED;color:#9A3412;padding:3px 10px;
             border-radius:7px;font-size:11px;font-weight:650;border:1px solid #FED7AA;
             margin-right:7px;}
  .src-chip {display:inline-block;background:#F4F6FA;color:#64748B;padding:3px 9px;
             border-radius:7px;font-size:11px;border:1px solid #E8ECF4;margin-right:7px;}
  .source-chip {display:inline-block;background:#EEF2FF;color:#3730A3;padding:3px 10px;
                border-radius:7px;font-size:11px;margin:8px 6px 0 0;border:1px solid #DDE1FF;}
  .rewrite-note {display:inline-block;background:#F1F5F9;color:#64748B;border:1px solid #E2E8F0;
                 border-radius:7px;font-size:11px;padding:2px 9px;margin-top:8px;line-height:1.6;}
  .pri {display:inline-block;padding:2px 9px;border-radius:6px;font-size:11px;font-weight:700;
        margin-right:7px;}
  .pri.high {background:#FFE4E6;color:#BE123C;}
  .pri.mid {background:#FEF3C7;color:#B45309;}
  .pri.low {background:#F1F5F9;color:#64748B;}
  .hint {font-size:12px;color:#7E8899;line-height:1.7;}

  /* 按钮统一：次要按钮淡边框、悬停变靛蓝 */
  [data-testid="stBaseButton-secondary"] {background:#fff;border:1px solid #E7EAF2;color:#374151;
      font-weight:600;box-shadow:none;}
  [data-testid="stBaseButton-secondary"]:hover {border-color:#C7D2FE;color:#4F46E5;
      background:#F8F9FE;}
  [data-testid="stBaseButton-primary"] {background:#4F46E5;border:1px solid #4F46E5;
      font-weight:650;box-shadow:0 4px 12px rgba(79,70,229,.18);}
  [data-testid="stBaseButton-primary"]:hover {background:#4338CA;border-color:#4338CA;}

  /* 待办行 */
  .group-title {font-size:13px;font-weight:750;color:#374151;margin:20px 0 9px 2px;}
  .group-title span {font-weight:500;color:#9AA6B8;}
  [data-testid="stExpander"] {background:#fff;border:1px solid #E7EAF2;border-radius:14px;
      box-shadow:0 2px 10px rgba(15,23,42,.035);margin-bottom:2px;}
  [data-testid="stExpander"] summary {font-size:13.5px;font-weight:650;color:#1F2937;}
  .empty-box {border:1px dashed #D8DEEA;border-radius:16px;background:#FBFCFE;
              text-align:center;padding:44px 20px;margin-top:4px;}
  .empty-title {font-size:15px;font-weight:750;color:#374151;}
  .empty-sub {font-size:12.5px;color:#98A1B2;margin-top:8px;line-height:1.75;}
  .todo-item {background:#FAFBFE;border:1px solid #EEF1F7;border-radius:12px;
              padding:11px 15px;}
  .ti-title {font-size:13.5px;font-weight:650;color:#1F2937;line-height:1.55;}
  .ti-meta {margin-top:7px;}

  /* 按钮文字一律单行，长了省略 */
  [data-testid^="stBaseButton"] {overflow:hidden;}
  [data-testid^="stBaseButton"] p {white-space:nowrap;overflow:hidden;
      text-overflow:ellipsis;max-width:100%;}

  /* 问答 */
  .rail-title {font-size:13.5px;font-weight:800;color:#111827;}
  .rail-sub {font-size:11.5px;color:#9AA2B1;margin:3px 0 12px 0;line-height:1.5;}
  .rail-sep {height:1px;background:#EFF2F8;margin:14px 0 12px;}
  .rail-label {font-size:11px;color:#9AA2B1;font-weight:700;margin:0 0 8px 2px;
               letter-spacing:.5px;}
  .rail-now {background:#EEF2FF;border:1px solid #DDE3FB;border-radius:10px;
             padding:9px 12px;margin-bottom:8px;}
  .rail-now b {display:block;font-size:13px;font-weight:750;color:#4338CA;}
  .rail-now span {font-size:10.5px;color:#939BEA;}
  .bubble-user {background:#4F46E5;color:#fff;border-radius:16px 16px 4px 16px;
                padding:12px 17px;margin:8px 0 12px auto;max-width:72%;
                font-size:14.5px;line-height:1.75;width:fit-content;
                box-shadow:0 4px 12px rgba(79,70,229,.18);}
  .bubble-ai {background:#F7F8FC;color:#1F2937;border:1px solid #E7EAF2;
              border-radius:16px 16px 16px 4px;padding:15px 19px;margin:4px auto 20px 0;
              max-width:88%;font-size:14.5px;line-height:1.9;}
  .chat-empty {text-align:center;padding:170px 16px 24px;}
  .chat-empty-title {font-size:20px;font-weight:800;color:#111827;}
  .chat-empty-sub {font-size:13px;color:#94A0B2;margin-top:9px;line-height:1.75;}
  [data-testid="stChatInput"] {margin-top:14px;}

  /* 顶栏 */
  .topbar {display:flex;justify-content:flex-end;align-items:center;margin-bottom:6px;}

  /* 解析预览 */
  .page-sep {font-size:12px;font-weight:750;color:#4338CA;background:#EEF2FF;
             border:1px solid #DDE3FB;border-radius:8px;padding:4px 12px;
             display:inline-block;margin-bottom:10px;}
  .page-text {font-size:13.5px;line-height:1.95;color:#1F2937;white-space:pre-wrap;}
  .page-text mark {background:#FEF08A;color:#713F12;border-radius:4px;padding:0 3px;}
  .ddl-flag {display:inline-block;background:#FFF7ED;color:#9A3412;border:1px solid #FED7AA;
             border-radius:7px;font-size:11px;font-weight:650;padding:2px 9px;margin-left:8px;}

  /* 卡片自测（翻面背卡 + 掌握度） */
  .quiz-progress {font-size:12px;color:#98A1B2;font-weight:750;letter-spacing:.5px;}
  .quiz-q {font-size:22px;font-weight:800;color:#111827;line-height:1.55;margin:12px 0 8px 0;}
  .quiz-a {font-size:14.5px;color:#1F2937;line-height:1.9;background:#F7F8FC;
           border-left:3px solid #4F46E5;border-radius:10px;padding:13px 16px;}
  .mastery-chip {display:inline-block;padding:3px 10px;border-radius:7px;font-size:11px;
                 font-weight:700;border:1px solid transparent;margin:8px 6px 0 0;}
  .mastery-known {background:#CCFBF1;color:#0D9488;border-color:#99F6E4;}
  .mastery-unknown {background:#FEF3C7;color:#B45309;border-color:#FDE68A;}
  .mastery-new {background:#F1F5F9;color:#64748B;border-color:#E2E8F0;}
</style>
"""


# ---------- 基础设施 ----------
@st.cache_resource(show_spinner=False)
def get_container():
    return build()


def ensure_uid() -> int:
    if "uid" not in st.session_state:
        st.session_state.uid = get_container().db.ensure_user()
    return st.session_state.uid


def current_page_key() -> str:
    qp = st.query_params.get("page")
    key = qp[0] if isinstance(qp, list) and qp else qp
    if isinstance(key, str) and key in PAGE_KEYS:
        st.session_state.page = key
        return key
    saved = st.session_state.get("page")
    return saved if saved in PAGE_KEYS else DEFAULT_PAGE


def render_head(key: str, title: str, sub: str):
    link = ("" if key == "home" else
            f'<a class="back" href="{page_href("home")}" target="_self">← 主页面</a>')
    st.markdown(f'{link}<div class="page-title">{html.escape(title)}</div>'
                f'<div class="page-sub">{html.escape(sub)}</div>', unsafe_allow_html=True)


def short_name(name: str) -> str:
    stem = name.rsplit(".", 1)[0]
    stem = stem.replace("软件工程_", "").replace("软件工程课程_", "")
    return stem.replace("_", " ").strip()


def _days_left(deadline: str) -> int | None:
    try:
        return (datetime.strptime(deadline, "%Y-%m-%d").date() - date.today()).days
    except Exception:
        return None


def _ddl_text(deadline: str) -> str:
    left = _days_left(deadline)
    if left is None:
        return deadline
    if left < 0:
        return f"{deadline} · 已过"
    if left == 0:
        return f"{deadline} · 今天"
    return f"{deadline} · 剩 {left} 天"


def recent_questions(uid: int) -> list:
    """同一个问题只留最新一条，避免历史里一长串重复。"""
    seen, out = set(), []
    for rec in get_container().db.qa_of(uid):
        key = rec.question.strip()
        if key in seen:
            continue
        seen.add(key)
        out.append(rec)
    return out


# ---------- 对话列表（左侧栏） ----------
def _convs() -> list:
    if "convs" not in st.session_state:
        st.session_state.convs = [{"id": 0, "msgs": []}]
        st.session_state.active_conv = 0
        st.session_state.conv_seq = 0
    return st.session_state.convs


def _active_conv() -> dict:
    convs = _convs()
    for cv in convs:
        if cv["id"] == st.session_state.active_conv:
            return cv
    st.session_state.active_conv = convs[0]["id"]
    return convs[0]


def _cur_msgs() -> list:
    return _active_conv()["msgs"]


def _conv_title(cv: dict) -> str:
    for msg in cv["msgs"]:
        if msg["role"] == "user":
            text = msg["content"].strip().replace("\n", " ")
            return text if len(text) <= 11 else text[:11] + "…"
    return "新对话"


def new_conversation(open_upload: bool = False) -> None:
    """开一条新对话。当前这条还没说话就直接用它，别越点越多空对话。"""
    cur = _active_conv()
    if not cur["msgs"]:
        if open_upload:
            st.session_state.show_upload = True
        return
    st.session_state.conv_seq = st.session_state.get("conv_seq", 0) + 1
    cid = st.session_state.conv_seq
    _convs().insert(0, {"id": cid, "msgs": []})
    st.session_state.active_conv = cid
    if open_upload:
        st.session_state.show_upload = True


def open_history(rec) -> None:
    """点历史提问：已有同题对话就切过去，没有就新开一条装着这一轮。"""
    for cv in _convs():
        if cv["msgs"] and cv["msgs"][0]["role"] == "user" \
                and cv["msgs"][0]["content"] == rec.question:
            st.session_state.active_conv = cv["id"]
            return
    new_conversation(open_upload=False)
    _cur_msgs().extend([
        {"role": "user", "content": rec.question},
        {"role": "assistant", "content": rec.answer, "sources": rec.source_pages},
    ])


# ---------- 资料条 + 上传面板（每页都有，上传一次全站可用） ----------
def _ingest_once(uid: int, uploaded) -> None:
    """同一份文件只处理一次，避免 rerun 反复入库。"""
    sig = f"{uploaded.name}:{uploaded.size}"
    done = st.session_state.setdefault("uploaded_sigs", [])
    if sig in done:
        return

    tmp = Path(settings.course_db).parent / "uploads" / uploaded.name
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(uploaded.getbuffer())
    with st.spinner("正在读这份资料…"):
        result = get_container().ingest.execute(uid, str(tmp))
    done.append(sig)

    if not result.ok:
        st.session_state.upload_note = {"text": f"这份文件没读进来：{result.error}", "ddl": 0}
    elif result.duplicated:
        st.session_state.upload_note = {
            "text": f"{short_name(uploaded.name)} 之前在库里，没有重复导入", "ddl": 0}
    else:
        st.session_state.upload_note = {
            "text": f"已加入 {short_name(uploaded.name)}：{result.page_count} 页",
            "ddl": result.ddl_count,
        }
    st.rerun()


def _upload_panel(uid: int) -> None:
    c = get_container()
    mats = c.db.materials_of(uid)
    with st.container(border=True):
        head_l, head_r = st.columns([5.4, 1], vertical_alignment="center")
        with head_l:
            st.markdown('<div class="panel-title">添加资料</div>'
                        '<div class="panel-sub">把文件拖进下面的框，或点 Browse files；PDF、PPT、Word、TXT、MD 都行，可以一次选多份</div>',
                        unsafe_allow_html=True)
        with head_r:
            if mats and st.button("收起", key="up_close", use_container_width=True):
                st.session_state.show_upload = False
                st.rerun()

        note = st.session_state.pop("upload_note", None)
        if note:
            st.success(note["text"])
            if note.get("ddl"):
                st.markdown(
                    f'<a class="inline-link" href="{page_href("ddl")}" target="_self">'
                    f'里面提到 {note["ddl"]} 个截止日期，去待办看看 →</a>',
                    unsafe_allow_html=True)

        consent = st.checkbox("这些资料只用于我自己的复习", key="course_consent")
        if not consent:
            st.caption("勾一下上面这句，就可以上传了。")
        uploaded = st.file_uploader(
            "选择资料", type=["pdf", "pptx", "ppt", "txt", "md", "docx"],
            disabled=not consent, key="course_uploader", label_visibility="collapsed",
        )
        if consent and uploaded:
            _ingest_once(uid, uploaded)

        if mats:
            st.markdown('<div class="hint" style="margin-top:6px;">已经在库里的</div>',
                        unsafe_allow_html=True)
            for m in mats:
                st.markdown(
                    f'<div class="mat-line" style="padding:6px 0;border-bottom:1px solid #F1F3F8;">'
                    f'<b style="font-size:12.5px;">{html.escape(short_name(m.filename))}</b>'
                    f'<span style="color:#9AA6B8;">{m.page_count} 页 · '
                    f'{html.escape(m.upload_time[:10])} 上传</span></div>',
                    unsafe_allow_html=True)


def render_materials_bar(uid: int, page_key: str) -> list[int]:
    """资料条：显示已有资料 + 勾选这次要用哪几份 + 上传新的。返回选中的 material_id。"""
    c = get_container()
    mats = c.db.materials_of(uid)
    ids = [m.material_id for m in mats]
    total = sum(m.page_count for m in mats)
    shared = {
        "qa": "问答就用勾选的这几份",
        "cards": "卡片就从勾选的这几份里挑",
        "ddl": "截止日期从勾选的这几份里扫",
    }.get(page_key, "问答、卡片、待办用的都是这一批")

    seen = st.session_state.get("seen_mats")
    if "picked_mats" not in st.session_state:
        st.session_state.picked_mats = list(ids)
    else:
        cur = [i for i in st.session_state.picked_mats if i in ids]
        for i in ids:
            if seen is not None and i not in seen:
                cur.append(i)          # 刚传的新资料自动勾上
        st.session_state.picked_mats = list(dict.fromkeys(cur))
    st.session_state.seen_mats = ids

    left, right = st.columns([5.6, 1], vertical_alignment="center")
    with left:
        if mats:
            picked = st.session_state.picked_mats
            st.markdown(
                f'<div class="mat-line"><b>{len(mats)} 份资料</b>共 {total} 页 · '
                f'{"已选 " + str(len(picked)) + " 份，" if len(picked) != len(mats) else ""}'
                f'{html.escape(shared)}</div>',
                unsafe_allow_html=True)
        else:
            st.markdown(
                '<div class="mat-line"><b>还没有资料</b>'
                '传一份课件上来，提问、卡片、待办就都能用了</div>',
                unsafe_allow_html=True)
    with right:
        if st.button("上传资料", key=f"up_{page_key}", use_container_width=True):
            st.session_state.show_upload = not st.session_state.get("show_upload", False)
            st.rerun()

    picked: list[int] = []
    if mats:
        picked = st.multiselect(
            "选资料", ids, key="picked_mats", label_visibility="collapsed",
            format_func=lambda i: next((short_name(m.filename) for m in mats
                                        if m.material_id == i), str(i)),
            placeholder="选择这次要用哪几份资料",
        )

    if not mats or st.session_state.get("show_upload"):
        _upload_panel(uid)
    return picked


# ---------- 主页面 ----------
def page_home(uid: int):
    c = get_container()
    stats = c.db.stats(uid)
    todos = list_todos()
    mats = c.db.materials_of(uid)
    total_pages = sum(m.page_count for m in mats)

    st.markdown(
        '<div class="hero"><div class="hero-title">课程资料第二大脑</div>'
        '<div class="hero-sub">课件传上来就不用再翻。问它问题，它翻到原句给你；'
        '作业日期它替你记着；考前把考点做成卡片过一遍。</div>'
        '<span class="hero-badge">软件工程 · 本学期</span></div>',
        unsafe_allow_html=True,
    )

    features = [
        ("qa", "fi-indigo", "问", "课程问答",
         "课件里讲过什么，直接问，答完标出页码。", "去提问 →"),
        ("cards", "fi-amber", "卡", "复习卡片",
         "把考点做成问答卡片，正面提问、背面答案。", "去复习 →"),
        ("ddl", "fi-teal", "办", "待办助手",
         "作业和截止日期自动列出来，也能自己加。", "看待办 →"),
    ]
    cards_html = "".join(
        f'<a class="feature-card" href="{page_href(key)}" target="_self">'
        f'<div class="feature-icon {icon}">{sigil}</div>'
        f'<div class="feature-title">{title}</div>'
        f'<div class="feature-desc">{desc}</div>'
        f'<div class="feature-go">{go}</div></a>'
        for key, icon, sigil, title, desc, go in features
    )
    st.markdown(f'<div class="feature-grid">{cards_html}</div>', unsafe_allow_html=True)

    quick = [("parse", "解析预览", "按页翻看提取出的文字，DDL 自动标黄"),
             ("history", "历史问答", "回看你问过的所有问题")]
    if st.session_state.get("role") == "admin":
        quick.append(("admin_home", "后台管理", "用户 / 资料 / 问答 / 系统配置"))
    quick_html = "".join(
        f'<a class="feature-card" style="padding:15px 20px 13px;" href="{page_href(key)}" target="_self">'
        f'<div class="feature-title" style="font-size:14px;">{title}</div>'
        f'<div class="feature-desc" style="min-height:0;margin-top:4px;">{desc}</div></a>'
        for key, title, desc in quick)
    st.markdown(f'<div class="feature-grid" style="margin-top:14px;">{quick_html}</div>',
                unsafe_allow_html=True)

    st.write("")
    cols = st.columns(4)
    stat_cards = [
        ("indigo", f"{len(mats)} 份", "资料", f"共 {total_pages} 页"),
        ("teal", f"{len(todos)} 条", "待办", "按截止日期排好"),
        ("amber", f"{stats['qa']} 次", "提问", "每条都带页码"),
        ("rose", f"{stats['cards']} 张", "卡片", "按资料逐份整理"),
    ]
    for col, (kind, value, label, note) in zip(cols, stat_cards):
        with col:
            st.markdown(
                f'<div class="stat {kind}"><div class="stat-num">{value}</div>'
                f'<div class="stat-lbl">{label}</div>'
                f'<div class="stat-note">{html.escape(note)}</div></div>',
                unsafe_allow_html=True,
            )

    st.markdown('<div class="home-foot">资料只需要传一次，问答、卡片、待办用的都是同一份。'
                '想补充，任何页面右上角点「上传资料」。</div>', unsafe_allow_html=True)


# ---------- 课程问答 ----------
EXAMPLE_QUESTIONS = [
    "需求分析和系统设计有什么区别？",
    "黑盒测试和白盒测试怎么选？",
    "测试为什么要从需求阶段就开始？",
]


def _bubble_text(text: str) -> str:
    """气泡里的轻量 markdown：加粗、列表符号、换行，避免出现字面的星号。"""
    safe = html.escape(text)
    safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
    safe = re.sub(r"^\s*[-•*]\s+", "· ", safe, flags=re.M)
    return safe.replace("\n", "<br>")


def _prev_turn(msgs: list) -> tuple[str, str, list[str]]:
    """取当前对话的上一轮：最近一条有主题的上问、上一条回答、所有用过的来源。

    连续追问（先说「除了第一点还有吗」再说「还有吗」）时，上问本身没有主题词，
    所以往前找最近一条真正带主题的问题，并把对话里已引用的页累积起来。
    """
    prev_q, prev_a, prev_s = "", "", []
    for m in msgs:
        if m["role"] == "user":
            q = (m.get("content") or "").strip()
            if clean_core(q):
                prev_q = q
        else:
            ans = m.get("content", "")
            prev_a = (prev_a + "\n" + ans).strip() if prev_a else ans
            for src in m.get("sources", []):
                if src not in prev_s:
                    prev_s.append(src)
    return prev_q, prev_a, prev_s


def _append_chat(uid: int, question: str, material_ids: list[int] | None = None) -> None:
    # 追问（"除了第一点还有吗"）本身没有检索词；由问答用例结合上一轮改写，
    # 展示与落库仍是用户原话。
    msgs = _cur_msgs()
    prev_q, prev_a, prev_s = _prev_turn(msgs)
    with st.spinner("正在翻资料…"):
        result = get_container().qa.execute(
            uid, question, material_ids=material_ids,
            prev_question=prev_q, prev_answer=prev_a, prev_sources=prev_s or None,
        )
    msgs.append({"role": "user", "content": question})
    msgs.append({
        "role": "assistant", "content": result.answer, "sources": result.source_pages,
        "rewrite": result.rewrite_note,
    })


def _rail_panel(uid: int, c) -> None:
    """左侧对话栏：一条对话一个名字，当前那条高亮；不单列一份「之前问过的」。"""
    convs = _convs()
    active = _active_conv()
    history = recent_questions(uid)
    opened = [cv["msgs"][0]["content"] for cv in convs
              if cv["msgs"] and cv["msgs"][0]["role"] == "user"]
    rest = []
    for rec in history:
        q = rec.question.strip()
        if any(_similar_title(q, o) for o in opened):
            continue
        if any(_similar_title(q, r.question) for r in rest):
            continue
        rest.append(rec)
    has_any = any(cv["msgs"] for cv in convs) or bool(history)

    with st.container(border=True, height=560):
        st.markdown('<div class="rail-title">对话</div>', unsafe_allow_html=True)

        if st.button("＋ 新对话", use_container_width=True, key="new_chat"):
            new_conversation()
            st.rerun()

        for cv in convs[:8]:
            if not cv["msgs"]:
                if cv["id"] == active["id"]:
                    st.markdown('<div class="rail-now"><b>新对话</b>'
                                '<span>还没开始聊，在右边直接问就行</span></div>',
                                unsafe_allow_html=True)
                continue
            is_active = cv["id"] == active["id"]
            if st.button(_conv_title(cv), key=f"conv_{cv['id']}", use_container_width=True,
                         type="primary" if is_active else "secondary"):
                st.session_state.active_conv = cv["id"]
                st.rerun()

        if rest:
            st.markdown('<div class="rail-sep"></div>'
                        '<div class="rail-label">更早问过的</div>', unsafe_allow_html=True)
            for i, rec in enumerate(rest[:4]):
                q = rec.question.strip()
                label = q if len(q) <= 9 else q[:9] + "…"
                if st.button(label, key=f"hist_{i}", use_container_width=True, help=q):
                    open_history(rec)
                    st.rerun()

        if has_any:
            st.markdown('<div class="rail-sep"></div>', unsafe_allow_html=True)
            if st.button("清空对话记录", key="clear_qa", use_container_width=True):
                n = c.db.clear_qa(uid)
                st.session_state.convs = [{"id": 0, "msgs": []}]
                st.session_state.active_conv = 0
                st.session_state.conv_seq = 0
                st.toast(f"清掉了 {n} 条记录")
                st.rerun()


def _chat_panel(uid: int, mats, picked: list[int]) -> None:
    msgs = _cur_msgs()
    ready = bool(picked)
    with st.container(border=True, height=560):
        if not msgs:
            if not mats:
                scope = "先在上方传一份资料，我就能答了。"
            elif not ready:
                scope = "上面还没勾选资料。勾一份或几份，我就从里面找答案。"
            else:
                scope = f"我会翻你勾选的 {len(picked)} 份资料找答案，答完标上页码。"
            st.markdown(f'<div class="chat-empty"><div class="chat-empty-title">想问点什么？</div>'
                        f'<div class="chat-empty-sub">{html.escape(scope)}</div></div>',
                        unsafe_allow_html=True)
            _, mid, _ = st.columns([1, 2.7, 1])
            with mid:
                for q in EXAMPLE_QUESTIONS:
                    if st.button(q, key=f"ex_{abs(hash(q))}", use_container_width=True,
                                 disabled=not ready):
                        _append_chat(uid, q, picked)
                        st.rerun()

        for msg in msgs:
            if msg["role"] == "user":
                st.markdown(f'<div class="bubble-user">{_bubble_text(msg["content"])}</div>',
                            unsafe_allow_html=True)
            else:
                chips = "".join(f'<span class="source-chip">{html.escape(src)}</span>'
                                for src in msg.get("sources", []))
                note = (f'<div class="rewrite-note">{html.escape(msg["rewrite"])}</div>'
                        if msg.get("rewrite") else "")
                st.markdown(
                    f'<div class="bubble-ai">{_bubble_text(msg["content"])}'
                    + ("<br>" + note if note else "")
                    + ("<br>" if chips else "")
                    + chips
                    + "</div>",
                    unsafe_allow_html=True,
                )

    question = st.chat_input("就资料里的内容提问…", disabled=not ready)
    if question:
        _append_chat(uid, question, picked)
        st.rerun()


def page_qa(uid: int):
    c = get_container()
    mats = c.db.materials_of(uid)
    render_head("qa", "课程问答", "答案来自你上传的资料，标了页码；想看上下文可以对照原页。")
    picked = render_materials_bar(uid, "qa")

    rail, main = st.columns([1.16, 3.84], gap="large")
    with rail:
        _rail_panel(uid, c)
    with main:
        _chat_panel(uid, mats, picked)


# ---------- 复习卡片 ----------
MASTERY_SHORT = {"new": "未复习", "known": "已掌握", "unknown": "待巩固"}


def _quiz_begin(cards: list) -> None:
    """开一轮自测：把卡片 id 排成队列，答案先藏着。"""
    st.session_state.quiz_ids = [c_.card_id for c_ in cards]
    st.session_state.quiz_idx = 0
    st.session_state.quiz_reveal = False
    st.session_state.quiz_results = {}


def _quiz_clear() -> None:
    for key in ("quiz_ids", "quiz_idx", "quiz_reveal", "quiz_results"):
        st.session_state.pop(key, None)


def _render_quiz(uid: int, cards: list) -> None:
    """自测面板：正面问题 → 显示答案 → 会了 / 还不会 → 下一张；答完给小结。"""
    c = get_container()
    by_id = {c_.card_id: c_ for c_ in cards}
    ids = [i for i in (st.session_state.get("quiz_ids") or []) if i in by_id]
    if not ids:
        _quiz_clear()
        return
    st.session_state.quiz_ids = ids
    idx = int(st.session_state.get("quiz_idx", 0))
    results = st.session_state.setdefault("quiz_results", {})

    with st.container(border=True):
        if idx >= len(ids):
            known = sum(1 for v in results.values() if v == "known")
            unknown = sum(1 for v in results.values() if v == "unknown")
            st.markdown('<div class="panel-title">这一轮背完了</div>'
                        f'<div class="panel-sub">共 {len(ids)} 张：会了 {known} 张，'
                        f'还不会 {unknown} 张。不会的会留在「待巩固」里，可以单独再背。</div>',
                        unsafe_allow_html=True)
            st.write("")
            left, mid, right = st.columns(3)
            if left.button(f"重背不会的（{unknown}）", type="primary", key="quiz_again",
                           use_container_width=True, disabled=not unknown):
                _quiz_begin([by_id[i] for i in ids if results.get(i) == "unknown"])
                st.rerun()
            if mid.button("重新背这一批", key="quiz_restart", use_container_width=True):
                _quiz_begin(cards)
                st.rerun()
            if right.button("结束自测", key="quiz_end", use_container_width=True):
                _quiz_clear()
                st.rerun()
            return

        card = by_id[ids[idx]]
        st.markdown(
            f'<div class="quiz-progress">自测 · 第 {idx + 1} / {len(ids)} 张</div>'
            f'<div class="quiz-q">{html.escape(card.question)}</div>',
            unsafe_allow_html=True)

        if not st.session_state.get("quiz_reveal"):
            if st.button("显示答案", type="primary", key="quiz_show"):
                st.session_state.quiz_reveal = True
                st.rerun()
            st.caption("先在心里答一遍再翻面；翻面后按实际情况点「会了」或「还不会」。")
            return

        st.markdown(f'<div class="quiz-a">{html.escape(card.answer)}</div>',
                    unsafe_allow_html=True)
        src = f"出自第 {card.source_page} 页"
        if card.filename:
            src += f" · {short_name(card.filename)}"
        st.markdown(f'<span class="source-chip">{html.escape(src)}</span>',
                    unsafe_allow_html=True)
        st.write("")

        left, right, quit_ = st.columns(3)
        if left.button("会了", type="primary", key="quiz_known", use_container_width=True):
            c.db.set_card_mastery(uid, card.card_id, "known")
            results[card.card_id] = "known"
            st.session_state.quiz_idx = idx + 1
            st.session_state.quiz_reveal = False
            st.rerun()
        if right.button("还不会", key="quiz_unknown", use_container_width=True):
            c.db.set_card_mastery(uid, card.card_id, "unknown")
            results[card.card_id] = "unknown"
            st.session_state.quiz_idx = idx + 1
            st.session_state.quiz_reveal = False
            st.rerun()
        if quit_.button("退出自测", key="quiz_quit", use_container_width=True):
            _quiz_clear()
            st.rerun()


def page_cards(uid: int):
    c = get_container()
    mats = c.db.materials_of(uid)
    render_head("cards", "复习卡片",
                "把资料里的考点做成问答卡片；可以翻面自测，记得住的算掌握、记不住的再背一遍。")
    picked = render_materials_bar(uid, "cards")

    cards_all = c.db.cards_of(uid)
    counted = {}
    for card in cards_all:
        counted[card.material_id] = counted.get(card.material_id, 0) + 1
    todo_scope = [m for m in mats if m.material_id in picked]
    ready_note = []
    for m in todo_scope:
        ready_note.append(f"{short_name(m.filename)}"
                          + (f"（已整理 {counted[m.material_id]} 张）" if counted.get(m.material_id) else ""))
    if not mats:
        scope_note = "先上传资料，才能整理考点"
    elif not picked:
        scope_note = "上面还没勾选资料，先勾一份或几份"
    else:
        scope_note = "这次会看：" + "、".join(ready_note)

    with st.container(border=True):
        head_l, head_r = st.columns([3, 1], vertical_alignment="center")
        with head_l:
            st.markdown('<div class="card-title">开始整理</div>'
                        f'<div class="card-sub">{html.escape(scope_note)}</div>',
                        unsafe_allow_html=True)
        with head_r:
            generate = st.button("生成卡片", type="primary", use_container_width=True,
                                 disabled=not picked)
        if generate:
            with st.spinner("正在整理考点…"):
                result = c.cards.execute_all(uid, picked)
            total = len(c.db.cards_of(uid))
            if result.ok and result.added == 0:
                note = ("info", f"这几份之前都整理过了，没有重复生成，现有 {total} 张卡片。")
            elif result.ok:
                msg = f"新增 {result.added} 份资料的卡片，现在共 {total} 张"
                if result.skipped:
                    msg += f"；另外 {result.skipped} 份之前整理过，已跳过"
                note = ("success", msg)
            else:
                note = ("warning", result.error)
            st.session_state.cards_note = note
            st.rerun()          # 重新读库，新卡片当场就出来

        note = st.session_state.pop("cards_note", None)
        if note:
            getattr(st, note[0])(note[1])

    cards = [c_ for c_ in cards_all if not picked or c_.material_id in picked]
    if not cards:
        st.markdown('<div class="empty-box"><div class="empty-title">还没有整理过卡片</div>'
                    '<div class="empty-sub">点上面的「生成卡片」，我会把资料里的考点挑出来，'
                    '做成正面问题、背面答案的卡片。</div></div>', unsafe_allow_html=True)
        return

    # ---------- 掌握度统计 ----------
    s = mastery_stats(cards)
    cols = st.columns(4)
    stats = [
        (s["total"], "张卡片", "indigo", "当前勾选范围"),
        (s["known"], "已掌握", "teal", "自测时点过「会了」"),
        (s["unknown"], "待巩固", "amber", "点过「还不会」，可单独重背"),
        (s["new"], "未复习", "rose", "还没翻过面"),
    ]
    for col, (num, label, cls, note_txt) in zip(cols, stats):
        with col:
            st.markdown(f'<div class="stat {cls}"><div class="stat-num">{num}</div>'
                        f'<div class="stat-lbl">{label}</div>'
                        f'<div class="stat-note">{note_txt}</div></div>',
                        unsafe_allow_html=True)
    st.progress(s["rate"], text=f"掌握度 {s['rate']:.0%}（会 {s['known']} / {s['total']} 张）")

    # ---------- 自测入口 ----------
    unknown_cards = [c_ for c_ in cards if c_.mastery == "unknown"]
    quiz_running = bool(st.session_state.get("quiz_ids"))
    b1, b2, b3 = st.columns(3)
    with b1:
        if st.button("开始自测（全部）", type="primary", key="start_quiz_all",
                     use_container_width=True, disabled=quiz_running):
            _quiz_begin(cards)
            st.rerun()
    with b2:
        if st.button(f"只背还不会的（{len(unknown_cards)}）", key="start_quiz_unknown",
                     use_container_width=True, disabled=not unknown_cards or quiz_running):
            _quiz_begin(unknown_cards)
            st.rerun()
    with b3:
        if st.button("重置自测记录", key="reset_mastery", use_container_width=True):
            c.db.reset_mastery(uid, picked or None)
            _quiz_clear()
            st.rerun()

    # ---------- 导出当前卡片（Anki / CSV） ----------
    with st.container(border=True):
        e_l, e_r1, e_r2 = st.columns([2.2, 1.2, 1.2], vertical_alignment="center")
        with e_l:
            st.markdown('<div class="panel-title">导出卡片</div>'
                        f'<div class="panel-sub">范围为上面勾选的资料，共 {len(cards)} 张；'
                        'CSV 给 Excel，Anki 文件可直接导入背卡。</div>',
                        unsafe_allow_html=True)
        with e_r1:
            st.download_button("导出 CSV", cards_to_csv(cards),
                               file_name=f"flashcards_{date.today():%Y%m%d}.csv",
                               mime="text/csv", key="dl_cards_csv", use_container_width=True)
        with e_r2:
            st.download_button("导出 Anki", cards_to_anki(cards),
                               file_name=f"flashcards_anki_{date.today():%Y%m%d}.txt",
                               mime="text/plain", key="dl_cards_anki", use_container_width=True)

    # ---------- 自测面板 ----------
    if quiz_running:
        st.markdown('<div class="group-title">自测区<span> · 翻面看答案，再点「会了 / 还不会」</span></div>',
                    unsafe_allow_html=True)
        _render_quiz(uid, cards)

    # ---------- 全部卡片 ----------
    st.markdown('<div class="group-title">全部卡片<span> · 点开看答案与出处</span></div>',
                unsafe_allow_html=True)
    for m in mats:
        group = [card for card in cards if card.material_id == m.material_id]
        if not group:
            continue
        st.markdown(f'<div class="group-title">{html.escape(short_name(m.filename))}'
                    f'<span> · {len(group)} 张</span></div>', unsafe_allow_html=True)
        for card in group:
            with st.expander(card.question):
                st.write(card.answer)
                label = MASTERY_SHORT.get(card.mastery, "未复习")
                st.markdown(f'<span class="source-chip">出自第 {card.source_page} 页</span>'
                            f'<span class="mastery-chip mastery-{card.mastery}">{label}</span>',
                            unsafe_allow_html=True)


# ---------- 待办助手 ----------
def page_ddl(uid: int):
    c = get_container()
    mats = c.db.materials_of(uid)
    names = {m.material_id: short_name(m.filename) for m in mats}
    render_head("ddl", "待办助手", "资料里提到的截止日期会自动扫出来，确认后进清单；也能自己加。")
    picked = render_materials_bar(uid, "ddl")

    todos = list_todos()
    items = c.ddl.detect(uid, picked) if picked else []
    known = [(t["title"], t["deadline"]) for t in todos]
    pending = []
    for item in items:
        if (item.sentence, item.deadline) in known:
            continue
        if any(d == item.deadline and _similar_title(t, item.sentence) for t, d in known):
            continue
        if any(_similar_title(p.sentence, item.sentence) and p.deadline == item.deadline
               for p in pending):
            continue
        pending.append(item)

    with st.container(border=True):
        head_l, head_r = st.columns([3, 1], vertical_alignment="center")
        with head_l:
            st.markdown('<div class="card-title">资料里找到的截止日期</div>'
                        '<div class="card-sub">从勾选的资料里扫，已经在清单里的不会重复列</div>',
                        unsafe_allow_html=True)
        with head_r:
            if len(pending) > 1:
                if st.button("全部加入", type="primary", use_container_width=True):
                    added = skipped = 0
                    for it in pending:
                        if c.ddl.sync(it).message.startswith("已加入"):
                            added += 1
                        else:
                            skipped += 1
                    st.toast(f"加了 {added} 条" + (f"，{skipped} 条清单里已经有" if skipped else ""))
                    st.rerun()

        if not mats:
            st.caption("还没有资料。先上传课件，这里会自动列出里面的作业安排。")
        elif not picked:
            st.caption("上面还没勾选资料，勾一份或几份就会扫里面的安排。")
        elif not pending:
            st.caption("勾选的这几份资料里，能扫到的作业都已经在清单里了，没有重复加。")
        for i, item in enumerate(pending):
            row, act = st.columns([5.4, 1], vertical_alignment="center")
            with row:
                st.markdown(
                    f'<div class="todo-item"><div class="ti-title">{html.escape(item.sentence)}</div>'
                    f'<div class="ti-meta"><span class="ddl-chip">{_ddl_text(item.deadline)}</span>'
                    f'<span class="src-chip">{html.escape(names.get(item.material_id, "资料"))}'
                    f' · 第 {item.page_num} 页</span></div></div>',
                    unsafe_allow_html=True)
            with act:
                if st.button("加入", key=f"ddl_add_{i}", use_container_width=True):
                    st.toast(c.ddl.sync(item).message)
                    st.rerun()

    with st.container(border=True):
        head_l, head_r = st.columns([3, 1], vertical_alignment="center")
        with head_l:
            left = sum(1 for t in todos if not t["done"])
            st.markdown('<div class="card-title">我的待办</div>'
                        f'<div class="card-sub">还有 {left} 条没做完，按截止日期从近到远</div>',
                        unsafe_allow_html=True)
        with head_r:
            if st.button("＋ 添加", use_container_width=True, key="open_add_todo"):
                st.session_state.show_add_todo = not st.session_state.get("show_add_todo", False)
                st.rerun()

        if st.session_state.get("show_add_todo"):
            with st.form("add_todo_form", clear_on_submit=True):
                title = st.text_input("要做什么", placeholder="比如：把第 5 章的黑盒用例表补全")
                col_a, col_b = st.columns(2)
                deadline = col_a.date_input("截止日期", value=date.today() + timedelta(days=7))
                priority = col_b.selectbox("优先级", ["高", "中", "低"], index=1)
                sub_a, sub_b = st.columns(2)
                save = sub_a.form_submit_button("加入清单", type="primary", use_container_width=True)
                cancel = sub_b.form_submit_button("取消", use_container_width=True)
                if save:
                    if title.strip():
                        add_todo(title.strip(), deadline.strftime("%Y-%m-%d"), priority)
                        st.session_state.show_add_todo = False
                        st.rerun()
                    else:
                        st.warning("先写一下要做什么")
                if cancel:
                    st.session_state.show_add_todo = False
                    st.rerun()

        if not todos:
            st.caption("清单是空的。上面加一条，或上传带作业安排的资料。")
        for t in todos:
            done = bool(t["done"])
            row, box, dele = st.columns([7.2, 0.85, 0.45], vertical_alignment="center")
            with row:
                strike = "text-decoration:line-through;color:#9CA3AF;" if done else ""
                pri = "high" if t["priority"] == "高" else ("mid" if t["priority"] == "中" else "low")
                if t["source_material_id"]:
                    src = (f'<span class="src-chip">'
                           f'{html.escape(names.get(t["source_material_id"], "资料"))}'
                           f' · 第 {t["source_page"]} 页</span>')
                else:
                    src = ""
                st.markdown(
                    f'<div class="todo-item" style="{"opacity:.62;" if done else ""}">'
                    f'<div class="ti-title" style="{strike}">{html.escape(t["title"])}</div>'
                    f'<div class="ti-meta"><span class="ddl-chip">{_ddl_text(t["deadline"])}</span>'
                    f'<span class="pri {pri}">{html.escape(t["priority"])}</span>{src}</div></div>',
                    unsafe_allow_html=True)
            with box:
                checked = st.checkbox("完成", value=done, key=f"todo_done_{t['id']}")
                if checked != done:
                    set_done(t["id"], checked)
                    st.rerun()
            with dele:
                if st.button("×", key=f"todo_del_{t['id']}", help="删除这条"):
                    remove_todo(t["id"])
                    st.rerun()


# ---------- 解析预览（对应原型 P4） ----------
DATE_RE = re.compile(
    r"(\d{4}[-年]\d{1,2}[-月]\d{1,2}[日号]?(?:\s*\d{1,2}:\d{2})?|\d{1,2}\s*月\s*\d{1,2}\s*[日号]?)")


def page_parse(uid: int):
    c = get_container()
    mats = c.db.materials_of(uid)
    render_head("parse", "解析预览", "按页翻看资料提取出的文字；识别到截止日期的句子会标黄。")
    if not mats:
        st.markdown('<div class="empty-box"><div class="empty-title">还没有资料</div>'
                    '<div class="empty-sub">点右上角「上传资料」传一份课件，解析完就能在这逐页翻看。'
                    '</div></div>', unsafe_allow_html=True)
        return

    names = {m.material_id: short_name(m.filename) for m in mats}
    col_sel, col_go = st.columns([3.4, 2.6], vertical_alignment="center")
    with col_sel:
        pick = st.selectbox("选一份资料", [m.material_id for m in mats],
                            format_func=lambda i: names.get(i, str(i)),
                            label_visibility="collapsed")
    with col_go:
        st.markdown(f'<a class="inline-link" href="{page_href("qa")}" target="_self">去提问 →</a>'
                    '&nbsp;&nbsp;&nbsp;'
                    f'<a class="inline-link" href="{page_href("cards")}" target="_self">生成卡片 →</a>',
                    unsafe_allow_html=True)

    m = next(x for x in mats if x.material_id == pick)
    pages = c.db.pages_of(uid, pick)
    ddl_pages = sum(1 for p in pages if p.is_ddl)
    st.markdown(
        f'<div class="mat-line" style="margin:4px 0 14px;"><b>{html.escape(m.filename)}</b>'
        f'{m.page_count} 页 · {m.upload_time[:16]} 上传'
        + (f' · <span class="ddl-flag">{ddl_pages} 页含截止日期</span>' if ddl_pages else "")
        + "</div>", unsafe_allow_html=True)

    for p in pages:
        with st.container(border=True):
            flag = '<span class="ddl-flag">含 DDL</span>' if p.is_ddl else ""
            st.markdown(f'<span class="page-sep">—— 第 {p.page_num} 页 ——</span>{flag}',
                        unsafe_allow_html=True)
            text = html.escape(p.text)
            if p.is_ddl:
                text = DATE_RE.sub(r"<mark>\1</mark>", text)
            st.markdown(f'<div class="page-text">{text}</div>', unsafe_allow_html=True)


# ---------- 历史问答（对应原型 P8） ----------
def page_history(uid: int):
    c = get_container()
    render_head("history", "历史问答", "你问过的都在这，每条答案保留页码出处。")
    records = c.db.qa_history(uid)
    if not records:
        st.markdown('<div class="empty-box"><div class="empty-title">还没有问过问题</div>'
                    '<div class="empty-sub">到「课程问答」里问第一个问题，之后可以回这里翻看。'
                    f'<a class="inline-link" href="{page_href("qa")}" target="_self">去提问 →</a>'
                    '</div></div>', unsafe_allow_html=True)
        return
    h_l, h_r1, h_r2 = st.columns([3, 1.2, 1.2], vertical_alignment="center")
    with h_l:
        st.markdown(f'<div class="mat-line" style="margin-bottom:6px;"><b>{len(records)} 条记录</b>'
                    f'按时间从新到旧 · 导出范围就是下面这些</div>', unsafe_allow_html=True)
    with h_r1:
        st.download_button("导出 Markdown", qa_to_markdown(records, st.session_state.get("username", "")),
                           file_name=f"qa_history_{date.today():%Y%m%d}.md",
                           mime="text/markdown", key="dl_qa_md", use_container_width=True)
    with h_r2:
        st.download_button("导出 CSV", qa_to_csv(records),
                           file_name=f"qa_history_{date.today():%Y%m%d}.csv",
                           mime="text/csv", key="dl_qa_csv", use_container_width=True)
    st.write("")
    for r in records:
        missed = "资料里没提到这个" in r["answer"]
        badge = ('<span class="pri high">未命中·已拒答</span>' if missed else "")
        with st.expander(f'{r["question"][:40]}{"…" if len(r["question"]) > 40 else ""}'
                         f' · {str(r["created_at"])[:16]}'):
            if badge:
                st.markdown(badge, unsafe_allow_html=True)
            st.write(r["answer"])
            srcs = "".join(f'<span class="source-chip">{html.escape(s)}</span>'
                           for s in r["source_pages"])
            if srcs:
                st.markdown(srcs, unsafe_allow_html=True)
            st.caption(f"问答编号 QA-{r['qa_id']:04d}")


# ---------- 顶栏：当前用户 + 退出 ----------
def render_topbar() -> None:
    nick = html.escape(st.session_state.get("nickname") or
                       st.session_state.get("username") or "")
    badge = (' <span class="pri mid" style="font-size:10px;">管理员</span>'
             if st.session_state.get("role") == "admin" else "")
    left, right = st.columns([6.6, 1], vertical_alignment="center")
    with left:
        st.markdown(f'<div class="hint" style="text-align:left;">你好，{nick}{badge}</div>',
                    unsafe_allow_html=True)
    with right:
        if st.button("退出登录", key="logout", use_container_width=True):
            revoke_token(st.session_state.get("sid", ""))
            for key in ("uid", "username", "nickname", "role", "sid", "page", "convs",
                        "active_conv", "conv_seq", "_last_page"):
                st.session_state.pop(key, None)
            try:
                st.query_params.clear()
            except Exception:
                pass
            st.rerun()


def main():
    seed_demo_data()
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    c = get_container()

    # 登录门禁：没登录只渲染登录/注册页（原型 P1）。
    # 站内链接是整页跳转，会开新会话，所以登录态放网址令牌里，跳过来先恢复。
    uid = st.session_state.get("uid")
    if not uid:
        sid = st.query_params.get("sid", "")
        tok_uid = resolve_token(sid) if sid else None
        u = c.db.user_of(tok_uid) if tok_uid else None
        if u and u.status == "active":
            st.session_state.update(uid=u.user_id, username=u.username,
                                    nickname=u.nickname, role=u.role, sid=sid)
            uid = u.user_id
    u = c.db.user_of(uid) if uid else None
    if not uid or not u or u.status != "active":
        for key in ("uid", "username", "nickname", "role", "sid"):
            st.session_state.pop(key, None)
        render_auth(c)
        return

    ensure_uid()
    render_topbar()
    page_key = current_page_key()
    if st.session_state.get("_last_page") != page_key:
        st.session_state.show_upload = False
        st.session_state.show_add_todo = False
        # 离开卡片页就结束当前自测，回来不会接着上次那张
        for _k in ("quiz_ids", "quiz_idx", "quiz_reveal", "quiz_results"):
            st.session_state.pop(_k, None)
        st.session_state._last_page = page_key

    if page_key in ADMIN_KEYS:
        {"admin_home": page_admin_home, "admin_users": page_admin_users,
         "admin_materials": page_admin_materials, "admin_qa": page_admin_qa,
         "admin_settings": page_admin_settings}[page_key](c)
        return

    pages = {"home": page_home, "qa": page_qa, "cards": page_cards, "ddl": page_ddl,
             "parse": page_parse, "history": page_history}
    pages[page_key](uid)


if __name__ == "__main__":
    main()
