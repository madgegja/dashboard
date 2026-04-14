# dashboard

One-shot terminal dashboard for personal local infra: systemd units, local LLM proxy, public MCP endpoints, today's Claude Code session usage, and gh-trends digest freshness.

## Install

```bash
cd /home/jooyu/dashboard
uv venv && source .venv/bin/activate
uv pip install -e '.[dev]'
```

## Use

```bash
dashboard show                       # default snapshot
dashboard show --speed               # also benchmark local LLM tok/s
dashboard show --llm-model gemma4    # check which model is currently loaded
```

Run via cron or watch:

```bash
watch -n 5 dashboard show
```

## Sources (all local, no external collectors)

- **systemd**: `systemctl is-active <unit>` for `gh-trends-mcp`, `cloudflared`, `caddy`
- **local LLM**: `GET {base}/v1/models` + optional tiny `chat/completions` for tok/s
- **public endpoints**: HTTP HEAD/GET against the public MCP URL via Cloudflare Tunnel
- **claude code (today)**: parses `~/.claude/projects/**/*.jsonl` for assistant `usage` blocks dated today
- **digests**: counts `~/claude-projects/digests/*.json`, reports latest date and freshness

## Config

All toggles are CLI flags. No config file. Edit defaults in `cli.py` or override per-call.
