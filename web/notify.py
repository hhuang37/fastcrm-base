"""Telegram push notifications for FastCRM tasks.

The bot token and chat id come from the environment (TELEGRAM_BOT_TOKEN,
TELEGRAM_CHAT_ID) and are never stored in the database, code or logs. When
either variable is unset the feature is off: no request, no thread.
"""
from __future__ import annotations

import logging
import os
import threading

import httpx

logger = logging.getLogger("fastcrm.notify")

_SEND_URL = "https://api.telegram.org/bot{token}/sendMessage"
_TIMEOUT = 10.0

_STATUS_EMOJI = {"In Progress": "\U0001f504", "Done": "\u2705", "Canceled": "\u274c"}
_DEFAULT_EMOJI = "\U0001f4cb"
_NEW_EMOJI = "\U0001f195"


def telegram_configured() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


def _val(v) -> str:
    return str(v) if v not in (None, "") else "—"


def format_task_message(t: dict) -> str:
    return "\n".join([
        "[FastCRM] #reminder",
        f"Task: {_val(t.get('title'))}",
        f"Deal: {_val(t.get('org'))}",
        f"Priority: {_val(t.get('priority'))}",
        f"Status: {_val(t.get('status'))}",
        f"Due: {_val(t.get('due_date'))}",
        f"Owner: {_val(t.get('owner'))}",
    ])


def format_status_change(t: dict, old_status: str, new_status: str) -> str:
    emoji = _STATUS_EMOJI.get(new_status, _DEFAULT_EMOJI)
    return "\n".join([
        "[FastCRM] #status_update",
        f"{emoji} {_val(t.get('title'))}",
        f"{old_status} → {new_status}",
        f"Deal: {_val(t.get('org'))}",
        f"Owner: {_val(t.get('owner'))}",
    ])


def format_new_task(t: dict) -> str:
    return "\n".join([
        "[FastCRM] #new_task",
        f"{_NEW_EMOJI} {_val(t.get('title'))}",
        f"Priority: {_val(t.get('priority'))} · Due: {_val(t.get('due_date'))}",
        f"Deal: {_val(t.get('org'))}",
        f"Owner: {_val(t.get('owner'))}",
    ])


def send_telegram(text: str) -> tuple[bool, str]:
    """Send one plain-text message. Returns (ok, reason); the reason is
    "timeout" on timeout. The token never appears in logs or errors."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return False, "not configured"
    # httpx logs request URLs at INFO — that would expose the token.
    httpx_logger = logging.getLogger("httpx")
    old_level = httpx_logger.level
    httpx_logger.setLevel(logging.WARNING)
    try:
        r = httpx.post(_SEND_URL.format(token=token),
                       data={"chat_id": chat_id, "text": text},
                       timeout=_TIMEOUT)
    except httpx.TimeoutException:
        return False, "timeout"
    except httpx.HTTPError:
        return False, "network error"
    finally:
        httpx_logger.setLevel(old_level)
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    return True, ""


def _deliver(text: str) -> None:
    ok, reason = send_telegram(text)
    if not ok and reason != "not configured":
        logger.warning("Telegram send failed: %s", reason)


def spawn(text: str) -> None:
    """Start the send in a background thread. Tests monkeypatch this with a
    synchronous call so the send is observable inside the request."""
    threading.Thread(target=_deliver, args=(text,), daemon=True).start()


def push_status_change(t: dict, old_status: str, new_status: str) -> None:
    if not telegram_configured() or old_status == new_status:
        return
    spawn(format_status_change(t, old_status, new_status))


def push_new_task(t: dict) -> None:
    if not telegram_configured():
        return
    spawn(format_new_task(t))