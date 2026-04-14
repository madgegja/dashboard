"""Tests for collectors that don't depend on network or systemd."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

from dashboard.collectors import digests_status, sessions_today


def test_digests_status_handles_missing_dir(tmp_path: Path) -> None:
    out = digests_status(tmp_path / "nope")
    assert out["ok"] is False


def test_digests_status_reports_latest_and_freshness(tmp_path: Path) -> None:
    today = date.today().isoformat()
    (tmp_path / f"{today}-overall-weekly.json").write_text("{}")
    (tmp_path / "2026-01-01-overall-weekly.json").write_text("{}")
    out = digests_status(tmp_path)
    assert out["ok"] is True
    assert out["count"] == 2
    assert out["latest_date"] == today
    assert out["fresh"] is True


def test_digests_status_marks_stale_when_old(tmp_path: Path) -> None:
    (tmp_path / "2020-01-01-overall-weekly.json").write_text("{}")
    out = digests_status(tmp_path)
    assert out["fresh"] is False


def test_sessions_today_sums_today_only(tmp_path: Path) -> None:
    today_ts = datetime.now(timezone.utc).isoformat()
    yesterday_ts = "2020-01-01T00:00:00+00:00"

    def mk(ts: str, in_t: int, out_t: int, sid: str) -> dict:
        return {
            "type": "assistant",
            "sessionId": sid,
            "timestamp": ts,
            "message": {
                "model": "x",
                "usage": {
                    "input_tokens": in_t,
                    "output_tokens": out_t,
                },
            },
        }

    log = tmp_path / "p" / "s.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(
        "\n".join(
            json.dumps(o)
            for o in [
                mk(today_ts, 100, 50, "a"),
                mk(today_ts, 200, 80, "a"),
                mk(yesterday_ts, 999, 999, "b"),
                {"type": "user", "message": {"content": "ignored"}},
            ]
        )
    )
    out = sessions_today(tmp_path)
    assert out["ok"] is True
    assert out["messages"] == 2
    assert out["input"] == 300
    assert out["output"] == 130
    assert out["sessions"] == 1
