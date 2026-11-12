import csv

import pytest

from src.auth import store
from src.auth.store import (AuthConfigError, AuthError, Authenticator, add_admin, hash_pin, load_admins,
                            normalize_email, valid_email, verify_pin)


@pytest.fixture(autouse=True)
def _fast_hashing(monkeypatch):
    monkeypatch.setattr(store, "ITERATIONS", 1000)        # the real 600,000 would make every test take seconds


@pytest.fixture
def csv_path(tmp_path):
    path = tmp_path / "admins.csv"
    add_admin(path, "Mona@Andalusia.net", "Mona Ali", "482913")
    return path


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


# ---- the email rule
@pytest.mark.parametrize("email", ["mona@andalusia.net", "m.ali+x@andalusia.net", "a1@andalusia.net"])
def test_andalusia_addresses_are_accepted(email):
    assert valid_email(email)


@pytest.mark.parametrize("email", [
    "mona@andalusia.com", "mona@evilandalusia.net", "mona@andalusia.net.evil.com", "mona@mail.andalusia.net",
    "mona@gmail.com", "@andalusia.net", "mona", "", "a@b@andalusia.net", "mona @andalusia.net", "mona@andalusia.net\n"])
def test_everything_else_is_refused(email):
    assert not valid_email(email)


def test_emails_are_trimmed_and_lowercased():
    assert normalize_email("  Mona@Andalusia.NET ") == "mona@andalusia.net" and normalize_email(None) == ""


# ---- hashing
def test_the_pin_is_never_stored_and_each_hash_has_its_own_salt():
    a, b = hash_pin("482913"), hash_pin("482913")
    assert "482913" not in a and a != b
    assert verify_pin("482913", a) and verify_pin("482913", b)
    assert not verify_pin("482914", a) and not verify_pin("", a)


@pytest.mark.parametrize("junk", ["", "plain-text", "md5$1$aa$bb", "pbkdf2_sha256$x$zz$yy", "pbkdf2_sha256$1000$nothex$nothex"])
def test_a_damaged_hash_never_matches_and_never_crashes(junk):
    assert verify_pin("482913", junk) is False


# ---- the CSV
def test_add_admin_writes_a_row_with_a_hash_and_updates_instead_of_duplicating(csv_path):
    rows = list(csv.DictReader(csv_path.open()))
    assert [r["email"] for r in rows] == ["mona@andalusia.net"] and "482913" not in csv_path.read_text()
    assert add_admin(csv_path, "mona@andalusia.net", "Mona A.", "111222") is False        # updated, not created
    assert add_admin(csv_path, "omar@andalusia.net", "", "333444") is True
    admins = load_admins(csv_path)
    assert set(admins) == {"mona@andalusia.net", "omar@andalusia.net"} and admins["mona@andalusia.net"].name == "Mona A."
    assert admins["omar@andalusia.net"].name == "omar" and verify_pin("111222", admins["mona@andalusia.net"].pin_hash)


@pytest.mark.parametrize("email,pin", [("mona@gmail.com", "482913"), ("mona@andalusia.net", "1234"),
                                       ("mona@andalusia.net", "abcdef"), ("mona@andalusia.net", "1" * 13),
                                       ("mona@andalusia.net", "١٢٣٤٥٦")])
def test_add_admin_refuses_bad_emails_and_weak_pins(tmp_path, email, pin):
    with pytest.raises(ValueError):
        add_admin(tmp_path / "a.csv", email, "X", pin)
    assert not (tmp_path / "a.csv").exists()


def test_load_ignores_rows_outside_the_domain_and_honours_the_active_column(tmp_path):
    path = tmp_path / "a.csv"
    h = hash_pin("482913")
    path.write_text(f"email,name,pin_hash,active\nok@andalusia.net,Ok,{h},yes\nout@gmail.com,Out,{h},yes\n"
                    f"off@andalusia.net,Off,{h},no\nblank@andalusia.net,Blank,{h},\nnohash@andalusia.net,N,,yes\n",
                    encoding="utf-8-sig")                                     # Excel-style BOM
    admins = load_admins(path)
    assert set(admins) == {"ok@andalusia.net", "off@andalusia.net", "blank@andalusia.net"}
    assert admins["ok@andalusia.net"].active and admins["blank@andalusia.net"].active and not admins["off@andalusia.net"].active


def test_a_missing_or_wrong_file_is_a_config_error_with_a_hint(tmp_path):
    with pytest.raises(AuthConfigError, match="python -m src.auth add"):
        load_admins(tmp_path / "nope.csv")
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(AuthConfigError, match="columns"):
        load_admins(bad)


# ---- logging in
def test_the_right_email_and_pin_sign_in_whatever_the_email_capitalisation(csv_path):
    auth = Authenticator(csv_path)
    admin = auth.login("  MONA@andalusia.NET ", "482913")
    assert admin.email == "mona@andalusia.net" and admin.name == "Mona Ali"


def disable(path, email):
    rows = list(csv.DictReader(path.open()))
    for row in rows:
        if row["email"] == email:
            row["active"] = "no"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=store.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def test_a_wrong_pin_an_unknown_email_and_a_disabled_account_get_the_same_message(csv_path):
    add_admin(csv_path, "off@andalusia.net", "Off", "555666")
    disable(csv_path, "off@andalusia.net")
    messages = set()
    for email, pin in [("mona@andalusia.net", "000000"), ("ghost@andalusia.net", "482913"), ("off@andalusia.net", "555666")]:
        with pytest.raises(AuthError) as exc:                       # the disabled account's PIN is even correct
            Authenticator(csv_path).login(email, pin)
        messages.add(str(exc.value))
    assert messages == {store.INVALID}


def test_a_foreign_email_is_refused_before_the_file_is_even_read(tmp_path):
    with pytest.raises(AuthError, match="@andalusia.net"):
        Authenticator(tmp_path / "missing.csv").login("someone@gmail.com", "482913")     # no AuthConfigError


def test_an_empty_or_huge_pin_is_refused(csv_path):
    for pin in ("", "9" * 500):
        with pytest.raises(AuthError, match="Incorrect"):
            Authenticator(csv_path).login("mona@andalusia.net", pin)


def test_five_wrong_pins_lock_the_account_even_for_the_right_pin_then_it_unlocks(csv_path):
    clock = Clock()
    auth = Authenticator(csv_path, max_attempts=5, lock_seconds=300, clock=clock)
    for _ in range(4):
        with pytest.raises(AuthError, match="Incorrect"):
            auth.login("mona@andalusia.net", "000000")
    with pytest.raises(AuthError, match="Too many attempts. Try again in 5 minutes"):       # the 5th wrong try locks
        auth.login("mona@andalusia.net", "000000")
    with pytest.raises(AuthError, match="Too many attempts"):
        auth.login("mona@andalusia.net", "482913")                   # the right PIN is refused while locked
    clock.now += 240
    with pytest.raises(AuthError, match="Try again in 1 minute\\."):
        auth.login("mona@andalusia.net", "482913")
    clock.now += 61
    assert auth.login("mona@andalusia.net", "482913").email == "mona@andalusia.net"


def test_a_successful_login_resets_the_counter_and_other_accounts_are_not_locked(csv_path):
    add_admin(csv_path, "omar@andalusia.net", "Omar", "333444")
    auth = Authenticator(csv_path, max_attempts=3, clock=Clock())
    for _ in range(2):
        with pytest.raises(AuthError):
            auth.login("mona@andalusia.net", "000000")
    auth.login("mona@andalusia.net", "482913")                          # resets
    for _ in range(2):
        with pytest.raises(AuthError, match="Incorrect"):               # two more wrong tries do not lock (not 3 in a row)
            auth.login("mona@andalusia.net", "000000")
    for _ in range(3):
        with pytest.raises(AuthError):
            auth.login("ghost@andalusia.net", "000000")                 # unknown emails are counted too, silently
    assert auth.login("omar@andalusia.net", "333444").name == "Omar"


def test_editing_the_csv_takes_effect_without_a_restart(csv_path):
    auth = Authenticator(csv_path)
    with pytest.raises(AuthError):
        auth.login("omar@andalusia.net", "333444")
    add_admin(csv_path, "omar@andalusia.net", "Omar", "333444")
    assert auth.login("omar@andalusia.net", "333444").name == "Omar"


def test_the_failure_table_cannot_grow_without_limit(csv_path, monkeypatch):
    monkeypatch.setattr(store, "MAX_TRACKED", 10)
    auth = Authenticator(csv_path)
    for i in range(30):
        with pytest.raises(AuthError):
            auth.login(f"user{i}@andalusia.net", "000000")
    assert len(auth._failures) <= 10