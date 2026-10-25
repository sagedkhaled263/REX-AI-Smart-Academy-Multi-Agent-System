from src.agent2 import config, notify
from tests.agent2.helpers_agent2 import hit, raw, run_pipeline

# ---- notify ----
def test_email_not_configured_and_failure_are_reported_not_raised(monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    report, _ = run_pipeline([hit(1)], [raw()])
    assert report.email.startswith("not configured")

    def broken(msg):
        raise OSError("smtp down")
    report, _ = run_pipeline([hit(1)], [raw()], send=broken)
    assert report.email == "failed: smtp down" and len(report.new) == 1


def test_email_body_puts_egypt_first():
    report, _ = run_pipeline([hit(1), hit(2)], [raw(title="S", country="Saudi Arabia"), raw(title="E")])
    body = notify.build_message(report.new).get_content()
    assert body.index("EGYPT") < body.index("SAUDI ARABIA")

