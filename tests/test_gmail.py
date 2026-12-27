import asyncio
import email

import pytest

from nasko import config
from nasko.tools import gmail_tools as g
from nasko.tools.registry import run_tool


@pytest.fixture(autouse=True)
def creds(monkeypatch):
    monkeypatch.setattr(config, "GMAIL_ADDRESS", "nasko@gmail.com")
    monkeypatch.setattr(config, "GMAIL_APP_PASSWORD", "abcdabcdabcdabcd")


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        assert (host, port) == ("smtp.gmail.com", 465)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def login(self, user, pw):
        assert (user, pw) == ("nasko@gmail.com", "abcdabcdabcdabcd")

    def send_message(self, msg, from_addr, to_addrs):
        FakeSMTP.sent.append((msg, from_addr, to_addrs))


def test_send_with_cc_bcc_and_attachment(monkeypatch, tmp_path):
    FakeSMTP.sent.clear()
    monkeypatch.setattr(g.smtplib, "SMTP_SSL", FakeSMTP)
    f = tmp_path / "report.pdf"
    f.write_bytes(b"%PDF-1.4 fake")
    out = g.gmail_send("Ivan <ivan@example.com>; mia@example.com", "Report", "Hello Ivan,\nsee attached.", cc="boss@example.com",
                       bcc="secret@example.com", attachments=[str(f)])
    msg, frm, rcpts = FakeSMTP.sent[0]
    assert "2 recipient" not in out and "ivan@example.com" in out and "1 attachment" in out
    assert frm == "nasko@gmail.com" and msg["From"] == "nasko@gmail.com"
    assert set(rcpts) == {"ivan@example.com", "mia@example.com", "boss@example.com", "secret@example.com"}
    assert "secret@example.com" not in msg.as_string()                       # Bcc never appears in the headers
    assert [p.get_filename() for p in msg.iter_attachments()] == ["report.pdf"]
    assert msg.get_body().get_content().startswith("Hello Ivan")


def test_unicode_subject_and_body_survive(monkeypatch):
    FakeSMTP.sent.clear()
    monkeypatch.setattr(g.smtplib, "SMTP_SSL", FakeSMTP)
    g.gmail_send("a@b.com", "Здравей, свят", "Закъснявам с 10 минути.")
    parsed = email.message_from_bytes(FakeSMTP.sent[0][0].as_bytes(), policy=email.policy.default)
    assert parsed["Subject"] == "Здравей, свят" and "Закъснявам" in parsed.get_body().get_content()


@pytest.mark.parametrize("bad", ["not-an-email", "a@b", "", "a@b.com, nonsense"])
def test_bad_addresses_rejected(bad):
    with pytest.raises(ValueError):
        g.gmail_send(bad, "s", "b")


def test_secrets_cannot_be_attached(tmp_path):
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=abc")
    with pytest.raises(PermissionError):
        g.gmail_send("a@b.com", "s", "b", attachments=[str(env)])
    with pytest.raises(FileNotFoundError):
        g.gmail_send("a@b.com", "s", "b", attachments=[str(tmp_path / "missing.txt")])


def test_send_asks_for_confirmation_with_all_details(monkeypatch, tmp_path):
    asked = []

    async def confirm(q):
        asked.append(q)
        return False                                       # user says no

    res = asyncio.run(run_tool("gmail_send", {"to": "a@b.com", "subject": "Hi", "body": "Body text", "cc": "c@d.com"}, confirm))
    assert asked and "a@b.com" in asked[0] and "Cc: c@d.com" in asked[0] and "Body text" in asked[0]
    assert "error" in res or "declin" in str(res).lower() or "cancel" in str(res).lower()      # nothing was sent
    monkeypatch.setattr(config, "AUTO_APPROVE", {"gmail_send"})                          # opt-out skips the popup
    monkeypatch.setattr(g.smtplib, "SMTP_SSL", FakeSMTP)
    FakeSMTP.sent.clear()
    asked.clear()
    asyncio.run(run_tool("gmail_send", {"to": "a@b.com", "subject": "Hi", "body": "x"}, confirm))
    assert not asked and len(FakeSMTP.sent) == 1


RAW = (b"From: Ana <ana@example.com>\r\nTo: nasko@gmail.com\r\nSubject: Dinner?\r\nDate: Tue, 1 Dec 2026 10:00:00 +0200\r\n"
       b"Message-ID: <abc@mail>\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<html><body><p>Are you free <b>Friday</b>?</p></body></html>")


class FakeIMAP:
    def __init__(self, *a, **k):
        self.selected = None
        self.stored = []

    def login(self, u, p):
        pass

    def logout(self):
        pass

    def list(self):   # a Bulgarian-language account: folder names are localised, only the \All flag is reliable
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\All) "/" "[Gmail]/&BCMEQQRPBDI-"',
                      b'(\\HasNoChildren \\Trash) "/" "[Gmail]/&BCEEPwQwBDw-"']

    def select(self, box, readonly=False):
        self.selected = box
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        if cmd == "search":
            assert args[0] == "X-GM-RAW" and args[1] == '"is:unread in:inbox"'
            return "OK", [b"11 12 13"]
        if cmd == "fetch" and "HEADER" in args[1]:
            return "OK", [(b"1 (UID 11 FLAGS ()", b"From: Ana <ana@example.com>\r\nSubject: Dinner?\r\nDate: Tue\r\n\r\n"), b")"]
        if cmd == "fetch":
            return "OK", [(b"1 (UID 11 BODY[] {99}", RAW), b")"]
        if cmd == "store":
            self.stored.append(args)
            return "OK", []


def test_read_inbox_uses_localised_all_mail_folder(monkeypatch):
    fake = FakeIMAP()
    monkeypatch.setattr(g.imaplib, "IMAP4_SSL", lambda *a, **k: fake)
    res = g.gmail_unread(2)
    assert fake.selected == '"[Gmail]/&BCMEQQRPBDI-"'                       # found by the \All flag, not by an English name
    assert res["count_shown"] == 2 and [m["id"] for m in res["emails"]] == ["13", "12"]       # newest first, limited to 2
    assert res["emails"][0]["from"].startswith("Ana") and res["emails"][0]["unread"] is True


def test_read_html_email_and_reply_threads_properly(monkeypatch):
    fake = FakeIMAP()
    monkeypatch.setattr(g.imaplib, "IMAP4_SSL", lambda *a, **k: fake)
    mail = g.gmail_read("11")
    assert "Are you free" in mail["body"] and "<b>" not in mail["body"] and mail["subject"] == "Dinner?"
    FakeSMTP.sent.clear()
    monkeypatch.setattr(g.smtplib, "SMTP_SSL", FakeSMTP)
    g.gmail_reply("11", "Yes, Friday works!")
    msg, _, rcpts = FakeSMTP.sent[0]
    assert rcpts == ["ana@example.com"] and msg["Subject"] == "Re: Dinner?" and msg["In-Reply-To"] == "<abc@mail>"
    g.gmail_trash("11")
    g.gmail_mark_read("11")
    assert ("11", "+X-GM-LABELS", "\\Trash") in fake.stored and ("11", "+FLAGS", "\\Seen") in fake.stored


def test_bad_app_password_gives_clear_message(monkeypatch):
    class Rejecting(FakeIMAP):
        def login(self, u, p):
            raise g.imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    monkeypatch.setattr(g.imaplib, "IMAP4_SSL", lambda *a, **k: Rejecting())
    with pytest.raises(RuntimeError, match="app password|GMAIL_APP_PASSWORD"):
        g.gmail_unread()
