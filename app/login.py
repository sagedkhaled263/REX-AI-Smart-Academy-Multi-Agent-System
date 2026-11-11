"""The admin sign-in screen. One call guards a page:

    admin = login.require_login(on_back=...)     # shows the form and stops the page until someone signs in

Who may sign in is decided by src/auth (the CSV file). This file only draws the screen and remembers, in
st.session_state, that THIS browser tab has signed in. Closing the tab, or 60 minutes without activity, signs out."""
from __future__ import annotations

import time
from typing import Callable

import streamlit as st

from src.auth import ALLOWED_DOMAIN, AuthConfigError, AuthError, Authenticator

SESSION_KEY = "admin_auth"
SESSION_MINUTES = 60                     # idle time before the next click asks for the PIN again (our pick)

_HIDE_SIDEBAR = """<style>section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"]
{ display: none; }</style>"""


@st.cache_resource                       # ONE Authenticator for the whole server, so lockouts are shared by all tabs
def _authenticator() -> Authenticator:
    return Authenticator()


def current_admin() -> dict | None:
    """The signed-in admin of this tab, or None. Every call counts as activity (a sliding 60 minute window)."""
    info = st.session_state.get(SESSION_KEY)
    if not info:
        return None
    if time.time() - info["seen"] > SESSION_MINUTES * 60:
        st.session_state.pop(SESSION_KEY, None)
        return None
    info["seen"] = time.time()
    return info


def sign_out(on_done: Callable[[], None] | None = None) -> None:
    st.session_state.pop(SESSION_KEY, None)
    if on_done:
        on_done()


def require_login(on_back: Callable[[], None] | None = None) -> dict:
    """Return {'email', 'name', 'seen'} for the signed-in admin. Otherwise draw the sign-in form and stop the
    page. `on_back` is called by the Back button (before sign-in) and by Sign out (after)."""
    admin = current_admin()
    if admin:
        with st.sidebar:
            st.text(admin["name"])                       # plain text: Markdown would turn the email into a link
            st.text(admin["email"])
            st.button("Sign out", key="admin_signout", on_click=sign_out, args=(on_back,))
        return admin

    st.markdown(_HIDE_SIDEBAR, unsafe_allow_html=True)
    _, middle, _ = st.columns([1, 1.2, 1])
    with middle:
        if on_back:
            st.button("← Back", key="admin_login_back", on_click=on_back)
        st.subheader("Admin sign in")
        st.caption(f"Use your @{ALLOWED_DOMAIN} email and your PIN.")
        with st.form("admin_login"):
            email = st.text_input("Email", placeholder=f"name@{ALLOWED_DOMAIN}", max_chars=120)
            pin = st.text_input("PIN", type="password", max_chars=64)
            submitted = st.form_submit_button("Sign in", use_container_width=True)
        if submitted:
            try:
                found = _authenticator().login(email, pin)
            except AuthError as exc:
                st.error(str(exc))
            except AuthConfigError as exc:
                st.error("Admin sign-in is not set up yet.")
                st.caption(str(exc))
            else:
                st.session_state[SESSION_KEY] = {"email": found.email, "name": found.name, "seen": time.time()}
                st.rerun()
    st.stop()