"""Admin accounts kept in a CSV file (our small database), and the code that checks a login against it.

CSV columns:  email,name,pin_hash,active
  - The PIN itself is NEVER stored. pin_hash looks like  pbkdf2_sha256$<iterations>$<salt hex>$<hash hex>
    and is made by `python -m src.auth add ...` (see __main__.py).
  - active: blank or yes = can sign in; no / 0 / false = disabled.

Rules a login must pass (all of them, in code):
  1. The email is well formed and ends in exactly  @andalusia.net  (no subdomains, no look-alikes).
  2. The email is in the CSV, the row is active, and the PIN matches the stored hash.
  3. The account is not temporarily locked after too many wrong attempts.

Nothing here knows about Streamlit, so it is easy to test. app/login.py is the screen."""
from __future__ import annotations

import csv
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ALLOWED_DOMAIN = "andalusia.net"
ITERATIONS = 600_000            # PBKDF2-SHA256 work factor. OWASP's 2023 guidance for this hash; ~0.3 s per check.
PIN_MIN_LEN, PIN_MAX_LEN = 6, 12   # when CREATING a PIN (our pick: 4 digits is only 10,000 guesses)
LOGIN_FIELD_MAX = 64            # refuse absurdly long input before hashing it
MAX_ATTEMPTS, LOCK_SECONDS = 5, 300   # 5 wrong tries lock that email for 5 minutes (our pick)
MAX_TRACKED = 5000              # bound the memory used by the failure counters
COLUMNS = ["email", "name", "pin_hash", "active"]

_EMAIL = re.compile(rf"[a-z0-9][a-z0-9._%+-]*@{re.escape(ALLOWED_DOMAIN)}")
_OFF = {"no", "n", "0", "false", "off", "disabled"}

BAD_EMAIL = f"Please use your @{ALLOWED_DOMAIN} email address."
INVALID = "Incorrect email or PIN."          # the same words for "no such user", "wrong PIN" and "disabled"


class AuthError(Exception):
    """A login was refused. The message is safe to show to the user."""


class AuthConfigError(Exception):
    """The accounts file is missing or unreadable (an administrator problem, not a user mistake)."""


@dataclass(frozen=True)
class Admin:
    email: str
    name: str
    pin_hash: str
    active: bool = True


def default_path() -> Path:
    """data/admins.csv at the project root, or the file named by the ADMINS_CSV environment variable."""
    return Path(os.environ.get("ADMINS_CSV") or Path(__file__).resolve().parents[2] / "data" / "admins.csv")


# ------------------------------------------------------------------ email and PIN hashing
def normalize_email(raw: str) -> str:
    return (raw or "").strip().lower()


def valid_email(email: str) -> bool:
    return bool(_EMAIL.fullmatch(email))


def hash_pin(pin: str, iterations: int | None = None) -> str:
    """Salted PBKDF2. The salt is random per account, so two admins with the same PIN get different hashes."""
    n = iterations or ITERATIONS
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, n)
    return f"pbkdf2_sha256${n}${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        scheme, n, salt, digest = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), int(n))
        return hmac.compare_digest(candidate, bytes.fromhex(digest))       # constant-time comparison
    except (ValueError, TypeError):
        return False


_dummy: str | None = None


def _dummy_hash() -> str:
    """Checked when the email is unknown, so 'no such user' takes as long as 'wrong PIN' (no timing leak)."""
    global _dummy
    if _dummy is None or int(_dummy.split("$")[1]) != ITERATIONS:
        _dummy = hash_pin(secrets.token_hex(8))
    return _dummy


# ------------------------------------------------------------------ the CSV
def load_admins(path: Path | str | None = None) -> dict[str, Admin]:
    """email -> Admin. Rows whose email is not an @andalusia.net address are ignored."""
    path = Path(path) if path else default_path()
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:      # utf-8-sig: Excel adds a BOM
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not {"email", "pin_hash"} <= {f.strip().lower() for f in reader.fieldnames}:
                raise AuthConfigError(f"{path.name} must have the columns: {', '.join(COLUMNS)}")
            admins: dict[str, Admin] = {}
            for row in reader:
                row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                email = normalize_email(row.get("email", ""))
                if valid_email(email) and row.get("pin_hash"):
                    admins[email] = Admin(email, row.get("name") or email.split("@")[0], row["pin_hash"],
                                          row.get("active", "").lower() not in _OFF)
            return admins
    except FileNotFoundError:
        raise AuthConfigError(f"No accounts file at {path}. Create the first admin with: "
                              'python -m src.auth add you@andalusia.net "Your Name"') from None
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        raise AuthConfigError(f"Could not read {path.name}: {exc}") from exc


def add_admin(path: Path | str | None, email: str, name: str, pin: str) -> bool:
    """Create the account, or change its name and PIN if it exists. Returns True when it was created."""
    path = Path(path) if path else default_path()
    email = normalize_email(email)
    if not valid_email(email):
        raise ValueError(BAD_EMAIL)
    if not (pin.isascii() and pin.isdigit() and PIN_MIN_LEN <= len(pin) <= PIN_MAX_LEN):
        raise ValueError(f"The PIN must be {PIN_MIN_LEN} to {PIN_MAX_LEN} digits.")
    rows: list[dict] = []
    if path.exists():
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows = [{c: (r.get(c) or "") for c in COLUMNS} for r in csv.DictReader(handle)]
    new = {"email": email, "name": name.strip() or email.split("@")[0], "pin_hash": hash_pin(pin), "active": "yes"}
    created = True
    for i, row in enumerate(rows):
        if normalize_email(row["email"]) == email:
            rows[i], created = {**row, **{k: new[k] for k in ("name", "pin_hash")}, "active": "yes"}, False
            break
    else:
        rows.append(new)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    try:
        os.chmod(tmp, 0o600)                       # only the owner can read the hashes (ignored where unsupported)
    except OSError:
        pass
    os.replace(tmp, path)                          # swap in one step, so a crash never leaves a half-written file
    return created


# ------------------------------------------------------------------ the login check
class Authenticator:
    """One instance is shared by every browser session of the app, so the lockout counters are shared too.
    They live in memory: restarting the server clears them (fine for this project; a real deployment would
    put them in a database)."""

    def __init__(self, path: Path | str | None = None, max_attempts: int = MAX_ATTEMPTS,
                 lock_seconds: int = LOCK_SECONDS, clock: Callable[[], float] = time.monotonic):
        self._path, self._max, self._lock_for, self._clock = path, max_attempts, lock_seconds, clock
        self._failures: dict[str, list] = {}       # email -> [wrong attempts, locked until]
        self._mutex = threading.Lock()             # Streamlit serves each session in its own thread

    def login(self, email: str, pin: str) -> Admin:
        """Return the Admin, or raise AuthError (shown to the user) / AuthConfigError (for the administrator)."""
        email = normalize_email(email)
        if not valid_email(email):
            raise AuthError(BAD_EMAIL)
        if not pin or len(pin) > LOGIN_FIELD_MAX:
            raise AuthError(INVALID)
        now = self._clock()
        with self._mutex:
            entry = self._failures.get(email)
            if entry and entry[1] > now:
                raise AuthError(self._locked_message(entry[1] - now))
            if entry and entry[1]:                 # the lock has run out: start counting from zero
                self._failures.pop(email)
        admin = load_admins(self._path).get(email)
        usable = admin is not None and admin.active
        matches = verify_pin(pin, admin.pin_hash if usable else _dummy_hash())
        with self._mutex:
            if usable and matches:
                self._failures.pop(email, None)
                return admin
            if email not in self._failures and len(self._failures) >= MAX_TRACKED:
                del self._failures[next(iter(self._failures))]          # drop the oldest entry
            entry = self._failures.setdefault(email, [0, 0.0])
            entry[0] += 1
            if entry[0] >= self._max:
                entry[0], entry[1] = 0, now + self._lock_for
                raise AuthError(self._locked_message(self._lock_for))
        raise AuthError(INVALID)

    @staticmethod
    def _locked_message(seconds: float) -> str:
        minutes = max(1, -(-int(seconds) // 60))                         # round up
        return f"Too many attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}."