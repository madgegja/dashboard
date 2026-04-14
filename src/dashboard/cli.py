"""Typer CLI for the personal dashboard."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .collectors import (
    digests_status,
    http_probe,
    llm_probe,
    llm_speed,
    sessions_today,
    systemd_status,
)

app = typer.Typer(help="Personal terminal dashboard for local infra and Claude Code state.")
console = Console()

DEFAULT_UNITS = ["gh-trends-mcp", "cloudflared", "caddy"]
DEFAULT_LLM_BASE = "http://172.24.0.1:4000/v1"
DEFAULT_PROJECTS_DIR = Path.home() / ".claude" / "projects"
DEFAULT_DIGESTS_DIR = Path.home() / "claude-projects" / "digests"
DEFAULT_PUBLIC_URLS = [
    "https://gh-trends.csy-p.com/mcp",
]


def _ok_mark(ok: bool) -> str:
    return "[green]●[/green]" if ok else "[red]○[/red]"


def _systemd_panel(units: list[str]) -> Panel:
    rows = systemd_status(units)
    table = Table.grid(padding=(0, 2))
    table.add_column()
    table.add_column(style="cyan")
    table.add_column()
    for r in rows:
        table.add_row(_ok_mark(r["ok"]), r["unit"], r["state"])
    return Panel(table, title="systemd", border_style="cyan")


def _llm_panel(base_url: str, model: str | None, speed: bool) -> Panel:
    info = llm_probe(base_url, model=model)
    table = Table.grid(padding=(0, 2))
    table.add_column()
    table.add_column()
    table.add_row(_ok_mark(info["ok"]), f"endpoint  {base_url}")
    if info.get("models"):
        table.add_row(" ", f"models    {', '.join(info['models'])}")
    if "model_loaded" in info:
        ml = info["model_loaded"]
        table.add_row(_ok_mark(ml), f"loaded    {model}{'' if ml else ' (NOT loaded)'}")
    if info.get("error"):
        table.add_row("[red]✗[/red]", info["error"])

    if speed and info["ok"] and model:
        s = llm_speed(base_url, model=model)
        if s["ok"]:
            table.add_row(
                "[green]●[/green]",
                f"speed     {s['tok_per_sec']} tok/s ({s['tokens_out']} tok in {s['latency_ms']}ms)",
            )
        else:
            table.add_row("[red]✗[/red]", f"speed     {s.get('error')}")
    return Panel(table, title="local LLM", border_style="magenta")


def _net_panel(urls: list[str]) -> Panel:
    table = Table.grid(padding=(0, 2))
    table.add_column()
    table.add_column()
    table.add_column(justify="right", style="dim")
    for url in urls:
        info = http_probe(url)
        table.add_row(
            _ok_mark(info["ok"]),
            f"{url}",
            f"{info['status']}  {info['latency_ms']}ms",
        )
    return Panel(table, title="public endpoints", border_style="blue")


def _sessions_panel(projects_dir: Path) -> Panel:
    s = sessions_today(projects_dir)
    if not s.get("ok"):
        return Panel(f"[yellow]{s.get('error')}[/yellow]", title="claude code (today)")
    table = Table.grid(padding=(0, 2))
    table.add_column()
    table.add_column(justify="right", style="bold")
    table.add_row("date", s["date"])
    table.add_row("sessions", f"{s['sessions']:,}")
    table.add_row("messages", f"{s['messages']:,}")
    table.add_row("input tok", f"{s['input']:,}")
    table.add_row("output tok", f"{s['output']:,}")
    table.add_row("cache read", f"{s['cache_read']:,}")
    table.add_row("cache create", f"{s['cache_create']:,}")
    table.add_row("[bold]total[/bold]", f"[bold]{s['total']:,}[/bold]")
    return Panel(table, title="claude code (today)", border_style="green")


def _digests_panel(digests_dir: Path) -> Panel:
    d = digests_status(digests_dir)
    if not d.get("ok"):
        return Panel(f"[yellow]{d.get('error')}[/yellow]", title="gh-trends digests")
    fresh = d.get("fresh")
    msg = f"snapshots: {d['count']}  ·  latest: {d['latest_date']}  {'[green](fresh)[/green]' if fresh else '[yellow](stale)[/yellow]'}"
    return Panel(msg, title="gh-trends digests", border_style="yellow")


@app.command()
def show(
    units: list[str] = typer.Option(DEFAULT_UNITS, "--unit", "-u", help="systemd units to check."),
    llm_base: str = typer.Option(DEFAULT_LLM_BASE, "--llm-base"),
    llm_model: str = typer.Option("darwin", "--llm-model", help="Model expected to be loaded."),
    speed: bool = typer.Option(False, "--speed", help="Measure local LLM tok/s with a tiny request."),
    projects_dir: Path = typer.Option(DEFAULT_PROJECTS_DIR, "--projects-dir"),
    digests_dir: Path = typer.Option(DEFAULT_DIGESTS_DIR, "--digests-dir"),
    public_urls: list[str] = typer.Option(DEFAULT_PUBLIC_URLS, "--public", help="Public endpoints to ping."),
) -> None:
    """Print a one-shot dashboard snapshot."""
    console.rule("[bold]Personal dashboard[/bold]")
    console.print(_systemd_panel(units))
    console.print(_llm_panel(llm_base, llm_model, speed))
    console.print(_net_panel(public_urls))
    console.print(_sessions_panel(projects_dir))
    console.print(_digests_panel(digests_dir))


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Bind host. Keep 127.0.0.1 so only Cloudflare Tunnel reaches this."),
    port: int = typer.Option(8002, "--port", "-p"),
) -> None:
    """Launch the FastAPI web dashboard (requires the [web] extras)."""
    try:
        import uvicorn
    except ImportError:
        console.print("[red]web extras missing. Install with: uv pip install -e '.[web]'[/red]")
        raise typer.Exit(code=1)
    from .web import app as fastapi_app

    uvicorn.run(fastapi_app, host=host, port=port, log_level="info")


@app.command()
def version() -> None:
    from . import __version__
    console.print(f"dashboard {__version__}")


if __name__ == "__main__":
    app()
