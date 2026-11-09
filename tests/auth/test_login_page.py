"""The sign-in screen, driven the way a browser would: Streamlit's AppTest."""
import pytest
import streamlit as st
from streamlit.proto.TextInput_pb2 import TextInput
from streamlit.testing.v1 import AppTest

from src.auth import store
from src.auth.store import add_admin


def guarded_page():
    import streamlit as st

    from app import login

    st.session_state.setdefault("backed", 0)
    admin = login.require_login(on_back=lambda: st.session_state.update(backed=st.session_state.backed + 1))
    st.write(f"SECRET for {admin['name']}")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "ITERATIONS", 1000)
    path = tmp_path / "admins.csv"
    add_admin(path, "mona@andalusia.net", "Mona Ali", "482913")
    monkeypatch.setenv("ADMINS_CSV", str(path))
    st.cache_resource.clear()                       # the Authenticator (and its lockout counters) is cached per process
    yield path
    st.cache_resource.clear()


def new_app() -> AppTest:
    return AppTest.from_function(guarded_page, default_timeout=10).run()


def sign_in(at: AppTest, email: str, pin: str) -> AppTest:
    at.text_input[0].set_value(email)               # no .run() between filling a form and submitting it
    at.text_input[1].set_value(pin)
    at.button[-1].click()
    return at.run()


def texts(at):
    return " ".join(m.value for m in at.markdown) + " " + " ".join(e.value for e in at.error)


def test_nothing_behind_the_gate_is_shown_before_sign_in():
    at = new_app()
    assert not at.exception and "SECRET" not in texts(at)
    assert [t.label for t in at.text_input] == ["Email", "PIN"] and at.text_input[1].proto.type == TextInput.PASSWORD
    assert "@andalusia.net" in at.caption[0].value


def test_the_right_email_and_pin_open_the_page_and_show_who_is_signed_in():
    at = sign_in(new_app(), "mona@andalusia.net", "482913")
    assert not at.exception and "SECRET for Mona Ali" in texts(at)
    assert any("mona@andalusia.net" in m.value for m in at.sidebar.text)
    assert [b.label for b in at.sidebar.button] == ["Sign out"]


@pytest.mark.parametrize("email,pin,message", [("mona@andalusia.net", "000000", "Incorrect email or PIN."),
                                               ("ghost@andalusia.net", "482913", "Incorrect email or PIN."),
                                               ("mona@gmail.com", "482913", "Please use your @andalusia.net email address."),
                                               ("", "", "Please use your @andalusia.net email address.")])
def test_a_refused_login_shows_one_message_and_keeps_the_page_locked(email, pin, message):
    at = sign_in(new_app(), email, pin)
    assert [e.value for e in at.error] == [message] and "SECRET" not in texts(at)


def test_five_wrong_pins_lock_the_account_in_the_app():
    at = new_app()
    for _ in range(5):
        at = sign_in(at, "mona@andalusia.net", "000000")
    assert "Too many attempts" in at.error[0].value
    at = sign_in(at, "mona@andalusia.net", "482913")                 # the right PIN does not help while locked
    assert "Too many attempts" in at.error[0].value and "SECRET" not in texts(at)


def test_sign_out_locks_the_page_again_and_calls_the_back_callback():
    at = sign_in(new_app(), "mona@andalusia.net", "482913")
    at.sidebar.button[0].click().run()
    assert "SECRET" not in texts(at) and at.session_state["backed"] == 1 and "admin_auth" not in at.session_state


def test_the_back_button_on_the_form_calls_the_callback():
    at = new_app()
    next(b for b in at.button if b.label == "← Back").click().run()
    assert at.session_state["backed"] == 1 and "SECRET" not in texts(at)


def test_a_session_that_was_idle_too_long_must_sign_in_again():
    from app import login
    at = sign_in(new_app(), "mona@andalusia.net", "482913")
    at.session_state["admin_auth"]["seen"] -= login.SESSION_MINUTES * 60 + 5
    at.run()
    assert "SECRET" not in texts(at) and [t.label for t in at.text_input] == ["Email", "PIN"]


def test_a_missing_accounts_file_shows_a_setup_hint_not_a_crash(monkeypatch, tmp_path):
    monkeypatch.setenv("ADMINS_CSV", str(tmp_path / "nope.csv"))
    at = sign_in(new_app(), "mona@andalusia.net", "482913")
    assert not at.exception and at.error[0].value == "Admin sign-in is not set up yet."
    assert "python -m src.auth add" in at.caption[-1].value and "SECRET" not in texts(at)