"""FastCRM 3-pane layout: top bar, left nav, center work area, right AI rail.

Server-rendered with FastHTML FT components. All interactivity is HTMX +
a little vanilla JS for the streaming chat (no JS framework).
"""
from __future__ import annotations

from fasthtml.common import (
    Div, H1, H3, H4, P, Span, A, Button, Form, Input, Title, Link,
    Script, Style, NotStr,
)

# FastCRM palette — indigo primary, emerald "won", rose "lost".
LAYOUT_CSS = """
:root{
  --bg:#f5f6fb; --surface:#ffffff; --surface-2:#eef0f8; --border:#e1e4f0;
  --text:#1b2236; --text-dim:#525a72; --text-mute:#8b93ac;
  --accent:#4f46e5; --accent-hover:#4338ca; --accent-light:#e7e6fb;
  --won:#16a34a; --won-light:#dcfce7; --lost:#e11d48; --lost-light:#ffe4e6;
  --warn:#d97706;
}
[data-theme="dark"]{
  --bg:#0f1421; --surface:#161c2b; --surface-2:#1e2536; --border:#2b3347;
  --text:#e6e9f2; --text-dim:#aab3c8; --text-mute:#7f89a1;
  --accent:#7c7bf5; --accent-hover:#9a99ff; --accent-light:#272b52;
  --won:#34d399; --won-light:#12341f; --lost:#fb7185; --lost-light:#3a1520;
  --warn:#f59e0b;
}
*{box-sizing:border-box;}
html,body{margin:0;padding:0;height:100%;background:var(--bg);color:var(--text);
  font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-size:14px;}
a{color:var(--accent);text-decoration:none;} a:hover{text-decoration:underline;}

.app{display:grid;grid-template-columns:230px 1fr var(--rail,340px);
  grid-template-rows:52px 1fr;grid-template-areas:"top top top" "left center right";
  height:100vh;overflow:hidden;transition:grid-template-columns .18s ease;}
.app.right-expanded{--rail:clamp(420px,42vw,720px);}
.app.right-collapsed{--rail:0px;}
.app.right-collapsed .right-pane{display:none;}
#copilot-reopen{position:fixed;right:0;bottom:26px;display:none;align-items:center;gap:6px;
  cursor:pointer;z-index:60;background:var(--accent);color:#fff;font-size:13px;font-weight:600;
  padding:9px 14px;border-radius:8px 0 0 8px;box-shadow:0 2px 10px rgba(0,0,0,.18);}
.app.right-collapsed #copilot-reopen{display:inline-flex;}
.copilot-min,.copilot-exp{cursor:pointer;border:1px solid var(--border);background:var(--surface);
  border-radius:6px;padding:4px 9px;font-size:13px;line-height:1;color:var(--text-mute);}
.copilot-min:hover,.copilot-exp:hover{background:var(--surface-2);color:var(--accent);}

.topbar{grid-area:top;display:flex;align-items:center;justify-content:space-between;
  padding:0 20px;background:var(--surface);border-bottom:1px solid var(--border);}
.brand{font-weight:700;letter-spacing:.3px;display:flex;align-items:center;gap:8px;font-size:16px;}
.brand-dot{width:11px;height:11px;background:var(--accent);border-radius:3px;transform:rotate(45deg);display:inline-block;}
.env-pill{background:var(--accent-light);color:var(--accent-hover);padding:3px 10px;border-radius:999px;
  font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;}
.topbar .actions{display:flex;gap:10px;align-items:center;}

.left-pane{grid-area:left;background:var(--surface);border-right:1px solid var(--border);
  padding:12px 0;overflow-y:auto;}
.nav-section{margin-bottom:14px;}
.nav-section h4{margin:6px 16px 4px;font-size:11px;text-transform:uppercase;letter-spacing:.8px;
  color:var(--text-mute);font-weight:700;}
.nav-item{display:flex;align-items:center;gap:9px;padding:8px 16px;color:var(--text-dim);
  cursor:pointer;border-left:3px solid transparent;}
.nav-item:hover{background:var(--surface-2);color:var(--text);text-decoration:none;}
.nav-item.active{background:var(--accent-light);color:var(--accent-hover);border-left-color:var(--accent);font-weight:600;}
.nav-icon{width:18px;display:inline-block;text-align:center;}

.center-pane{grid-area:center;overflow-y:auto;padding:20px 24px;}
.page-title{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px;}
.page-title h1{margin:0;font-size:22px;font-weight:700;}
.page-title .sub{color:var(--text-mute);font-size:13px;margin-top:3px;}

.kpi-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:20px;}
.kpi{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:14px 16px;
  position:relative;overflow:hidden;}
.kpi .label{font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:var(--text-mute);font-weight:600;}
.kpi .value{font-size:25px;font-weight:700;margin-top:4px;color:var(--text);}
.kpi .trend{font-size:12px;color:var(--text-mute);margin-top:2px;}
.kpi::after{content:'';position:absolute;top:0;right:0;bottom:0;width:4px;background:var(--accent);}
.kpi.won::after{background:var(--won);} .kpi.warn::after{background:var(--warn);}

.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:16px 18px;margin-bottom:16px;}
.card-header{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;}
.card-header h3{margin:0;font-size:15px;font-weight:700;}
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:16px;}

table.tbl{width:100%;border-collapse:collapse;font-size:13px;}
table.tbl th{text-align:left;padding:8px 10px;background:var(--surface-2);color:var(--text-dim);
  font-weight:600;border-bottom:1px solid var(--border);}
table.tbl td{padding:8px 10px;border-bottom:1px solid var(--border);}
table.tbl tr:last-child td{border-bottom:0;}
table.tbl tr:hover td{background:var(--surface-2);}

.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:600;
  background:var(--surface-2);color:var(--text-dim);white-space:nowrap;}
.pill.new{background:#dbeafe;color:#1d4ed8;}
.pill.contacted{background:#e0e7ff;color:#4338ca;}
.pill.nurture{background:#fef3c7;color:#92400e;}
.pill.qualified{background:var(--won-light);color:#166534;}
.pill.unqualified{background:#f1f5f9;color:#475569;}
.pill.junk{background:var(--lost-light);color:#9f1239;}
.pill.won{background:var(--won-light);color:#166534;}
.pill.lost{background:var(--lost-light);color:#9f1239;}
.pill.high{background:var(--lost-light);color:#9f1239;}
.pill.medium{background:#fef3c7;color:#92400e;}
.pill.low{background:#f1f5f9;color:#475569;}
.pill.done{background:var(--won-light);color:#166534;}
.pill.todo,.pill.backlog{background:#f1f5f9;color:#475569;}
.pill.in.progress,.pill.inprogress{background:#dbeafe;color:#1d4ed8;}

/* kanban */
.kanban{display:flex;gap:12px;overflow-x:auto;padding-bottom:8px;align-items:flex-start;}
.kan-col{flex:0 0 252px;background:var(--surface-2);border:1px solid var(--border);border-radius:10px;
  display:flex;flex-direction:column;max-height:calc(100vh - 220px);}
.kan-head{padding:10px 12px;font-weight:700;font-size:13px;display:flex;justify-content:space-between;
  align-items:center;border-bottom:1px solid var(--border);position:sticky;top:0;background:var(--surface-2);border-radius:10px 10px 0 0;}
.kan-head .cnt{font-size:11px;color:var(--text-mute);font-weight:600;}
.kan-head .stage-dot{width:8px;height:8px;border-radius:50%;display:inline-block;margin-right:6px;}
.kan-body{padding:8px;overflow-y:auto;display:flex;flex-direction:column;gap:8px;}
.kan-card{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:10px 12px;
  cursor:pointer;display:block;color:var(--text);}
.kan-card:hover{border-color:var(--accent);text-decoration:none;box-shadow:0 2px 8px rgba(79,70,229,.1);}
.kan-card .org{font-weight:600;font-size:13px;}
.kan-card .val{color:var(--accent-hover);font-weight:700;font-size:14px;margin-top:3px;}
.kan-card .meta{color:var(--text-mute);font-size:11.5px;margin-top:4px;display:flex;justify-content:space-between;}

/* funnel bars */
.funnel-row{display:grid;grid-template-columns:140px 1fr 90px;align-items:center;gap:10px;margin-bottom:7px;font-size:13px;}
.funnel-bar{height:18px;border-radius:5px;background:var(--accent);min-width:2px;}
.funnel-row .v{text-align:right;color:var(--text-dim);font-variant-numeric:tabular-nums;}

/* detail */
.detail-grid{display:grid;grid-template-columns:1fr 300px;gap:16px;}
.kv{display:grid;grid-template-columns:130px 1fr;gap:6px 12px;font-size:13px;}
.kv .k{color:var(--text-mute);}
.timeline{list-style:none;padding:0;margin:0;}
.timeline li{padding:10px 0 10px 22px;border-left:2px solid var(--border);position:relative;margin-left:4px;}
.timeline li::before{content:'';position:absolute;left:-6px;top:13px;width:10px;height:10px;border-radius:50%;
  background:var(--accent);border:2px solid var(--surface);}
.timeline .when{color:var(--text-mute);font-size:11.5px;}
.timeline .kind{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--accent-hover);font-weight:600;}

.seg{display:inline-flex;gap:6px;margin-bottom:14px;flex-wrap:wrap;}
.seg a{padding:6px 12px;border:1px solid var(--border);border-radius:8px;color:var(--text-dim);
  background:var(--surface);font-size:13px;}
.seg a.active{background:var(--accent);color:#fff;border-color:var(--accent);}

.btn{padding:6px 12px;border-radius:6px;border:1px solid var(--border);background:var(--surface);
  color:var(--text);cursor:pointer;font-size:13px;}
.btn:hover{background:var(--surface-2);}
.btn.primary{background:var(--accent);color:#fff;border-color:var(--accent);}
.btn.primary:hover{background:var(--accent-hover);}
.toolbar{display:flex;gap:10px;align-items:center;margin-bottom:14px;flex-wrap:wrap;}
.toolbar input[type=search]{padding:8px 12px;border:1px solid var(--border);border-radius:8px;font-size:13px;min-width:240px;}
.btn.sm{padding:4px 9px;font-size:12px;}
.stage-mover{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:6px;}
.stage-mover .btn.sm{font-size:11px;padding:4px 8px;}
.stage-mover .btn.sm:disabled{opacity:1;cursor:default;}
.inline-form{display:flex;gap:8px;align-items:center;}
.inline-form input,.inline-form select{padding:7px 10px;border:1px solid var(--border);border-radius:8px;font-size:13px;}
.mini-select{padding:3px 6px;border:1px solid var(--border);border-radius:6px;font-size:12px;background:var(--surface);}
.filter-select{padding:7px 10px;border:1px solid var(--border);border-radius:8px;font-size:13px;background:var(--surface);}
.sv-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px;}
.sv-label{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--text-mute);font-weight:600;}
.sv-chip{display:inline-flex;align-items:center;border:1px solid var(--border);border-radius:999px;overflow:hidden;background:var(--surface);}
.sv-chip-link{padding:4px 10px;font-size:12.5px;color:var(--text-dim);}
.sv-chip-link:hover{background:var(--surface-2);text-decoration:none;}
.sv-chip-link.active{background:var(--accent);color:#fff;}
.sv-chip-del{padding:4px 8px;font-size:11px;color:var(--text-mute);border-left:1px solid var(--border);}
.sv-chip-del:hover{background:var(--danger,#dc2626);color:#fff;text-decoration:none;}

/* login */
.login-wrap{height:100vh;display:flex;align-items:center;justify-content:center;
  background:linear-gradient(135deg,#eef0fb 0%,#e7e6fb 100%);}
.login-card{background:#fff;padding:36px 40px;border-radius:14px;width:360px;box-shadow:0 20px 40px rgba(15,23,42,.08);}
.login-card h1{margin:0 0 4px;font-size:22px;}
.login-card p{margin:0 0 20px;color:var(--text-mute);font-size:13px;}
.login-card input{width:100%;padding:10px 12px;border:1px solid var(--border);border-radius:8px;margin-bottom:10px;font-size:14px;}
.login-card button{width:100%;padding:10px;font-weight:600;}
.login-card .error{color:var(--lost);font-size:12px;margin:6px 0;}
.login-card .hint{font-size:11.5px;color:var(--text-mute);margin-top:10px;text-align:center;}

/* right rail / chat */
.right-pane{grid-area:right;background:var(--surface);border-left:1px solid var(--border);
  display:flex;flex-direction:column;overflow:hidden;}
.right-header{padding:12px 16px;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;}
.right-header h3{margin:0;font-size:14px;font-weight:700;}
.right-header .tabs{display:flex;gap:6px;}
.chat-body{flex:1;overflow-y:auto;padding:14px 16px;display:flex;flex-direction:column;gap:12px;}
.msg{max-width:90%;padding:10px 14px;border-radius:12px;font-size:13px;line-height:1.55;overflow-wrap:anywhere;}
.msg.user{background:var(--accent);color:#fff;align-self:flex-end;border-bottom-right-radius:3px;white-space:pre-wrap;}
.msg.assistant{background:var(--surface-2);border:1px solid var(--border);color:var(--text);align-self:flex-start;border-bottom-left-radius:3px;}
.msg.system{background:#fef3c7;color:#92400e;align-self:stretch;font-style:italic;font-size:12px;}
.msg code{background:rgba(0,0,0,.06);padding:1px 4px;border-radius:3px;font-size:12px;}
.msg pre{background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:8px;font-size:12px;white-space:pre-wrap;}
.msg table{width:100%;table-layout:fixed;font-size:11.5px;border-collapse:collapse;border:1px solid var(--border);margin:6px 0;}
.msg th{background:var(--text);color:#fff;font-size:10.5px;text-transform:uppercase;}
.msg th,.msg td{text-align:left;padding:5px 7px;border:1px solid var(--border);overflow-wrap:anywhere;}
.msg tbody tr:nth-child(even) td{background:var(--surface-2);}
.chat-input{border-top:1px solid var(--border);padding:10px;background:var(--surface);}
.chat-input-row{display:flex;gap:8px;align-items:stretch;}
.chat-input-row input{flex:1;min-width:0;padding:10px 12px;border:1px solid var(--border);border-radius:8px;font-size:13px;outline:none;}
.chat-input-row input:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-light);}
.chat-send-btn{display:inline-flex;align-items:center;background:var(--accent);color:#fff;border:none;border-radius:8px;
  padding:0 16px;font-weight:600;font-size:13px;cursor:pointer;}
.chat-send-btn:hover{background:var(--accent-hover);} .chat-send-btn:disabled{background:var(--text-mute);cursor:not-allowed;}
.chat-empty-hint{color:var(--text-mute);font-size:12.5px;line-height:1.5;text-align:center;padding:18px 14px;}
.sample-cards{padding:.4rem 1rem .8rem;background:var(--surface);border-top:1px solid var(--border);}
.sample-cards-label{display:inline-block;font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:.12em;color:var(--text-mute);margin-bottom:6px;}
.sample-card{display:flex;align-items:center;gap:8px;background:var(--bg);border:1px solid var(--border);padding:9px 12px;
  border-radius:10px;font-size:12.5px;cursor:pointer;color:var(--text-dim);width:100%;text-align:left;line-height:1.35;margin-bottom:6px;font-family:inherit;}
.sample-card::before{content:"💬";flex-shrink:0;}
.sample-card:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-light);}
.thinking-indicator{display:flex;align-items:center;gap:8px;padding:6px 14px;font-size:12.5px;color:var(--text-mute);align-self:flex-start;}
.thinking-indicator .dot{width:8px;height:8px;border-radius:50%;background:var(--accent);animation:pulse 1.2s ease-in-out infinite;}
@keyframes pulse{0%,100%{opacity:.35;transform:scale(.85);}50%{opacity:1;transform:scale(1.1);}}
.callout{background:var(--accent-light);border:1px solid var(--border);border-left:4px solid var(--accent);
  color:var(--accent-hover);padding:12px 16px;border-radius:8px;margin-bottom:18px;font-size:13px;line-height:1.55;}

/* theme toggle */
.theme-toggle{font-size:14px;line-height:1;padding:6px 10px;min-width:36px;text-align:center;}
.theme-toggle:hover{border-color:var(--accent);color:var(--accent);}

/* dark theme: things that carry literal light colours */
[data-theme="dark"] input,[data-theme="dark"] select,[data-theme="dark"] textarea{
  background:var(--surface-2);color:var(--text);border-color:var(--border);}
[data-theme="dark"] input::placeholder,[data-theme="dark"] textarea::placeholder{color:var(--text-mute);}
[data-theme="dark"] .pill.new,[data-theme="dark"] .pill.in.progress,[data-theme="dark"] .pill.inprogress{background:#1e3a5f;color:#93c5fd;}
[data-theme="dark"] .pill.contacted{background:#2c2f63;color:#a5b4fc;}
[data-theme="dark"] .pill.nurture,[data-theme="dark"] .pill.medium{background:#3d2f10;color:#fcd34d;}
[data-theme="dark"] .pill.unqualified,[data-theme="dark"] .pill.low,
[data-theme="dark"] .pill.todo,[data-theme="dark"] .pill.backlog{background:#242b3b;color:#9aa5bb;}
[data-theme="dark"] .pill.qualified,[data-theme="dark"] .pill.won,[data-theme="dark"] .pill.done{background:#12341f;color:#6ee7b7;}
[data-theme="dark"] .pill.junk,[data-theme="dark"] .pill.lost,[data-theme="dark"] .pill.high{background:#3a1520;color:#fda4af;}
[data-theme="dark"] .msg.system{background:#3d2f10;color:#fcd34d;}
[data-theme="dark"] .msg code{background:rgba(255,255,255,.1);}
[data-theme="dark"] .msg th{background:#242b3b;color:var(--text);}
[data-theme="dark"] .login-wrap{background:linear-gradient(135deg,#0f1421 0%,#1a1f3a 100%);}
[data-theme="dark"] .login-card{background:var(--surface);color:var(--text);box-shadow:0 20px 40px rgba(0,0,0,.5);}
"""

STAGE_COLORS = {
    "Qualification": "#6366f1", "Demo/Making": "#8b5cf6", "Proposal/Quotation": "#0ea5e9",
    "Negotiation": "#f59e0b", "Ready to Close": "#14b8a6", "Won": "#16a34a", "Lost": "#e11d48",
}

NAV_ITEMS = [
    ("OVERVIEW", [
        ("dashboard", "Dashboard", "📊", "/"),
        ("ai", "AI Assistant", "🤖", "/ai"),
    ]),
    ("SALES", [
        ("deals", "Deals (Kanban)", "💼", "/deals"),
        ("leads", "Leads", "🎯", "/leads"),
        ("tasks", "Tasks", "✅", "/tasks"),
    ]),
    ("RELATIONSHIPS", [
        ("contacts", "Contacts", "👥", "/contacts"),
        ("organizations", "Organizations", "🏢", "/organizations"),
    ]),
    ("HELP", [
        ("guide", "User Guide", "📖", "/guide"),
        ("developers", "Developers", "⌘", "/developers"),
    ]),
]

SAMPLE_QUESTIONS = [
    "What's in my pipeline right now?",
    "Which deals are closest to closing?",
    "How many new leads do we have?",
]

# Runs before first paint so a stored choice does not flash the light theme.
THEME_INIT_JS = """
(function(){try{var t=localStorage.getItem('crmTheme');
  if(t==='dark'||t==='light')document.documentElement.setAttribute('data-theme',t);}catch(e){}})();
"""


def topbar(env: str, user_email: str | None):
    right = Div(
        Button(NotStr("&laquo; Chat"), id="copilot-topbar-toggle", cls="btn",
               onclick="toggleCopilot()", title="Show / hide the AI assistant") if user_email else None,
        Span(env, cls="env-pill"),
        Span(user_email or "", style="color:var(--text-mute);font-size:12px;") if user_email else None,
        Button("🌙", id="theme-toggle", cls="btn theme-toggle", onclick="toggleTheme()",
               title="Switch between dark and light theme", **{"aria-label": "Switch between dark and light theme"}),
        A("Logout", href="/logout", cls="btn") if user_email else None,
        cls="actions",
    )
    return Div(
        Div(Span(cls="brand-dot"),
            Span("Fast", style="font-weight:800;"),
            Span("CRM", style="color:var(--accent);font-weight:700;letter-spacing:1px;"),
            cls="brand"),
        right, cls="topbar",
    )


def left_pane(active: str):
    sections = []
    for name, items in NAV_ITEMS:
        links = [A(Span(icon, cls="nav-icon"), Span(label), href=href,
                   cls=f"nav-item {'active' if active == key else ''}")
                 for key, label, icon, href in items]
        sections.append(Div(H4(name), *links, cls="nav-section"))
    return Div(*sections, cls="left-pane")


def _sample_cards():
    cards = [Button(Span(q), cls="sample-card", onclick=f"fillChat({q!r});sendMessage(null);", title=q)
             for q in SAMPLE_QUESTIONS]
    return Div(Div(Span("Try asking:", cls="sample-cards-label")),
               Div(*cards), cls="sample-cards")


def right_pane_chat(thread_id: str):
    return Div(
        Div(H3("AI Assistant"),
            Div(Button("New", cls="btn", hx_get="/chat/new", hx_target="#chat-body",
                       hx_swap="innerHTML", title="Start new thread"),
                Button(NotStr("&laquo;"), id="copilot-exp-btn", cls="copilot-exp",
                       onclick="toggleExpand()", title="Expand / shrink"),
                Button(NotStr("&rsaquo;"), cls="copilot-min", onclick="toggleCopilot()",
                       title="Minimise"),
                cls="tabs"),
            cls="right-header"),
        Div(
            Div(P("Ask about your pipeline, leads, deals or tasks — or tap a question below.",
                  cls="chat-empty-hint"), id="chat-body", cls="chat-body"),
            Form(
                Input(type="hidden", name="thread_id", value=thread_id, id="thread-id"),
                Div(Input(type="text", name="message", id="chat-input",
                          placeholder="Ask a question or /pipeline /leads /help …", autocomplete="off"),
                    Button("Send", type="submit", cls="chat-send-btn", id="chat-send-btn"),
                    cls="chat-input-row"),
                onsubmit="return streamChat(event)", cls="chat-input"),
            _sample_cards(),
            style="display:flex;flex-direction:column;flex:1;overflow:hidden;"),
        cls="right-pane",
    )


def page(active: str, env: str, user_email: str, thread_id: str, *content, right_override=None):
    right = right_override if right_override is not None else right_pane_chat(thread_id)
    return (
        Script(THEME_INIT_JS),
        Title("FastCRM"),
        Link(rel="icon", type="image/svg+xml", href="/static/favicon.svg"),
        Script(src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"),
        Style(LAYOUT_CSS),
        Div(topbar(env, user_email), left_pane(active),
            Div(*content, cls="center-pane"), right,
            Div(NotStr("&lsaquo; AI Assistant"), id="copilot-reopen",
                onclick="toggleCopilot()", title="Show assistant"),
            cls="app"),
        Script(LAYOUT_JS),
    )


def kpi_card(label, value, trend="", won=False, warn=False):
    cls = "kpi" + (" won" if won else "") + (" warn" if warn else "")
    val = f"{value:,}" if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)
    return Div(Div(label, cls="label"), Div(val, cls="value"),
               Div(trend, cls="trend") if trend else None, cls=cls)


def money(v) -> str:
    v = v or 0
    if v >= 1_000_000:
        return f"£{v/1_000_000:.2f}M"
    if v >= 1_000:
        return f"£{v/1_000:.0f}k"
    return f"£{v:,.0f}"


LAYOUT_JS = """
function _themeNow(){return document.documentElement.getAttribute('data-theme')==='dark'?'dark':'light';}
function _paintTheme(){var b=document.getElementById('theme-toggle');if(!b)return;
  var d=_themeNow()==='dark';b.textContent=d?'\\u2600':'\\uD83C\\uDF19';
  b.title=d?'Switch to light theme':'Switch to dark theme';b.setAttribute('aria-label',b.title);}
function toggleTheme(){var next=_themeNow()==='dark'?'light':'dark';
  document.documentElement.setAttribute('data-theme',next);
  try{localStorage.setItem('crmTheme',next);}catch(e){}_paintTheme();}
function _sync(){var app=document.querySelector('.app');if(!app)return;
  var ex=app.classList.contains('right-expanded'),col=app.classList.contains('right-collapsed');
  var eb=document.getElementById('copilot-exp-btn');if(eb){eb.innerHTML=ex?'\\u00BB':'\\u00AB';}
  var tb=document.getElementById('copilot-topbar-toggle');if(tb){tb.innerHTML=col?'\\u00AB Chat':'Chat \\u203A';}}
function toggleCopilot(){var app=document.querySelector('.app');if(!app)return;
  app.classList.toggle('right-collapsed');if(app.classList.contains('right-collapsed'))app.classList.remove('right-expanded');
  try{localStorage.setItem('crmCollapsed',app.classList.contains('right-collapsed')?'1':'0');}catch(e){}_sync();}
function toggleExpand(){var app=document.querySelector('.app');if(!app)return;
  app.classList.remove('right-collapsed');app.classList.toggle('right-expanded');
  try{localStorage.setItem('crmExpanded',app.classList.contains('right-expanded')?'1':'0');localStorage.setItem('crmCollapsed','0');}catch(e){}_sync();}
(function(){try{var app=document.querySelector('.app');if(!app)return;
  if(localStorage.getItem('crmCollapsed')==='1')app.classList.add('right-collapsed');
  else if(localStorage.getItem('crmExpanded')==='1')app.classList.add('right-expanded');}catch(e){}})();
document.addEventListener('DOMContentLoaded',function(){_sync();_paintTheme();});
function fillChat(t){var el=document.getElementById('chat-input');if(el){el.value=t;el.focus();}}
function sendMessage(ev){return streamChat(ev);}
var _streaming=false,_thinker=null;
function _esc(s){var d=document.createElement('div');d.textContent=s;return d.innerHTML;}
function _md(t){try{return marked.parse(t);}catch(e){return _esc(t);}}
function _scroll(){var cb=document.getElementById('chat-body');if(cb)cb.scrollTop=cb.scrollHeight;}
function addBubble(role,html){var cb=document.getElementById('chat-body');if(!cb)return null;
  var h=cb.querySelector('.chat-empty-hint');if(h)h.style.display='none';
  var d=document.createElement('div');d.className='msg '+role;d.innerHTML=html||'';cb.appendChild(d);_scroll();return d;}
function showThinking(){var cb=document.getElementById('chat-body');if(!cb)return;
  _thinker={t:Date.now(),el:document.createElement('div')};_thinker.el.className='thinking-indicator';
  _thinker.el.innerHTML='<span class="dot"></span> Thinking…';cb.appendChild(_thinker.el);_scroll();}
function hideThinking(){if(_thinker){if(_thinker.el.parentNode)_thinker.el.parentNode.removeChild(_thinker.el);_thinker=null;}}
async function streamChat(ev){if(ev&&ev.preventDefault)ev.preventDefault();if(_streaming)return false;
  var input=document.getElementById('chat-input');var msg=input?input.value.trim():'';if(!msg)return false;
  _streaming=true;var btn=document.getElementById('chat-send-btn');if(btn)btn.disabled=true;
  addBubble('user',_esc(msg));input.value='';
  var tid=(document.getElementById('thread-id')||{}).value||'';var bubble=null,acc='';showThinking();
  try{var resp=await fetch('/chat/stream',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},
    body:new URLSearchParams({message:msg,thread_id:tid})});
    if(!resp.ok){hideThinking();addBubble('assistant','Error: '+resp.status);_streaming=false;if(btn)btn.disabled=false;return false;}
    var reader=resp.body.getReader(),dec=new TextDecoder(),buf='';
    while(true){var r=await reader.read();if(r.done)break;buf+=dec.decode(r.value,{stream:true});
      var idx;while((idx=buf.indexOf('\\n\\n'))!==-1){var raw=buf.slice(0,idx);buf=buf.slice(idx+2);
        if(raw.indexOf('data: ')!==0)continue;var p={};try{p=JSON.parse(raw.slice(6));}catch(e){}
        if(p.token){if(acc===''){hideThinking();bubble=addBubble('assistant','');}acc+=p.token;bubble.innerHTML=_md(acc);_scroll();}
        else if(p.error){hideThinking();addBubble('assistant','⚠ '+p.error);}}}
  }catch(e){hideThinking();addBubble('assistant','⚠ '+e);}
  hideThinking();_streaming=false;if(btn)btn.disabled=false;return false;}
document.body.addEventListener('htmx:afterSwap',function(){_scroll();});
"""
