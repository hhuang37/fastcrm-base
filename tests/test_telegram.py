"""Telegram notification tests (Stories S1-S3). All network access is
mocked: httpx.post in web.notify is monkeypatched and never hits
api.telegram.org. The background sender is replaced with a synchronous
call via web.notify._notify_bg."""
from __future__ import annotations

import importlib
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class _FakeResponse:
    def __init__(self, status_code=200):
        self.status_code = status_code


def _fresh(monkeypatch, **env):
    tmp = Path(tempfile.mkdtemp())
    monkeypatch.setenv("FASTCRM_DB", str(tmp / "crm.sqlite"))
    monkeypatch.setenv("FASTSME_AUTH_DB", str(tmp / "accounts.sqlite"))
    monkeypatch.setenv("BYOK_DB", str(tmp / "byok.sqlite"))
    monkeypatch.setenv("FASTCRM_SECRET", "test-secret")
    for k in ("DEMO_MODE", "ALLOW_SIGNUP", "ALLOWED_EMAILS", "ALLOWED_DOMAINS",
              "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for m in [m for m in list(sys.modules) if m in ("db", "seed", "importer", "web_app", "byok")
              or m.startswith("web") or m.startswith("byok.")]:
        del sys.modules[m]
    import dotenv
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)
    import web_app
    from starlette.testclient import TestClient
    return web_app, TestClient(web_app.app, follow_redirects=False)


def _login(c):
    r = c.post("/login", data={"email": "admin@fastcrm.example", "password": "FastCRM2026$"})
    assert r.status_code in (200, 303)


@pytest.fixture()
def app(monkeypatch):
    return _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="test-token", TELEGRAM_CHAT_ID="test-chat")


@pytest.fixture()
def sync_notify(monkeypatch):
    """Run background sends synchronously and capture the delivered text."""
    sent = []
    from web import notify
    monkeypatch.setattr(notify, "_notify_bg", lambda fn: fn())
    real_deliver = notify._deliver

    def capture(text):
        sent.append(text)
        return real_deliver(text)
    monkeypatch.setattr(notify, "_deliver", capture)
    return sent


def _mock_post(monkeypatch, response=None, raises=None):
    from web import notify
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if raises:
            raise raises
        return response if response is not None else _FakeResponse(200)
    monkeypatch.setattr(notify.httpx, "post", fake_post)
    return calls


def _first_task_id(c):
    import db
    t = db.one("SELECT id FROM tasks ORDER BY id LIMIT 1")
    if not t:
        db.add_task("deal", 0, "Follow up with Example Org", "High", "2026-01-05")
        t = db.one("SELECT id FROM tasks ORDER BY id LIMIT 1")
    assert t, "a task must exist in the test database"
    return t["id"]


def _clear_task_optional_fields():
    import db
    with db.cursor() as conn:
        conn.execute("UPDATE tasks SET due_date=NULL, assignee_id=NULL")


def _seed_deal_with_task(title="Call Example Org", due="2026-01-05", owner=True):
    """Insert org + deal + task; return (deal_id, task_id)."""
    import db
    with db.cursor() as conn:
        conn.execute("INSERT INTO users(name,email) VALUES(?,?)", ("Owner User", "owner@example.com"))
        uid = conn.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        conn.execute("INSERT INTO organizations(name,created) VALUES(?,datetime('now'))", ("Example Org",))
        org_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO deals(org_id,owner_id,stage,deal_value,created) VALUES(?,?,?,0,datetime('now'))",
                     (org_id, uid if owner else None, "Qualification"))
        deal_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.add_task("deal", deal_id, title, "High", due)
    task_id = db.one("SELECT id FROM tasks WHERE ref_type='deal' AND ref_id=? ORDER BY id LIMIT 1", (deal_id,))["id"]
    return deal_id, task_id


# ---------- S2: automatic status-change push ---------------------------------

def test_s2_status_change_sends_exact_message(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    deal_id, task_id = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    r = c.post(f"/tasks/{task_id}/status", data={"status": "In Progress"})
    assert r.status_code == 200
    assert len(calls) == 1
    text = calls[0][1]["data"]["text"]
    lines = text.splitlines()
    assert len(lines) == 5
    assert lines[0] == "[FastCRM] #status_update"
    assert lines[1] == "🔄 Call Example Org"
    assert lines[2] == "Todo → In Progress"
    assert lines[3] == "Deal: Example Org"
    assert lines[4] == "Owner: Owner User"


def test_s2_emoji_mapping(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    _, task_id = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    c.post(f"/tasks/{task_id}/status", data={"status": "Done"})
    assert calls[0][1]["data"]["text"].splitlines()[1].startswith("✅")
    c.post(f"/tasks/{task_id}/status", data={"status": "Backlog"})
    assert calls[1][1]["data"]["text"].splitlines()[1].startswith("📋")
    c.post(f"/tasks/{task_id}/status", data={"status": "Canceled"})
    assert calls[2][1]["data"]["text"].splitlines()[1].startswith("❌")


def test_s2_same_status_sends_nothing(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    _, task_id = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    r = c.post(f"/tasks/{task_id}/status", data={"status": "Todo"})
    assert r.status_code == 200
    assert calls == []


def test_s2_invalid_status_sends_nothing_and_saves_nothing(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    _, task_id = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    c.post(f"/tasks/{task_id}/status", data={"status": "Nonsense"})
    import db
    assert db.one("SELECT status FROM tasks WHERE id=?", (task_id,))["status"] == "Todo"
    assert calls == []


def test_s2_unconfigured_still_changes_status_no_thread_no_request(monkeypatch, sync_notify):
    web_app, c = _fresh(monkeypatch)
    _login(c)
    _, task_id = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    from web import notify
    started = []
    monkeypatch.setattr(notify, "_notify_bg", lambda fn: started.append(fn))
    r = c.post(f"/tasks/{task_id}/status", data={"status": "Done"})
    assert r.status_code == 200
    import db
    assert db.one("SELECT status FROM tasks WHERE id=?", (task_id,))["status"] == "Done"
    assert calls == [] and started == []


def test_s2_failed_send_does_not_affect_saved_status(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    _, task_id = _seed_deal_with_task()
    _mock_post(monkeypatch, response=_FakeResponse(500))
    r = c.post(f"/tasks/{task_id}/status", data={"status": "Done"})
    assert r.status_code == 200
    import db
    assert db.one("SELECT status FROM tasks WHERE id=?", (task_id,))["status"] == "Done"


def test_s2_unauthenticated_401_status_unchanged_nothing_sent(monkeypatch):
    web_app, c = _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="c")
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    r = c.post("/tasks/1/status", data={"status": "Done"})
    assert r.status_code == 401
    assert calls == []

def test_s1_tasks_page_has_notify_column_and_button(app):
    _, c = app
    _login(c)
    _first_task_id(c)
    page = c.get("/tasks")
    assert page.status_code == 200
    assert "Notify" in page.text
    assert "Send to Telegram" in page.text
    assert 'hx-post="/tasks/' in page.text and '/telegram"' in page.text
    assert 'hx-target="closest td"' in page.text and 'hx-swap="innerHTML"' in page.text


def test_s1_send_success_returns_sent_and_exact_message(app, monkeypatch):
    web_app, c = app
    _login(c)
    task_id = _first_task_id(c)
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    r = c.post(f"/tasks/{task_id}/telegram")
    assert r.status_code == 200 and r.text == "✅ Sent"
    assert len(calls) == 1
    url, kwargs = calls[0]
    assert url == "https://api.telegram.org/bottest-token/sendMessage"
    assert kwargs["data"]["chat_id"] == "test-chat"
    assert "parse_mode" not in kwargs["data"]
    text = kwargs["data"]["text"]
    lines = text.splitlines()
    assert len(lines) == 7
    assert lines[0] == "[FastCRM] #reminder"
    assert lines[1].startswith("Task: ")
    assert lines[2].startswith("Deal: ")
    assert lines[3].startswith("Priority: ")
    assert lines[4].startswith("Status: ")
    assert lines[5].startswith("Due: ")
    assert lines[6].startswith("Owner: ")
    assert "test-token" not in text


def test_s1_missing_fields_show_dash(app, monkeypatch):
    web_app, c = app
    _login(c)
    _first_task_id(c)
    _clear_task_optional_fields()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    task_id = _first_task_id(c)
    r = c.post(f"/tasks/{task_id}/telegram")
    assert r.text == "✅ Sent"
    text = calls[0][1]["data"]["text"]
    lines = text.splitlines()
    assert lines[5] == "Due: —"
    assert lines[6] == "Owner: —"


def test_s1_unconfigured_shows_warning_and_makes_no_request(monkeypatch):
    web_app, c = _fresh(monkeypatch)
    _login(c)
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    task_id = _first_task_id(c)
    r = c.post(f"/tasks/{task_id}/telegram")
    assert r.status_code == 200 and r.text == "⚠️ Telegram not configured"
    assert calls == []


def test_s1_send_failure_shows_reason(app, monkeypatch):
    web_app, c = app
    _login(c)
    _mock_post(monkeypatch, response=_FakeResponse(502))
    task_id = _first_task_id(c)
    r = c.post(f"/tasks/{task_id}/telegram")
    assert r.status_code == 200 and r.text == "❌ Send failed: HTTP 502"


def test_s1_send_timeout_shows_timeout_reason(app, monkeypatch):
    web_app, c = app
    _login(c)
    import httpx
    _mock_post(monkeypatch, raises=httpx.TimeoutException("timed out"))
    task_id = _first_task_id(c)
    r = c.post(f"/tasks/{task_id}/telegram")
    assert r.status_code == 200 and r.text == "❌ Send failed: timeout"


def test_s1_unknown_task_not_found(app):
    _, c = app
    _login(c)
    r = c.post("/tasks/999999/telegram")
    assert r.status_code == 200 and r.text == "❌ Task not found"


def test_s1_unauthenticated_gets_401(monkeypatch):
    web_app, c = _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="c")
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    r = c.post("/tasks/1/telegram")
    assert r.status_code == 401
    assert calls == []

# ---------- S3: new-task push with due date and owner -------------------------

def test_s3_deal_page_form_has_date_input(app):
    _, c = app
    _login(c)
    deal_id, _ = _seed_deal_with_task()
    page = c.get(f"/deals/{deal_id}")
    assert page.status_code == 200
    assert 'type="date"' in page.text and 'name="due_date"' in page.text


def test_s3_new_task_sends_exact_message(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    deal_id, _ = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    r = c.post(f"/deals/{deal_id}/task",
               data={"title": "Send proposal", "priority": "High", "due_date": "2026-02-10"})
    assert r.status_code == 200
    assert len(calls) == 1
    text = calls[0][1]["data"]["text"]
    lines = text.splitlines()
    assert len(lines) == 5
    assert lines[0] == "[FastCRM] #new_task"
    assert lines[1] == "🆕 Send proposal"
    assert lines[2] == "Priority: High · Due: 2026-02-10"
    assert lines[3] == "Deal: Example Org"
    assert lines[4] == "Owner: Owner User"


def test_s3_invalid_due_date_saved_empty_shown_as_dash(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    deal_id, _ = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    c.post(f"/deals/{deal_id}/task", data={"title": "Bad date", "due_date": "not-a-date"})
    import db
    row = db.one("SELECT due_date FROM tasks WHERE title='Bad date'")
    assert row["due_date"] is None
    assert calls[0][1]["data"]["text"].splitlines()[2] == "Priority: Medium · Due: —"
    c.post(f"/deals/{deal_id}/task", data={"title": "Blank date", "due_date": ""})
    row = db.one("SELECT due_date FROM tasks WHERE title='Blank date'")
    assert row["due_date"] is None


def test_s3_owner_is_deal_owner_with_fallback(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    deal_id, _ = _seed_deal_with_task(owner=False)
    with __import__("db").cursor() as conn:
        conn.execute("INSERT INTO users(name,email) VALUES(?,?)", ("First User", "first@example.com"))
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    c.post(f"/deals/{deal_id}/task", data={"title": "Ownerless deal task"})
    import db
    row = db.one("""SELECT t.assignee_id, u.name owner FROM tasks t
                    LEFT JOIN users u ON u.id=t.assignee_id WHERE t.title='Ownerless deal task'""")
    assert row["owner"] == "First User"
    assert calls[0][1]["data"]["text"].splitlines()[4] == "Owner: First User"


def test_s3_failed_send_still_creates_task(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    deal_id, _ = _seed_deal_with_task()
    _mock_post(monkeypatch, response=_FakeResponse(500))
    r = c.post(f"/deals/{deal_id}/task", data={"title": "Created anyway"})
    assert r.status_code == 200
    import db
    assert db.one("SELECT id FROM tasks WHERE title='Created anyway'")


def test_s3_unconfigured_still_creates_task_no_request(monkeypatch, sync_notify):
    web_app, c = _fresh(monkeypatch)
    _login(c)
    deal_id, _ = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    from web import notify
    started = []
    monkeypatch.setattr(notify, "_notify_bg", lambda fn: started.append(fn))
    r = c.post(f"/deals/{deal_id}/task", data={"title": "No telegram task"})
    assert r.status_code == 200
    import db
    assert db.one("SELECT id FROM tasks WHERE title='No telegram task'")
    assert calls == [] and started == []


def test_s3_blank_title_creates_nothing_sends_nothing(app, sync_notify, monkeypatch):
    web_app, c = app
    _login(c)
    deal_id, _ = _seed_deal_with_task()
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    before = __import__("db").one("SELECT COUNT(*) n FROM tasks")["n"]
    r = c.post(f"/deals/{deal_id}/task", data={"title": "   "})
    assert r.status_code == 200
    after = __import__("db").one("SELECT COUNT(*) n FROM tasks")["n"]
    assert before == after and calls == []


def test_s3_unauthenticated_401(monkeypatch):
    web_app, c = _fresh(monkeypatch, TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="c")
    calls = _mock_post(monkeypatch, response=_FakeResponse(200))
    r = c.post("/deals/1/task", data={"title": "Nope"})
    assert r.status_code == 401
    assert calls == []