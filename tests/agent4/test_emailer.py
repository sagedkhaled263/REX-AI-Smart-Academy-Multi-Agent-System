import pytest

from src.agent4 import config, emailer


def test_parse_recipients():
    assert emailer.parse_recipients("a@b.com, c@d.org;\n a@b.com") == ["a@b.com", "c@d.org"]
    for bad in ("", "not-an-email", "a@b", "a@b.com\nBcc: x@y.com extra", "x@y.com, <z@y.com>"):
        with pytest.raises(ValueError):
            emailer.parse_recipients(bad)
    with pytest.raises(ValueError, match="At most"):
        emailer.parse_recipients(",".join(f"u{i}@x.com" for i in range(config.MAX_EMAIL_RECIPIENTS + 1)))


def test_send_pdf_builds_a_message_with_attachment(tmp_path, monkeypatch):
    for k, v in {"SMTP_HOST": "smtp.test", "SMTP_PORT": "2525", "SMTP_USER": "me@x.com", "SMTP_PASSWORD": "pw"}.items():
        monkeypatch.setenv(k, v)
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4 hello")
    log = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            log["conn"] = (host, port)

        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): log["tls"] = True
        def login(self, u, p): log["login"] = (u, p)
        def send_message(self, msg): log["msg"] = msg

    emailer.send_pdf(["a@b.com"], "Title\nBcc: evil@x.com", "Hi", str(pdf), smtp_factory=FakeSMTP)
    msg = log["msg"]
    assert log["conn"] == ("smtp.test", 2525) and log["tls"] and log["login"] == ("me@x.com", "pw")
    assert "\n" not in msg["Subject"] and msg["Bcc"] is None and msg["To"] == "a@b.com"
    assert [p.get_filename() for p in msg.iter_attachments()] == ["doc.pdf"]


def test_missing_smtp_settings_give_a_clear_error(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    with pytest.raises(RuntimeError, match="SMTP_HOST is not set"):
        emailer.send_pdf(["a@b.com"], "s", "b", "x.pdf")
        
        
def test_starttls_can_be_switched_off_for_a_local_test_server(tmp_path, monkeypatch):
    for k, v in {"SMTP_HOST": "localhost", "SMTP_PORT": "1025", "SMTP_FROM": "me@x.com", "SMTP_STARTTLS": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SMTP_USER", raising=False)
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4 hello")
    log = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): log["tls"] = True
        def login(self, u, p): log["login"] = True
        def send_message(self, msg): log["sent"] = True

    emailer.send_pdf(["a@b.com"], "s", "b", str(pdf), smtp_factory=FakeSMTP)
    assert log == {"sent": True}
