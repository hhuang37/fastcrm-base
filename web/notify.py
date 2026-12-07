"""Telegram push notifications for FastCRM task activity.

Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from the environment; the
values are never logged or returned. Messages are plain text (no
parse_mode). Sends that would block the request path run in a background
thread; tests replace ``_notify_bg`` with a synchronous call.
"""
from __future__ import annotations

import logging
import os
import threading

import httpx

logger = logging.getLogger("fastcrm.notify")

TELEGRAM_API_BASE = "https://api.telegram.org"
SEND_TIMEOUT_SECONDS = 10


def telegram_configured() -> bool:
    """True when both TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set."""
    return bool(os.getenv("TELEGRAM_BOT_TOKEN")) and bool(os.getenv("TELEGRAM_CHAT_ID"))


def send_telegram(text: str) -> str | None:
    """Send one plain-text message; return None on success or a reason."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return "not configured"
    try:
        response = httpx.post(
            f"{TELEGRAM_API_BASE}/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": text},
            timeout=SEND_TIMEOUT_SECONDS,
        )
        if response.status_code != 200:
            return f"HTTP {response.status_code}"
        return None
    except httpx.TimeoutException:
        return "timeout"
    except Exception as exc:  # noqa: BLE001 - reason string only, no secrets
        return str(exc) or exc.__class__.__name__


def _notify_bg(fn) -> None:
    """Run ``fn`` in a daemon thread; tests monkeypatch this to run it inline."""
    threading.Thread(target=fn, daemon=True).start()


def _dash(value) -> str:
    return value if value else "—"


def format_task_message(task: dict) -> str:
    """7-line #reminder message for a manual task push."""
    return "\n".join([
        "[FastCRM] #reminder",
        f"Task: {_dash(task.get('title'))}",
        f"Deal: {_dash(task.get('org'))}",
        f"Priority: {_dash(task.get('priority'))}",
        f"Status: {_dash(task.get('status'))}",
        f"Due: {_dash(task.get('due_date'))}",
        f"Owner: {_dash(task.get('owner'))}",
    ])


def _status_emoji(status: str) -> str:
    if status == "In Progress":
        return "🔄"
    if status == "Done":
        return "✅"
    if status == "Canceled":
        return "❌"
    return "📋"


def format_status_change(task: dict, old_status: str, new_status: str) -> str:
    """5-line #status_update message."""
    return "\n".join([
        "[FastCRM] #status_update",
        f"{_status_emoji(new_status)} {_dash(task.get('title'))}",
        f"{_dash(old_status)} → {_dash(new_status)}",
        f"Deal: {_dash(task.get('org'))}",
        f"Owner: {_dash(task.get('owner'))}",
    ])


def format_new_task(task: dict) -> str:
    """5-line #new_task message."""
    return "\n".join([
        "[FastCRM] #new_task",
        f"🆕 {_dash(task.get('title'))}",
        f"Priority: {_dash(task.get('priority'))} · Due: {_dash(task.get('due_date'))}",
        f"Deal: {_dash(task.get('org'))}",
        f"Owner: {_dash(task.get('owner'))}",
    ])


def push_task_message(task: dict) -> None:
    """Background-push any formatted message via ``send_telegram``."""
    if not telegram_configured():
        return
    text = task["message"] if "message" in task else str(task)
    _notify_bg(lambda: _deliver(text))


def _deliver(text: str) -> None:
    reason = send_telegram(text)
    if reason:
        logger.warning("Telegram send failed: %s", reason)


def notify_status_change(task: dict, old_status: str, new_status: str) -> None:
    """Queue a #status_update push; never blocks the request."""
    if not telegram_configured():
        return
    text = format_status_change(task, old_status, new_status)
    _notify_bg(lambda: _deliver(text))


def notify_new_task(task: dict) -> None:
    """Queue a #new_task push; never blocks the request."""
    if not telegram_configured():
        return
    text = format_new_task(task)
    _notify_bg(lambda: _deliver(text))