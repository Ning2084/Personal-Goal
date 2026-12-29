from email.utils import parseaddr

from goalos.services import mailer
from goalos.services.mailer import _notify_address, mail_enabled_for


def test_smtp_uses_project_name(monkeypatch):
    captured: dict = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=20):
            captured["host"] = host
            captured["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def login(self, user, password):
            captured["user"] = user
            assert password == "auth-code"

        def send_message(self, message):
            captured["from"] = message["From"]
            captured["to"] = message["To"]
            captured["subject"] = message["Subject"]
            captured["message"] = message

    monkeypatch.setattr(mailer.settings, "smtp_host", "smtp.qq.com")
    monkeypatch.setattr(mailer.settings, "smtp_port", 465)
    monkeypatch.setattr(mailer.settings, "smtp_ssl", True)
    monkeypatch.setattr(mailer.settings, "smtp_user", "sender@qq.com")
    monkeypatch.setattr(mailer.settings, "smtp_password", "auth-code")
    monkeypatch.setattr(mailer.settings, "smtp_from_name", "GoalOS")
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)

    mailer._send_smtp(to="reader@qq.com", subject="出行提醒", text="明天有雨")
    name, address = parseaddr(captured["from"])
    assert captured["host"] == "smtp.qq.com"
    assert captured["port"] == 465
    assert captured["user"] == "sender@qq.com"
    assert name == "GoalOS"
    assert address == "sender@qq.com"
    assert captured["to"] == "reader@qq.com"
    assert captured["subject"] == "出行提醒"
    html_part = captured["message"].get_body(preferencelist=("html",))
    assert html_part is not None
    assert "明天有雨" in html_part.get_content()
    assert "#F4F1EA" in html_part.get_content()
    mailer._send_smtp(
        to="reader@qq.com",
        subject="周期报道",
        text="一、上周对比\n\n上周采取收购。这周继续采取收购。\n\n二、事件列表\n\n1. 收购",
    )
    plain = captured["message"].get_body(preferencelist=("plain",)).get_content()
    html = captured["message"].get_body(preferencelist=("html",)).get_content()
    assert "一、上周对比\n上周采取收购" in plain
    assert "二、事件列表\n1. 收购" in plain
    assert "上周对比" in html
    assert "background:#F4F1EA" in html
    assert "font-weight:600" in html
    assert "width:100%" in html
    assert "max-width:680px" not in html


def test_mail_defaults_to_inbox_and_qq(monkeypatch):
    monkeypatch.setattr(mailer.settings, "smtp_user", "sender@qq.com")
    monkeypatch.setattr(mailer.settings, "smtp_password", "auth-code")
    assert mail_enabled_for({}) is True
    assert mail_enabled_for({"mail_enabled": False}) is False

    class User:
        email = "login@qq.com"
        preferences = {}

    class Goal:
        life_config = {"preferences": {}}

    assert _notify_address(User(), Goal()) == "login@qq.com"
    user = User()
    user.preferences = {"notify_email": "other@qq.com"}
    assert _notify_address(user, Goal()) == "other@qq.com"
    user.email = "sender@qq.com"
    user.preferences = {}
    assert _notify_address(user, Goal()) == ""
