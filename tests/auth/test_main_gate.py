"""The real app shell: the Admin portal is behind the login, the User chat is not."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.auth import store
from src.auth.store import add_admin

MAIN = str(Path(__file__).resolve().parents[2] / "app" / "main.py")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "ITERATIONS", 1000)
    path = tmp_path / "admins.csv"
    add_admin(path, "mona@andalusia.net", "Mona Ali", "482913")
    monkeypatch.setenv("ADMINS_CSV", str(path))
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def labels(at):
    return [b.label for b in at.button]


def test_the_user_view_needs_no_login():
    at = AppTest.from_file(MAIN, default_timeout=15).run()
    assert not at.exception and "User" in labels(at) and "Admin" in labels(at)
    next(b for b in at.button if b.label == "User").click().run()
    assert not at.exception
    assert "Admin sign in" not in [s.value for s in at.subheader]      # nobody is asked for a PIN here


def test_the_admin_portal_is_locked_until_sign_in():
    at = AppTest.from_file(MAIN, default_timeout=15).run()
    next(b for b in at.button if b.label == "Admin").click().run()
    assert not at.exception and [t.label for t in at.text_input] == ["Email", "PIN"]
    assert not at.sidebar.radio                                            # no agent list behind the gate                          # no agents, no chat bar behind the gate


def test_signing_in_opens_the_portal_and_signing_out_returns_to_the_landing_page():
    at = AppTest.from_file(MAIN, default_timeout=15).run()
    next(b for b in at.button if b.label == "Admin").click().run()
    at.text_input[0].set_value("mona@andalusia.net")
    at.text_input[1].set_value("482913")
    at.button[-1].click().run()
    assert not at.exception and at.sidebar.radio[0].options[:2] == ["REX Assistant", "Tender Research"]
    assert any("Mona Ali" in m.value for m in at.sidebar.text)
    next(b for b in at.sidebar.button if b.label == "Sign out").click().run()
    assert not at.exception and "Admin" in labels(at) and not at.sidebar.radio
    next(b for b in at.button if b.label == "Admin").click().run()             # signed out for real: the form is back
    assert [t.label for t in at.text_input] == ["Email", "PIN"]