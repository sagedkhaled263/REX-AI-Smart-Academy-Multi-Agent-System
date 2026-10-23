"""Optional distribution of an APPROVED document by email. Nothing is sent unless someone clicks send."""
from __future__ import annotations

import re
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Callable

from . import config

_EMAIL = re.compile(r"^[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[^@\s,;<>\"']+$")


def parse_recipients(text: str) -> list[str]:
    """Split on commas, semicolons and new lines; reject anything that is not a plain address."""
    found: list[str] = []
    for raw in re.split(r"[,;\n]", text or ""):
        addr = raw.strip()
        if not addr:
            continue
        if not _EMAIL.match(addr):
            raise ValueError(f"'{addr}' is not a valid email address.")
        if addr.lower() not in (a.lower() for a in found):
            found.append(addr)
    if not found:
        raise ValueError("Enter at least one email address.")
    if len(found) > config.MAX_EMAIL_RECIPIENTS:
        raise ValueError(f"At most {config.MAX_EMAIL_RECIPIENTS} recipients are allowed.")
    return found


def send_pdf(recipients: list[str], subject: str, body: str, pdf_path: str,
             smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP) -> None:
    host = config.require_env("SMTP_HOST")
    port = int(config.os.environ.get("SMTP_PORT", "587"))
    user = config.os.environ.get("SMTP_USER", "")
    password = config.os.environ.get("SMTP_PASSWORD", "")
    sender = config.os.environ.get("SMTP_FROM") or user
    if not sender:
        raise RuntimeError("SMTP_FROM (or SMTP_USER) is not set. Add it to .env.")
    msg = EmailMessage()
    msg["From"], msg["To"] = sender, ", ".join(recipients)
    msg["Subject"] = " ".join(subject.split())[:150]            # one line: no header injection
    msg.set_content(body)
    path = Path(pdf_path)
    msg.add_attachment(path.read_bytes(), maintype="application", subtype="pdf", filename=path.name)
    with smtp_factory(host, port, timeout=30) as smtp:
        if config.os.environ.get("SMTP_STARTTLS", "1") != "0":   # "0" only for a local test server
            smtp.starttls()
        if user:
            smtp.login(user, password)
        smtp.send_message(msg)
