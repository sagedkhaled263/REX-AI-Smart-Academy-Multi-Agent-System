"""Email alerts. In-app alerts come from TenderStore.pending_alerts(); this adds the email."""
from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Callable

from . import config
from .schemas import Tender

SendFn = Callable[[EmailMessage], None]


def build_message(tenders: list[Tender]) -> EmailMessage:
    egypt = [t for t in tenders if t.country == config.FLAG_IMMEDIATELY]
    other = [t for t in tenders if t.country != config.FLAG_IMMEDIATELY]

    def block(t: Tender) -> str:
        deadline = t.deadline.isoformat() if t.deadline else "not stated"
        return (f"- {t.title}\n  Issuer: {t.organization} ({t.country})\n  Deadline: {deadline}\n"
                f"  Category: {t.category}\n  Academy may qualify: {t.qualification}\n"
                f"  {t.summary}\n  Link: {t.submission_url}\n")

    body = ""
    if egypt:
        body += "EGYPT - FLAGGED FOR IMMEDIATE REVIEW\n\n" + "\n".join(block(t) for t in egypt) + "\n"
    if other:
        body += "SAUDI ARABIA - ADDED TO THE MONITORED PIPELINE\n\n" + "\n".join(block(t) for t in other)
    msg = EmailMessage()
    prefix = "[URGENT] " if egypt else ""
    msg["Subject"] = f"{prefix}REX: {len(tenders)} new educational tender(s) found"
    msg["From"] = config.ALERT_EMAIL_FROM
    msg["To"] = ", ".join(config.ALERT_EMAIL_TO)
    msg.set_content(body)
    return msg


def smtp_send(msg: EmailMessage) -> None:
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
        s.starttls()
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)


def email_configured() -> bool:
    return bool(config.SMTP_HOST and config.ALERT_EMAIL_TO and config.ALERT_EMAIL_FROM)


def notify(tenders: list[Tender], send: SendFn | None = None) -> str:
    """Returns a short status string for the run report. Never raises: a mail failure must not lose the run."""
    if not tenders:
        return "no new tenders"
    if send is None and not email_configured():
        return "not configured (set SMTP_HOST, ALERT_EMAIL_TO, ALERT_EMAIL_FROM)"
    try:
        (send or smtp_send)(build_message(tenders))
        return f"sent to {', '.join(config.ALERT_EMAIL_TO)}"
    except Exception as exc:
        return f"failed: {exc}"
