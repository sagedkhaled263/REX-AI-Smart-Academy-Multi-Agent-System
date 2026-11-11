"""Shared test helpers."""


def signed_in_admin_app(main_path: str, timeout: int = 60):
    """The real app shell with an admin already signed in (the sign-in screen itself is tested in tests/auth).
    Returns the AppTest before its first run."""
    import time

    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(main_path, default_timeout=timeout)
    at.session_state["admin_auth"] = {"email": "tester@andalusia.net", "name": "Tester", "seen": time.time()}
    return at