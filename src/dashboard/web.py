"""FastAPI wrapper exposing the dashboard over HTTP.

Auth is intentionally NOT handled here — Cloudflare Access fronts this app
at the edge. The service only binds to 127.0.0.1 so it's not reachable
except through the Cloudflare Tunnel.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

from .collectors import (
    digests_status,
    http_probe,
    llm_probe,
    llm_speed,
    sessions_today,
    systemd_status,
)

DEFAULT_UNITS = os.environ.get(
    "DASHBOARD_UNITS", "gh-trends-mcp,cloudflared,caddy"
).split(",")
DEFAULT_LLM_BASE = os.environ.get("DASHBOARD_LLM_BASE", "http://172.24.0.1:4000/v1")
DEFAULT_LLM_MODEL = os.environ.get("DASHBOARD_LLM_MODEL", "darwin")
DEFAULT_PROJECTS_DIR = Path(
    os.environ.get("DASHBOARD_PROJECTS_DIR", str(Path.home() / ".claude" / "projects"))
)
DEFAULT_DIGESTS_DIR = Path(
    os.environ.get(
        "DASHBOARD_DIGESTS_DIR", str(Path.home() / "claude-projects" / "digests")
    )
)
DEFAULT_PUBLIC_URLS = [
    u.strip()
    for u in os.environ.get(
        "DASHBOARD_PUBLIC_URLS", "https://gh-trends.csy-p.com/mcp"
    ).split(",")
    if u.strip()
]
ENABLE_SPEED = os.environ.get("DASHBOARD_SPEED", "0") == "1"

app = FastAPI(title="Personal dashboard", docs_url=None, redoc_url=None)


def _collect() -> dict[str, Any]:
    systemd = systemd_status(DEFAULT_UNITS)
    llm = llm_probe(DEFAULT_LLM_BASE, model=DEFAULT_LLM_MODEL)
    if ENABLE_SPEED and llm.get("ok") and DEFAULT_LLM_MODEL:
        llm["speed"] = llm_speed(DEFAULT_LLM_BASE, model=DEFAULT_LLM_MODEL)
    public = [http_probe(u) for u in DEFAULT_PUBLIC_URLS]
    sess = sessions_today(DEFAULT_PROJECTS_DIR)
    digests = digests_status(DEFAULT_DIGESTS_DIR)
    return {
        "systemd": systemd,
        "llm": llm,
        "public": public,
        "sessions": sess,
        "digests": digests,
    }


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/api/status")
def status_json() -> JSONResponse:
    return JSONResponse(_collect())


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    data = _collect()
    return HTMLResponse(_render_html(data))


def _dot(ok: bool) -> str:
    color = "#22c55e" if ok else "#ef4444"
    return f'<span style="color:{color}">●</span>'


def _fmt_int(n: int | None) -> str:
    return f"{int(n):,}" if n is not None else "—"


def _render_html(data: dict[str, Any]) -> str:
    # systemd
    systemd_rows = "".join(
        f"<tr><td>{_dot(r['ok'])}</td><td>{r['unit']}</td><td>{r['state']}</td></tr>"
        for r in data["systemd"]
    )

    # llm
    llm = data["llm"]
    llm_rows = [
        f"<tr><td>{_dot(llm['ok'])}</td><td>endpoint</td><td>{DEFAULT_LLM_BASE}</td></tr>"
    ]
    if llm.get("models"):
        llm_rows.append(
            f"<tr><td>·</td><td>models</td><td>{', '.join(llm['models'])}</td></tr>"
        )
    if "model_loaded" in llm:
        llm_rows.append(
            f"<tr><td>{_dot(llm['model_loaded'])}</td><td>loaded</td>"
            f"<td>{DEFAULT_LLM_MODEL}{'' if llm['model_loaded'] else ' (NOT loaded)'}</td></tr>"
        )
    if llm.get("error"):
        llm_rows.append(f"<tr><td>✗</td><td>error</td><td>{llm['error']}</td></tr>")
    if "speed" in llm and llm["speed"].get("ok"):
        s = llm["speed"]
        llm_rows.append(
            f"<tr><td>●</td><td>speed</td><td>{s['tok_per_sec']} tok/s "
            f"({s['tokens_out']} tok / {s['latency_ms']}ms)</td></tr>"
        )

    # public
    public_rows = "".join(
        f"<tr><td>{_dot(p['ok'])}</td><td>{p['url']}</td>"
        f"<td>{p['status']} · {p['latency_ms']}ms</td></tr>"
        for p in data["public"]
    )

    # sessions
    s = data["sessions"]
    if s.get("ok"):
        sess_rows = "".join(
            f"<tr><td>{k}</td><td style='text-align:right'>{v}</td></tr>"
            for k, v in [
                ("date", s["date"]),
                ("sessions", _fmt_int(s["sessions"])),
                ("messages", _fmt_int(s["messages"])),
                ("input", _fmt_int(s["input"])),
                ("output", _fmt_int(s["output"])),
                ("cache read", _fmt_int(s["cache_read"])),
                ("cache create", _fmt_int(s["cache_create"])),
                ("<b>total</b>", f"<b>{_fmt_int(s['total'])}</b>"),
            ]
        )
    else:
        sess_rows = f"<tr><td colspan=2>{s.get('error', 'n/a')}</td></tr>"

    # digests
    d = data["digests"]
    if d.get("ok"):
        fresh_txt = (
            '<span style="color:#22c55e">fresh</span>'
            if d.get("fresh")
            else '<span style="color:#eab308">stale</span>'
        )
        digests_html = (
            f"snapshots: <b>{d['count']}</b> · latest: <b>{d['latest_date']}</b> · {fresh_txt}"
        )
    else:
        digests_html = d.get("error", "n/a")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="30">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dashboard</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    background: #0b0d10; color: #e5e7eb;
    margin: 0; padding: 1.5rem;
    max-width: 960px; margin-inline: auto;
  }}
  h1 {{ font-size: 1.1rem; letter-spacing: 0.05em; text-transform: uppercase;
       color: #94a3b8; margin: 0 0 1.25rem 0; }}
  section {{ background: #111418; border: 1px solid #1f2937;
           border-radius: 10px; padding: 1rem 1.25rem; margin-bottom: 1rem; }}
  section h2 {{ font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.1em;
              color: #64748b; margin: 0 0 0.75rem 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
  td {{ padding: 0.2rem 0.4rem; vertical-align: top; }}
  td:first-child {{ width: 1.2rem; }}
  footer {{ color: #475569; font-size: 0.75rem; margin-top: 1.5rem; text-align: right; }}
</style>
</head>
<body>
<h1>personal dashboard</h1>

<section>
  <h2>systemd</h2>
  <table>{systemd_rows}</table>
</section>

<section>
  <h2>local LLM</h2>
  <table>{''.join(llm_rows)}</table>
</section>

<section>
  <h2>public endpoints</h2>
  <table>{public_rows}</table>
</section>

<section>
  <h2>claude code (today)</h2>
  <table>{sess_rows}</table>
</section>

<section>
  <h2>gh-trends digests</h2>
  <div>{digests_html}</div>
</section>

<footer>auto-refresh every 30s · <a href="/api/status" style="color:#64748b">json</a></footer>
</body>
</html>
"""
