"""FastCRM — an open-source sales CRM built with FastHTML.

A server-side, HTMX-driven port of the core of Frappe CRM: leads, a Kanban
deal pipeline, contacts, organizations, tasks, an activity timeline, and an
AI assistant grounded in the live (synthetic) data.

Run:
    python web_app.py            # http://localhost:5006

Login: admin@fastcrm.example / FastCRM2026$ while DEMO_MODE is on (the default).
Real deployments set DEMO_MODE=false, ALLOW_SIGNUP=false and ALLOWED_EMAILS
(see web/access.py and .env.sample).
"""
from __future__ import annotations

import os
import secrets
import uuid
import logging

from dotenv import load_dotenv
load_dotenv()

from fasthtml.common import (
    fast_app, serve, Beforeware, Div, H1, P, A, Form, Input, Button, Span,
    NotStr, RedirectResponse, Script, Style, Link, Title,
)
from starlette.responses import StreamingResponse, Response
from starlette.responses import JSONResponse

import db
from web.layout import page, LAYOUT_CSS, THEME_INIT_JS
from web import views, ai
from web import notify
from web.landing import landing_page
from web.developer import developer_page
from web import account_auth, google_auth, access
from web.api import api
import byok

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logger = logging.getLogger("fastcrm")

VALID_EMAIL = os.getenv("FASTCRM_ADMIN_EMAIL", "admin@fastcrm.example")
VALID_PASSWORD = os.getenv("FASTCRM_ADMIN_PASSWORD", "FastCRM2026$")
ENV_LABEL = os.getenv("FASTCRM_ENV_LABEL", "FastCRM")
SECRET = os.getenv("FASTCRM_SECRET", secrets.token_hex(32))
PORT = int(os.getenv("FASTCRM_PORT", "5006"))

def _gate(req, sess):
    """Global auth gate: drop sessions the access policy no longer allows and
    require a session for everything except the public landing/auth/static
    surface (the /api mount enforces its own token-or-session check)."""
    user = sess.get("user")
    if user and not access.may_sign_in(user):
        sess.pop("user", None)
        user = None
    if user and user.lower() == VALID_EMAIL.lower() and not access.demo_mode():
        sess.pop("user", None)
        user = None
    if user:
        return None
    if req.method == "GET":
        return RedirectResponse("/login", status_code=303)
    return Response("Unauthorized", status_code=401)


_PUBLIC = [r"/", r"/login", r"/logout", r"/auth/.*", r"/static/.*", r"/developers",
           r"/swagger\.json", r"/favicon\.ico", r".*\.(png|jpe?g|gif|svg|webp|ico|css|js|map|woff2?)"]

app, rt = fast_app(live=False, pico=False, secret_key=SECRET, hdrs=[Style(LAYOUT_CSS)],
                   before=Beforeware(_gate, skip=_PUBLIC))
app.mount("/api", api)


@rt("/swagger.json", methods=["GET"])
def swagger_schema():
    return JSONResponse(api.openapi())


@rt("/developers", methods=["GET"])
def developers():
    return developer_page()


account_auth.register_fasthtml_routes(rt, app_name="FastCRM", session_key="user", success_path="/")


# --- auth helpers -----------------------------------------------------------

def _user(session) -> str | None:
    return session.get("user")


def _owner(session) -> int | None:
    """CRM users.id of the signed-in identity (contacts/orgs are scoped to it)."""
    return db.user_id_for(_user(session))


def _thread(session) -> str:
    if "thread" not in session:
        session["thread"] = uuid.uuid4().hex
    return session["thread"]


def _guard(session, active: str, builder):
    """Render a page if logged in, else redirect to /login."""
    if not _user(session):
        return RedirectResponse("/login", status_code=303)
    content = builder() if callable(builder) else builder
    if not isinstance(content, tuple):
        content = (content,)
    return page(active, ENV_LABEL, _user(session), _thread(session), *content)


# --- BYOK: per-org free-query gate + bring-your-own-key settings -------------
byok.register(
    rt, app,
    app_name="FastCRM",
    page_builder=lambda session, *c: page("ai", ENV_LABEL, _user(session),
                                          _thread(session), *c),
)


def _login_card(error: str = "", email: str = ""):
    return Script(THEME_INIT_JS), Title("FastCRM — Sign in"), Style(LAYOUT_CSS), Div(
        Form(
            H1("FastCRM"),
            P("Sign in to your sales cockpit"),
            Input(name="email", type="email", placeholder="Email", value=email, required=True),
            Input(name="password", type="password", placeholder="Password", required=True),
            P(error, cls="error") if error else None,
            Button("Sign in", cls="btn primary", type="submit"),
            P(NotStr("Demo: <code>admin@fastcrm.example</code> / <code>FastCRM2026$</code>"), cls="hint")
            if access.demo_mode() else None,
            method="post", action="/login", cls="login-card",
        ),
        cls="login-wrap",
    )


# --- auth routes ------------------------------------------------------------

@rt("/login")
def get(session):
    if _user(session) and access.may_sign_in(_user(session)):
        return RedirectResponse("/", status_code=303)
    if not access.demo_mode():
        # no demo login: sign-in happens in the landing page's account modal
        return landing_page()
    return _login_card()


@rt("/login")
def post(session, email: str = "", password: str = ""):
    if (access.demo_mode() and email.strip().lower() == VALID_EMAIL.lower()
            and password == VALID_PASSWORD and access.may_sign_in(VALID_EMAIL)):
        session["user"] = email.strip().lower()
        return RedirectResponse("/", status_code=303)
    return _login_card("Invalid email or password.", email)



@rt("/auth/google")
def google_start(session, request):
    if not google_auth.enabled():
        return RedirectResponse("/login?error=Google+sign-in+is+not+configured", status_code=303)
    state = google_auth.new_state()
    session["google_oauth_state"] = state
    return RedirectResponse(google_auth.authorize_url(request, state), status_code=303)


@rt("/auth/google/callback")
def google_callback(session, request, code: str = "", state: str = "", error: str = ""):
    if error or not code or state != session.pop("google_oauth_state", None):
        return RedirectResponse("/login?error=Google+sign-in+failed", status_code=303)
    identity = google_auth.exchange(request, code)
    if not identity or not access.may_sign_in(identity["email"]):
        return RedirectResponse("/login?error=Google+account+is+not+authorised", status_code=303)
    account_auth.accounts.link_google(identity["email"], identity["name"])
    session["user"] = identity["email"]
    return RedirectResponse("/", status_code=303)


@rt("/logout")
def get(session):
    session.pop("user", None)
    return RedirectResponse("/login", status_code=303)


# --- pages ------------------------------------------------------------------

@rt("/")
def get(session):
    if not _user(session):
        return landing_page()
    return _guard(session, "dashboard", views.dashboard)


@rt("/deals")
def get(session):
    return _guard(session, "deals", views.deals_kanban)


@rt("/deals/new")
def get(session):
    return _guard(session, "deals", views.new_deal_form)


@rt("/deals/new")
def post(session, org_id: int = 0, deal_value: float = 0, stage: str = "Qualification", next_step: str = ""):
    if not _user(session):
        return RedirectResponse("/login", status_code=303)
    did = db.create_deal(org_id, deal_value, stage, next_step)
    return RedirectResponse(f"/deals/{did}", status_code=303)


@rt("/deals/{deal_id}")
def get(session, deal_id: int):
    return _guard(session, "deals", lambda: views.deal_detail(deal_id))


def _frag(session, deal_id):
    """Return the deal-main fragment (HTMX) if authed."""
    if not _user(session):
        return Response("Unauthorized", status_code=401)
    return views.deal_main(deal_id)


@rt("/deals/{deal_id}/stage")
def post(session, deal_id: int, stage: str = ""):
    db.set_deal_stage(deal_id, stage)
    return _frag(session, deal_id)


@rt("/deals/{deal_id}/edit")
def post(session, deal_id: int, deal_value: float = None, next_step: str = ""):
    db.update_deal(deal_id, deal_value=deal_value, next_step=next_step)
    return _frag(session, deal_id)


@rt("/deals/{deal_id}/note")
def post(session, deal_id: int, body: str = ""):
    if body.strip():
        db.log_activity("deal", deal_id, "note", body.strip())
    return _frag(session, deal_id)


@rt("/deals/{deal_id}/task")
def post(session, deal_id: int, title: str = "", priority: str = "Medium", due_date: str = ""):
    if title.strip():
        owner_id = db.one("SELECT owner_id FROM deals WHERE id=?", (deal_id,))
        new_id = db.add_task("deal", deal_id, title.strip(), priority,
                             due_date.strip() or None,
                             owner_id["owner_id"] if owner_id else None)
        t = db.one(
            """SELECT t.*, u.name owner, o.name org
               FROM tasks t
               LEFT JOIN users u ON u.id=t.assignee_id
               LEFT JOIN deals d ON t.ref_type='deal' AND d.id=t.ref_id
               LEFT JOIN organizations o ON o.id=d.org_id
               WHERE t.id=?""", (new_id,))
        if t:
            notify.notify_new_task(t)
    return _frag(session, deal_id)


@rt("/deals/{deal_id}/email")
def post(session, deal_id: int, to: str = "", subject: str = "", body: str = ""):
    if not _user(session):
        return Response("Unauthorized", status_code=401)
    db.log_email("deal", deal_id, to, subject, body)
    return _frag(session, deal_id)


@rt("/tasks/{task_id}/telegram")
def post(session, task_id: int):
    t = db.one(
        """SELECT t.*, u.name owner, o.name org
           FROM tasks t
           LEFT JOIN users u ON u.id=t.assignee_id
           LEFT JOIN deals d ON t.ref_type='deal' AND d.id=t.ref_id
           LEFT JOIN organizations o ON o.id=d.org_id
           WHERE t.id=?""", (task_id,))
    if not t:
        return Response("❌ Task not found", status_code=200)
    if not notify.telegram_configured():
        return Response("⚠️ Telegram not configured", status_code=200)
    reason = notify.send_telegram(notify.format_task_message(t))
    if reason:
        return Response(f"❌ Send failed: {reason}", status_code=200)
    return Response("✅ Sent", status_code=200)


@rt("/tasks/{task_id}/status")
def post(session, task_id: int, status: str = ""):
    t = db.one(
        """SELECT t.*, u.name owner, o.name org
           FROM tasks t
           LEFT JOIN users u ON u.id=t.assignee_id
           LEFT JOIN deals d ON t.ref_type='deal' AND d.id=t.ref_id
           LEFT JOIN organizations o ON o.id=d.org_id
           WHERE t.id=?""", (task_id,))
    old_status = t["status"] if t else None
    db.set_task_status(task_id, status)
    if t and status in db.TASK_STATUSES and status != old_status:
        notify.notify_status_change(t, old_status, status)
    if t and t["ref_type"] == "deal":
        return _frag(session, t["ref_id"])
    return Response("ok")


@rt("/leads")
def get(session, status: str = "All", q: str = "", source: str = "All",
        owner_id: str = "All", sort: str = "newest", view: int = 0):
    return _guard(session, "leads",
                  lambda: views.leads_list(status, q, source, owner_id, sort, view))


@rt("/leads/new")
def get(session):
    return _guard(session, "leads", views.new_lead_form)


@rt("/leads/new")
def post(session, first_name: str = "", last_name: str = "", organization: str = "",
         email: str = "", source: str = "Website", est_value: float = 0):
    if not _user(session):
        return RedirectResponse("/login", status_code=303)
    if not first_name.strip():
        return RedirectResponse("/leads/new", status_code=303)
    lid = db.create_lead(first_name.strip(), last_name.strip(), organization.strip(),
                         email.strip(), source, est_value=est_value)
    return RedirectResponse(f"/leads/{lid}", status_code=303)


# --- saved views (defined before /leads/{lead_id} so they aren't shadowed) ---

@rt("/leads/views/save")
def post(session, name: str = "", status: str = "All", source: str = "All",
         owner_id: str = "All", q: str = "", sort: str = "newest"):
    if not _user(session):
        return RedirectResponse("/login", status_code=303)
    vid = db.create_saved_view(name, "leads", {
        "status": status, "source": source, "owner_id": owner_id, "q": q, "sort": sort})
    return RedirectResponse(f"/leads?view={vid}" if vid else "/leads", status_code=303)


@rt("/leads/views/{vid}/delete")
def post(session, vid: int):
    if not _user(session):
        return Response("Unauthorized", status_code=401)
    db.delete_saved_view(vid)
    # return the refreshed chip bar (outerHTML swap on #sv-bar)
    return views._saved_view_chips("leads") or Div(id="sv-bar")


@rt("/leads/{lead_id}/email")
def post(session, lead_id: int, to: str = "", subject: str = "", body: str = ""):
    if not _user(session):
        return Response("Unauthorized", status_code=401)
    db.log_email("lead", lead_id, to, subject, body)
    return Response(headers={"HX-Redirect": f"/leads/{lead_id}"})


@rt("/leads/{lead_id}")
def get(session, lead_id: int):
    return _guard(session, "leads", lambda: views.lead_detail(lead_id))


@rt("/tasks")
def get(session, status: str = "Open"):
    return _guard(session, "tasks", lambda: views.tasks_list(status))


@rt("/contacts")
def get(session, q: str = ""):
    return _guard(session, "contacts", lambda: views.contacts_list(q, _owner(session)))


@rt("/organizations")
def get(session):
    return _guard(session, "organizations", lambda: views.orgs_list(_owner(session)))


@rt("/ai")
def get(session):
    body = (views._title("AI Assistant", "Chat lives in the right rail. Ask in plain English or use slash-commands."),
            byok.usage_banner(session),
            Div(NotStr(
                "<div class='card'><h3>What you can ask</h3>"
                "<ul style='line-height:1.8;'>"
                "<li>“What's the state of my pipeline?”</li>"
                "<li>“Which deals are closest to closing?”</li>"
                "<li>“Summarise our leads by status.”</li>"
                "<li>“Tell me about Northwind Labs.”</li></ul>"
                "<p style='color:var(--text-mute)'>Slash-commands resolve instantly without an API key: "
                "<code>/pipeline</code> <code>/deals</code> <code>/leads</code> <code>/tasks</code> "
                "<code>/kpi</code> <code>/org &lt;name&gt;</code> <code>/help</code></p></div>")))
    return _guard(session, "ai", body)


@rt("/guide")
def get(session):
    return _guard(session, "guide", _guide_body)


def _guide_body():
    return views._title("User Guide", "How to drive FastCRM"), Div(NotStr("""
<div class='card'><h3>Dashboard</h3><p>Headline KPIs, your pipeline funnel by stage,
the top open deals, and a live activity feed.</p></div>
<div class='card'><h3>Deals (Kanban)</h3><p>Every deal sits in a pipeline column from
<em>Qualification</em> to <em>Won</em>/<em>Lost</em>. Click a card to open the deal, with its
contact, tasks and full activity timeline.</p></div>
<div class='card'><h3>Leads</h3><p>Filter by status (New → Qualified → Junk), search by name
or company, and drill into any lead's activity.</p></div>
<div class='card'><h3>Tasks, Contacts, Organizations</h3><p>Track open work, browse people and the
companies they belong to, ranked by won value.</p></div>
<div class='card'><h3>AI Assistant</h3><p>The right rail chats over a live snapshot of your CRM.
Use plain English or slash-commands. Set <code>MODEL_PROVIDER</code> + an API key in
<code>.env</code> for free-form chat; slash-commands always work.</p></div>
"""))


# --- chat -------------------------------------------------------------------

@rt("/chat/new")
def get(session):
    session["thread"] = uuid.uuid4().hex
    return P("Ask about your pipeline, leads, deals or tasks — or tap a question below.",
             cls="chat-empty-hint")


@rt("/chat/stream")
async def post(session, message: str = "", thread_id: str = ""):
    if not _user(session):
        return Response("Unauthorized", status_code=401)
    message = (message or "").strip()
    if not message:
        return Response("No message", status_code=400)

    tid = thread_id or _thread(session)

    async def gen():
        with db.cursor() as conn:
            conn.execute(
                "INSERT INTO chat_messages(thread_id,role,content,created) VALUES(?,?,?,datetime('now'))",
                (tid, "user", message))
        full = []
        async for chunk in ai.stream_chat(message, session):
            # tee assistant tokens for persistence
            if chunk.startswith("data: "):
                try:
                    import json as _j
                    tok = _j.loads(chunk[6:]).get("token")
                    if tok:
                        full.append(tok)
                except Exception:
                    pass
            yield chunk
        with db.cursor() as conn:
            conn.execute(
                "INSERT INTO chat_messages(thread_id,role,content,created) VALUES(?,?,?,datetime('now'))",
                (tid, "assistant", "".join(full)))

    return StreamingResponse(gen(), media_type="text/event-stream")


# --- boot -------------------------------------------------------------------

def _ensure_db():
    if not db.db_exists() and access.demo_mode():
        logger.info("No database found — seeding synthetic data…")
        import seed
        seed.build()
    db.init_schema()  # create tables / apply column migrations


_ensure_db()

if __name__ == "__main__":
    logger.info("FastCRM on http://localhost:%s  (login %s)", PORT, VALID_EMAIL)
    serve(port=PORT, reload=os.getenv("FASTCRM_RELOAD", "0") == "1")
