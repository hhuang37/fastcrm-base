"""Telegram push notifications: manual send button (S1), automatic status
change push (S2) and automatic new-task push (S3). All network access is
mocked; a mock without a configured return value fails the test."""
from __future__ import annotations

import importlib
import sys
import tempfile
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OWNER = "owner@example.com"


class FakeResponse:
    def __init__(self, status_code=200):
        self.status_code = status_code


def _no_call(*a, **k):
    raise AssertionError("unexpected network call to api.telegram.org")


def _fresh(monkeypatch, **env):
    tmp = Path(tempfile.mkdtemp())
    monkeypatch.setenv("FASTCRM_DB", str(tmp / "crm.sqlite"))
    monkeypatch.setenv("FASTSME_AUTH_DB", str(tmp / "accounts.sqlite"))
    monkeypatch.setenv("BYOK_DB", str(tmp / "byok.sqlite"))
    monkeypatch.setenv("FASTCRM_SECRET", "test-secret")
    for k in ("DEMO_MODE", "ALLOW_SIGNUP", "ALLOWED_EMAILS", "ALLOWED_DOMAINS",
              "FASTSME_API_TOKEN", "FASTCRM_ADMIN_TOKEN", "API_PUBLIC_READS",
              "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for m in [m for m in list(sys.modules) if m in ("db", "seed", "importer", "web_app", "byok")
              or m.startswith("web") or m.startswith("byok.")]:
        del sys.modules[m]
    import web_app
    from starlette.testclient import TestClient
    return web_app, TestClient(web_app.app, follow_redirects=False)


@pytest.fixture()
def app(monkeypatch):
    """Demo-mode app with a logged-in session and Telegram configured."""
    web_app, c = _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="test-token", TELEGRAM_CHAT_ID="42")
    r = c.post("/login", data={"email": "admin@fastcrm.example", "password": "FastCRM2026$"})
    assert r.status_code == 303
    import seed
    seed.build()
    return web_app, c


def _sync_spawn(monkeypatch):
    """Make the background send synchronous and observable."""
    import web.notify as notify
    sent = []

    def _sync(text):
        sent.append(text)
        notify._deliver(text)

    monkeypatch.setattr(notify, "spawn", _sync)
    return sent


def _first_task_id(web_app):
    t = web_app.db.one("SELECT id FROM tasks ORDER BY id LIMIT 1")
    assert t, "seed data has no tasks"
    return t["id"]


# --- S1: manual send button -------------------------------------------------

def test_tasks_table_has_notify_column_and_button(app):
    _, c = app
    html = c.get("/tasks?status=All").text
    assert "Notify" in html
    assert "Send to Telegram" in html


def test_manual_send_success(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(200)

    monkeypatch.setattr(notify.httpx, "post", fake_post)
    tid = _first_task_id(web_app)
    r = c.post(f"/tasks/{tid}/telegram")
    assert r.status_code == 200 and "✅ Sent" in r.text
    assert len(calls) == 1
    url, kwargs = calls[0]
    assert url == "https://api.telegram.org/bottest-token/sendMessage"
    assert kwargs["data"]["chat_id"] == "42"
    assert kwargs["timeout"] == 10.0
    text = kwargs["data"]["text"]
    assert text.splitlines()[0] == "[FastCRM] #reminder"
    assert len(text.splitlines()) == 7
    assert "test-token" not in r.text and "test-token" not in text


def test_manual_send_unconfigured(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(notify.httpx, "post", _no_call)
    tid = _first_task_id(web_app)
    r = c.post(f"/tasks/{tid}/telegram")
    assert r.status_code == 200 and "⚠️ Telegram not configured" in r.text


def test_manual_send_api_failure(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.setattr(notify.httpx, "post", lambda url, **k: FakeResponse(500))
    tid = _first_task_id(web_app)
    r = c.post(f"/tasks/{tid}/telegram")
    assert r.status_code == 200 and "❌ Send failed: HTTP 500" in r.text


def test_manual_send_timeout(app, monkeypatch):
    web_app, c = app
    import web.notify as notify

    def timeout(url, **k):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(notify.httpx, "post", timeout)
    tid = _first_task_id(web_app)
    r = c.post(f"/tasks/{tid}/telegram")
    assert r.status_code == 200 and "❌ Send failed: timeout" in r.text


def test_manual_send_unknown_task(app, monkeypatch):
    _, c = app
    import web.notify as notify
    monkeypatch.setattr(notify.httpx, "post", _no_call)
    r = c.post("/tasks/999999/telegram")
    assert r.status_code == 200 and "❌ Task not found" in r.text


def test_manual_send_requires_auth(monkeypatch):
    _, c = _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="1")
    assert c.post("/tasks/1/telegram").status_code == 401


def test_unconfigured_route_makes_no_request_and_page_fine(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setattr(notify.httpx, "post", _no_call)
    tid = _first_task_id(web_app)
    r = c.post(f"/tasks/{tid}/telegram")
    assert r.status_code == 200 and "⚠️ Telegram not configured" in r.text
    assert c.get("/tasks?status=All").status_code == 200

# --- S2: automatic status change push ---------------------------------------

def _deal_task(web_app):
    t = web_app.db.one(
        "SELECT id FROM tasks WHERE ref_type='deal' ORDER BY id LIMIT 1")
    assert t, "seed data has no deal tasks"
    return t["id"]


def test_status_change_pushes_message(app, monkeypatch):
    web_app, c = app
    sent = _sync_spawn(monkeypatch)
    tid = _deal_task(web_app)
    web_app.db.set_task_status(tid, "Todo")
    old = web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"]
    r = c.post(f"/tasks/{tid}/status", data={"status": "In Progress"})
    assert r.status_code == 200
    row = web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))
    assert row["status"] == "In Progress"
    assert len(sent) == 1
    lines = sent[0].splitlines()
    assert lines[0] == "[FastCRM] #status_update"
    assert len(lines) == 5
    assert lines[1].startswith("\U0001f504 ")
    assert lines[2] == f"{old} → In Progress"
    assert lines[3].startswith("Deal: ")
    assert lines[4].startswith("Owner: ")
    assert "test-token" not in sent[0]


def test_status_change_emoji_per_status(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    t = {"title": "T", "org": "O", "owner": "U"}
    assert notify.format_status_change(t, "Todo", "Done").splitlines()[1].startswith("\u2705 ")
    assert notify.format_status_change(t, "Todo", "Canceled").splitlines()[1].startswith("\u274c ")
    assert notify.format_status_change(t, "Todo", "Backlog").splitlines()[1].startswith("\U0001f4cb ")
    assert notify.format_status_change(t, "Todo", "In Progress").splitlines()[1].startswith("\U0001f504 ")


def test_status_change_no_push_when_unchanged(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.setattr(notify, "spawn", _no_call)
    tid = _deal_task(web_app)
    old = web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"]
    r = c.post(f"/tasks/{tid}/status", data={"status": old})
    assert r.status_code == 200
    assert web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == old


def test_status_change_no_push_when_invalid_status(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.setattr(notify, "spawn", _no_call)
    tid = _deal_task(web_app)
    old = web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"]
    r = c.post(f"/tasks/{tid}/status", data={"status": "Bogus"})
    assert r.status_code == 200
    assert web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == old


def test_status_change_unconfigured_no_thread(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.setattr(notify, "spawn", _no_call)
    monkeypatch.setattr(notify, "send_telegram", _no_call)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    tid = _deal_task(web_app)
    web_app.db.set_task_status(tid, "Todo")
    r = c.post(f"/tasks/{tid}/status", data={"status": "In Progress"})
    assert r.status_code == 200
    assert web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "In Progress"


def test_status_change_failed_send_does_not_affect_status(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.setattr(notify, "send_telegram", lambda text: (False, "HTTP 500"))
    sent = _sync_spawn(monkeypatch)
    tid = _deal_task(web_app)
    web_app.db.set_task_status(tid, "Todo")
    r = c.post(f"/tasks/{tid}/status", data={"status": "Done"})
    assert r.status_code == 200
    assert web_app.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "Done"
    assert len(sent) == 1


def test_status_change_requires_auth(monkeypatch):
    _, c = _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="1")
    assert c.post("/tasks/1/status", data={"status": "Done"}).status_code == 401


# --- S3: automatic new-task push --------------------------------------------

def _first_deal_with_owner(web_app):
    d = web_app.db.one("SELECT id, owner_id FROM deals WHERE owner_id IS NOT NULL ORDER BY id LIMIT 1")
    assert d, "seed data has no owned deals"
    return d


def _new_task_row(web_app, title):
    return web_app.db.one("SELECT * FROM tasks WHERE title=? ORDER BY id DESC LIMIT 1", (title,))


def test_new_task_form_has_date_input(app):
    web_app, c = app
    d = _first_deal_with_owner(web_app)
    html = c.get(f"/deals/{d['id']}").text
    assert 'type="date"' in html and 'name="due_date"' in html


def test_new_task_pushes_message(app, monkeypatch):
    web_app, c = app
    sent = _sync_spawn(monkeypatch)
    d = _first_deal_with_owner(web_app)
    r = c.post(f"/deals/{d['id']}/task",
               data={"title": "Notify test task", "priority": "High", "due_date": "2026-12-24"})
    assert r.status_code == 200
    t = _new_task_row(web_app, "Notify test task")
    assert t and t["due_date"] == "2026-12-24" and t["status"] == "Todo"
    assert len(sent) == 1
    lines = sent[0].splitlines()
    assert lines[0] == "[FastCRM] #new_task"
    assert len(lines) == 5
    assert lines[1].startswith("\U0001f195 ")
    assert lines[2] == "Priority: High · Due: 2026-12-24"
    assert lines[3].startswith("Deal: ")
    assert lines[4].startswith("Owner: ")
    assert "test-token" not in sent[0]


def test_new_task_owner_is_deal_owner(app, monkeypatch):
    web_app, c = app
    _sync_spawn(monkeypatch)
    d = _first_deal_with_owner(web_app)
    c.post(f"/deals/{d['id']}/task", data={"title": "Owner test task", "priority": "Medium"})
    t = _new_task_row(web_app, "Owner test task")
    assert t["assignee_id"] == d["owner_id"]


def test_new_task_owner_falls_back_to_first_user(app, monkeypatch):
    web_app, c = app
    _sync_spawn(monkeypatch)
    d = web_app.db.one("SELECT id FROM deals ORDER BY id LIMIT 1")
    with web_app.db.cursor() as conn:
        conn.execute("UPDATE deals SET owner_id=NULL WHERE id=?", (d["id"],))
    first_user = web_app.db.one("SELECT id FROM users ORDER BY id LIMIT 1")["id"]
    c.post(f"/deals/{d['id']}/task", data={"title": "Fallback test task", "priority": "Medium"})
    t = _new_task_row(web_app, "Fallback test task")
    assert t["assignee_id"] == first_user


def test_new_task_invalid_due_date_saved_empty(app, monkeypatch):
    web_app, c = app
    _sync_spawn(monkeypatch)
    d = _first_deal_with_owner(web_app)
    c.post(f"/deals/{d['id']}/task",
           data={"title": "Bad date task", "priority": "Medium", "due_date": "24/12/2026"})
    t = _new_task_row(web_app, "Bad date task")
    assert t and (t["due_date"] in (None, ""))

    html = c.get(f"/deals/{d['id']}").text
    assert "Bad date task" in html


def test_new_task_unconfigured_still_created_no_push(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.setattr(notify, "spawn", _no_call)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    d = _first_deal_with_owner(web_app)
    r = c.post(f"/deals/{d['id']}/task", data={"title": "Unconfigured task", "priority": "Medium"})
    assert r.status_code == 200
    assert _new_task_row(web_app, "Unconfigured task")


def test_new_task_failed_send_still_created(app, monkeypatch):
    web_app, c = app
    import web.notify as notify
    monkeypatch.setattr(notify, "send_telegram", lambda text: (False, "timeout"))
    _sync_spawn(monkeypatch)
    d = _first_deal_with_owner(web_app)
    r = c.post(f"/deals/{d['id']}/task", data={"title": "Fail send task", "priority": "Medium"})
    assert r.status_code == 200
    assert _new_task_row(web_app, "Fail send task")


def test_new_task_blank_title_creates_and_sends_nothing(app, monkeypatch):
    web_app, c = app
    sent = _sync_spawn(monkeypatch)
    d = _first_deal_with_owner(web_app)
    before = web_app.db.scalar("SELECT COUNT(*) FROM tasks")
    r = c.post(f"/deals/{d['id']}/task", data={"title": "   ", "priority": "Medium"})
    assert r.status_code == 200
    assert web_app.db.scalar("SELECT COUNT(*) FROM tasks") == before
    assert not sent


def test_new_task_requires_auth(monkeypatch):
    _, c = _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="1")
    assert c.post("/deals/1/task", data={"title": "x"}).status_code == 401


def test_manual_send_token_not_in_logs(app, monkeypatch, caplog):
    """httpx logs request URLs at INFO; send_telegram must suppress that
    window so the bot token never reaches the logs."""
    import logging as _logging
    web_app, c = app
    import web.notify as notify

    def post_like_httpx(url, **kwargs):
        _logging.getLogger("httpx").info("HTTP Request: POST %s HTTP/1.1 200 OK", url)
        return FakeResponse(200)

    monkeypatch.setattr(notify.httpx, "post", post_like_httpx)
    tid = _first_task_id(web_app)
    with caplog.at_level(_logging.INFO, logger="httpx"):
        r = c.post(f"/tasks/{tid}/telegram")
    assert r.status_code == 200 and "✅ Sent" in r.text
    assert "test-token" not in caplog.text
    # the logger level is restored afterwards
    assert _logging.getLogger("httpx").level in (_logging.NOTSET, _logging.INFO)


def test_missing_fields_show_dash(app):
    """S1 c3 / S2 c1 / S3 c2: missing fields render as the em dash."""
    web_app, c = app
    import web.notify as notify
    empty = {}
    assert notify.format_task_message(empty).splitlines() == [
        "[FastCRM] #reminder", "Task: —", "Deal: —", "Priority: —",
        "Status: —", "Due: —", "Owner: —"]
    assert notify.format_status_change(empty, "Todo", "Backlog").splitlines() == [
        "[FastCRM] #status_update", "\U0001f4cb —", "Todo → Backlog", "Deal: —", "Owner: —"]
    assert notify.format_new_task(empty).splitlines() == [
        "[FastCRM] #new_task", "\U0001f195 —", "Priority: — · Due: —", "Deal: —", "Owner: —"]
