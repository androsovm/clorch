"""Tests that hook scripts cannot hang forever reading stdin.

A bare `INPUT_JSON="$(cat)"` blocks until EOF. If the caller keeps the pipe
open, the hook never returns and Claude Code kills it with
"<Event> hook timed out after 30s — output discarded", losing the event.

The regression these cover: the hook must terminate and still write state even
when stdin is never closed.

Timing note: the handler's own work (git, ps, tmux probes) was measured between
1.5s and 9.7s on the same machine, so absolute wall-clock thresholds are flaky.
Every timing assertion here is therefore made *relative to the configured stdin
bound* — the question is only ever "did we pay the bound", never "was the
script fast".
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

HOOKS_DIR = Path(__file__).resolve().parent.parent / "src" / "clorch" / "hooks"
EVENT_HANDLER = str(HOOKS_DIR / "event_handler.sh")
NOTIFY_HANDLER = str(HOOKS_DIR / "notify_handler.sh")

# Generous: a genuine regression hangs forever, so any finite ceiling detects it.
HANG_CEILING_S = 45


def _env(state_dir: Path, event: str, stdin_timeout: str) -> dict:
    return {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "CLORCH_STATE_DIR": str(state_dir),
        "CLORCH_EVENT": event,
        "HOME": str(Path.home()),
        "CLORCH_STDIN_TIMEOUT": stdin_timeout,
    }


def _run_with_open_stdin(handler: str, state_dir: Path, event: str,
                         session_id: str, stdin_timeout: str):
    """Feed the payload but never close stdin; return (returncode, elapsed)."""
    payload = json.dumps({"session_id": session_id, "cwd": str(state_dir)})
    started = time.monotonic()
    proc = subprocess.Popen(
        ["bash", handler],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_env(state_dir, event, stdin_timeout),
    )
    proc.stdin.write(payload)
    proc.stdin.flush()
    # Deliberately do NOT close stdin — this is the failure mode under test.
    try:
        returncode = proc.wait(timeout=HANG_CEILING_S)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        pytest.fail(f"{Path(handler).name} hung with stdin open — unbounded read")
    finally:
        proc.stdin.close()
    return returncode, time.monotonic() - started


@pytest.fixture
def state_dir(tmp_path):
    d = tmp_path / "state"
    d.mkdir()
    return d


class TestStdinNeverClosed:
    """The hook must not depend on the caller closing the pipe."""

    @pytest.mark.parametrize(
        "handler,event",
        [(EVENT_HANDLER, "UserPromptSubmit"), (NOTIFY_HANDLER, "Notification")],
    )
    def test_terminates_when_stdin_stays_open(self, state_dir, handler, event):
        session_id = "test-stdin-open"
        returncode, _ = _run_with_open_stdin(
            handler, state_dir, event, session_id, stdin_timeout="2"
        )
        assert returncode == 0
        state_file = state_dir / f"{session_id}.json"
        assert state_file.exists(), "hook returned but wrote no state"
        assert json.loads(state_file.read_text())["session_id"] == session_id

    def test_waits_the_bound_rather_than_returning_empty(self, state_dir):
        """Guard against a 'fix' that just drops stdin: it must actually wait."""
        _, elapsed = _run_with_open_stdin(
            EVENT_HANDLER, state_dir, "UserPromptSubmit",
            "test-stdin-bound", stdin_timeout="3",
        )
        # Paid the 3s bound (allowing slop) — not returned instantly.
        assert elapsed >= 2.5, f"returned in {elapsed:.2f}s — bound not honoured"


class TestNormalPathUnaffected:
    """Positive control: a well-behaved caller must not pay the bound."""

    def test_closed_stdin_does_not_pay_the_bound(self, state_dir):
        session_id = "test-stdin-closed"
        # Bound set far above the handler's own worst-case runtime, so if the
        # healthy path were (wrongly) waiting on it, elapsed would exceed 30s.
        started = time.monotonic()
        result = subprocess.run(
            ["bash", EVENT_HANDLER],
            input=json.dumps({"session_id": session_id, "cwd": str(state_dir)}),
            capture_output=True,
            text=True,
            timeout=HANG_CEILING_S,
            env=_env(state_dir, "UserPromptSubmit", stdin_timeout="30"),
        )
        elapsed = time.monotonic() - started

        assert result.returncode == 0, f"stderr: {result.stderr}"
        state = json.loads((state_dir / f"{session_id}.json").read_text())
        assert state["last_event"] == "UserPromptSubmit"
        assert elapsed < 25, (
            f"healthy path took {elapsed:.2f}s against a 30s bound — "
            "the bound is being applied when stdin is already closed"
        )
