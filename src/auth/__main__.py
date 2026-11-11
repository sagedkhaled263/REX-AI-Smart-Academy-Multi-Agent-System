"""Manage the admin accounts file from the terminal (run from the project root):

    python -m src.auth add you@andalusia.net "Your Name"    # asks for the PIN (hidden); also resets a PIN
    python -m src.auth list                                 # shows who can sign in (never the PINs)
"""
from __future__ import annotations

import getpass
import sys

from .store import AuthConfigError, add_admin, default_path, load_admins


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "add":
        email, name = argv[1], " ".join(argv[2:])
        pin = getpass.getpass("PIN (6 to 12 digits): ")
        if pin != getpass.getpass("Repeat the PIN: "):
            print("The two PINs are different. Nothing was saved.")
            return 1
        try:
            created = add_admin(None, email, name, pin)
        except ValueError as exc:
            print(f"Nothing was saved: {exc}")
            return 1
        print(f"{'Created' if created else 'Updated'} {email.strip().lower()} in {default_path()}")
        return 0
    if argv[:1] == ["list"]:
        try:
            admins = load_admins()
        except AuthConfigError as exc:
            print(exc)
            return 1
        for a in admins.values():
            print(f"{a.email:35} {a.name:25} {'active' if a.active else 'DISABLED'}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))