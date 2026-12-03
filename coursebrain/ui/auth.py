"""登录 / 注册页：对应原型 P1。

未登录时全站只渲染这一页。隐私声明未勾选时按钮置灰（验收 A7）。
账号演示：demo / demo123；管理员：admin / admin123（仅答辩演示用）。
"""
from __future__ import annotations

import secrets

import streamlit as st

from ..container import Container

# 登录令牌表:进程内存级,服务重启后用户重新登录即可
_TOKENS: dict[str, int] = {}


def issue_token(user_id: int) -> str:
    """登录成功后签发会话令牌。"""
    tok = secrets.token_hex(16)
    _TOKENS[tok] = user_id
    return tok


def resolve_token(tok: str) -> int | None:
    """整页跳转后凭网址里的令牌找回用户。"""
    return _TOKENS.get(tok) if tok else None


def revoke_token(tok: str) -> None:
    """退出登录时吊销令牌。"""
    _TOKENS.pop(tok, None)


def page_href(page: str) -> str:
    """生成带登录令牌的站内链接,跳转不丢登录态。"""
    sid = st.session_state.get("sid", "")
    return f"?page={page}" + (f"&sid={sid}" if sid else "")

AUTH_CSS = """
<style>
  .auth-wrap {max-width:980px;margin:6vh auto 0;}
  .auth-hero {background:linear-gradient(118deg,#312E81 0%,#4F46E5 55%,#6D6AF0 100%);
      color:#fff;padding:34px 36px;border-radius:22px;height:100%;
      box-shadow:0 14px 34px rgba(49,46,129,.20);}
  .auth-hero-title {font-size:26px;font-weight:800;letter-spacing:.3px;}
  .auth-hero-sub {font-size:13.5px;opacity:.93;margin-top:10px;line-height:1.85;}
  .auth-feat {margin-top:22px;}
  .auth-feat-item {background:rgba(255,255,255,.12);border-radius:12px;
      padding:12px 15px;margin-bottom:10px;font-size:13px;line-height:1.65;}
  .auth-feat-item b {display:block;font-size:13.5px;margin-bottom:2px;}
</style>
"""

FEATURES = [
    ("带页码溯源", "每个回答都标出「来源：课件第 X 页」，查不到就直说，不编。"),
    ("DDL 一键同步", "课件里的截止日期自动识别，确认后进待办清单。"),
    ("隐私优先", "上传前脱敏学号手机号，资料不会被用于模型训练。"),
]


def _do_login(c: Container, username: str, password: str) -> None:
    user = c.db.verify_user(username, password)
    if user:
        sid = issue_token(user.user_id)
        st.session_state.uid = user.user_id
        st.session_state.username = user.username
        st.session_state.nickname = user.nickname
        st.session_state.role = user.role
        st.session_state.sid = sid
        st.session_state.page = "home"
        st.query_params["sid"] = sid
        st.rerun()
    elif c.db.user_status(username) == "disabled":
        st.error("这个账号已被停用，找管理员开通。")
    else:
        st.error("用户名或密码不对，再试一次。")


def _do_register(c: Container, username: str, nickname: str, pw1: str, pw2: str) -> None:
    if pw1 != pw2:
        st.error("两次输入的密码不一样。")
        return
    ok, msg = c.db.register_user(username, pw1, nickname)
    if ok:
        st.success(msg + " 切到「登录」签个到。")
    else:
        st.error(msg)


def render_auth(c: Container) -> None:
    """渲染登录/注册页。登录成功后写入 session_state 并 rerun。"""
    st.markdown(AUTH_CSS, unsafe_allow_html=True)
    privacy_ver = c.db.get_config("privacy_version", "v1.0")

    st.markdown('<div class="auth-wrap">', unsafe_allow_html=True)
    left, right = st.columns([1.15, 1], gap="large")

    with left:
        feats = "".join(
            f'<div class="auth-feat-item"><b>{t}</b>{d}</div>' for t, d in FEATURES)
        st.markdown(
            f'<div class="auth-hero"><div class="auth-hero-title">TaskMate 课程资料第二大脑</div>'
            f'<div class="auth-hero-sub">从「提醒做」到「帮忙做」——把课件、教材、笔记喂进去，'
            f'自动标出考点、生成复习卡片、认出藏在课件里的 DDL。</div>'
            f'<div class="auth-feat">{feats}</div></div>',
            unsafe_allow_html=True)

    with right:
        with st.container(border=True):
            tab_login, tab_register = st.tabs(["登录", "注册"])

            with tab_login:
                username = st.text_input("用户名", key="login_user",
                                         placeholder="学号或注册时的用户名")
                password = st.text_input("密码", type="password", key="login_pw")
                consent = st.checkbox(
                    f"我已阅读并同意隐私声明（{privacy_ver}），本工具不会将我的资料用于模型训练",
                    key="login_consent")
                if not consent:
                    st.caption("先勾选隐私声明，登录按钮才会亮。")
                if st.button("登录", type="primary", use_container_width=True,
                             disabled=not consent, key="login_btn"):
                    if username.strip() and password:
                        _do_login(c, username, password)
                    else:
                        st.warning("用户名和密码都要填。")
                st.caption("演示账号：demo / demo123")

            with tab_register:
                r_user = st.text_input("用户名", key="reg_user",
                                       placeholder="3-20 位字母、数字或下划线")
                r_nick = st.text_input("昵称", key="reg_nick", placeholder="怎么称呼你")
                r_pw1 = st.text_input("密码", type="password", key="reg_pw1",
                                      placeholder="至少 6 位")
                r_pw2 = st.text_input("确认密码", type="password", key="reg_pw2")
                r_consent = st.checkbox(
                    f"我已阅读并同意隐私声明（{privacy_ver}），本工具不会将我的资料用于模型训练",
                    key="reg_consent")
                if st.button("注册", type="primary", use_container_width=True,
                             disabled=not r_consent, key="reg_btn"):
                    _do_register(c, r_user, r_nick, r_pw1, r_pw2)

    st.markdown('</div>', unsafe_allow_html=True)
