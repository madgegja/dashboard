"""Status collectors. Each returns plain dict[str, str | int | float | bool]."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx


def systemd_status(units: list[str]) -> list[dict]:
    """Return is-active status for each systemd unit.

    Uses `systemctl --user is-active` if available, falls back to system bus.
    """
    out: list[dict] = []
    if not shutil.which("systemctl"):
        for u in units:
            out.append({"unit": u, "state": "n/a", "ok": False})
        return out
    for u in units:
        try:
            r = subprocess.run(
                ["systemctl", "is-active", u],
                capture_output=True,
                text=True,
                timeout=3,
            )
            state = r.stdout.strip() or "unknown"
            out.append({"unit": u, "state": state, "ok": state == "active"})
        except (subprocess.SubprocessError, OSError) as exc:
            out.append({"unit": u, "state": f"err: {exc}", "ok": False})
    return out


def http_probe(url: str, *, timeout: float = 3.0) -> dict:
    start = time.perf_counter()
    try:
        r = httpx.get(url, timeout=timeout, follow_redirects=True)
        elapsed = (time.perf_counter() - start) * 1000
        return {
            "url": url,
            "status": r.status_code,
            "ok": 200 <= r.status_code < 400,
            "latency_ms": round(elapsed, 1),
        }
    except Exception as exc:
        elapsed = (time.perf_counter() - start) * 1000
        return {
            "url": url,
            "status": 0,
            "ok": False,
            "latency_ms": round(elapsed, 1),
            "error": f"{type(exc).__name__}: {exc}",
        }


def llm_probe(base_url: str, *, model: str | None = None, timeout: float = 5.0) -> dict:
    """Probe an OpenAI-compatible endpoint. Returns models if reachable."""
    info = http_probe(f"{base_url.rstrip('/')}/models", timeout=timeout)
    if not info["ok"]:
        return info
    try:
        r = httpx.get(f"{base_url.rstrip('/')}/models", timeout=timeout)
        data = r.json()
        models = [m.get("id") for m in (data.get("data") or [])]
        info["models"] = models
        if model:
            info["model_loaded"] = model in models
    except Exception as exc:
        info["error"] = f"parse: {exc}"
    return info


def llm_speed(
    base_url: str,
    *,
    model: str,
    prompt: str = "Reply with only the word OK.",
    max_tokens: int = 8,
    timeout: float = 30.0,
) -> dict:
    """Send a tiny request and measure tokens/sec."""
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "messages": [{"role": "user", "content": prompt}],
    }
    start = time.perf_counter()
    try:
        r = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions", json=payload, timeout=timeout
        )
        elapsed_ms = (time.perf_counter() - start) * 1000
        r.raise_for_status()
        data = r.json()
        tokens = int((data.get("usage") or {}).get("completion_tokens") or 0)
        tps = (tokens / (elapsed_ms / 1000)) if tokens else 0.0
        return {
            "ok": True,
            "model": model,
            "tokens_out": tokens,
            "latency_ms": round(elapsed_ms, 1),
            "tok_per_sec": round(tps, 1),
        }
    except Exception as exc:
        return {
            "ok": False,
            "model": model,
            "error": f"{type(exc).__name__}: {exc}",
        }


def sessions_today(projects_dir: Path) -> dict:
    """Sum today's assistant tokens from Claude Code JSONL logs."""
    if not projects_dir.exists():
        return {"ok": False, "error": "projects dir missing"}
    today = date.today()
    msg = 0
    in_t = out_t = cache_r = cache_c = 0
    sessions: set[str] = set()
    for path in projects_dir.rglob("*.jsonl"):
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or '"assistant"' not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("type") != "assistant":
                        continue
                    ts_raw = obj.get("timestamp")
                    if not ts_raw:
                        continue
                    try:
                        ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    if ts.date() != today:
                        continue
                    usage = (obj.get("message") or {}).get("usage") or {}
                    msg += 1
                    in_t += int(usage.get("input_tokens") or 0)
                    out_t += int(usage.get("output_tokens") or 0)
                    cache_r += int(usage.get("cache_read_input_tokens") or 0)
                    cache_c += int(usage.get("cache_creation_input_tokens") or 0)
                    sid = obj.get("sessionId")
                    if sid:
                        sessions.add(sid)
        except OSError:
            continue
    return {
        "ok": True,
        "date": today.isoformat(),
        "messages": msg,
        "sessions": len(sessions),
        "input": in_t,
        "output": out_t,
        "cache_read": cache_r,
        "cache_create": cache_c,
        "total": in_t + out_t + cache_r + cache_c,
    }


def digests_status(digests_dir: Path) -> dict:
    """Count digest snapshots and report the latest date."""
    if not digests_dir.exists():
        return {"ok": False, "error": "digests dir missing"}
    files = sorted(digests_dir.glob("*.json"))
    latest_date = None
    if files:
        # filename pattern: YYYY-MM-DD-*.json
        for f in reversed(files):
            stem = f.stem
            try:
                latest_date = date.fromisoformat(stem[:10])
                break
            except ValueError:
                continue
    fresh = bool(latest_date and (date.today() - latest_date) <= timedelta(days=1))
    return {
        "ok": True,
        "count": len(files),
        "latest_date": latest_date.isoformat() if latest_date else None,
        "fresh": fresh,
    }
