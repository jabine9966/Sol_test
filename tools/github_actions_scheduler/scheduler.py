#!/usr/bin/env python3
"""Safely dispatch and inspect GitHub Actions workflows.

This module is intentionally a manual CLI. It does not create a scheduler,
daemon, or background service.

Environment:
  GITHUB_TOKEN: fine-grained PAT with Actions: write (and read access to
                Actions workflow runs) for jabine9966/Sol_test.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

REPO_OWNER = "jabine9966"
REPO_NAME = "Sol_test"
WORKFLOW_FILE = "server-trigger.yml"
API_ROOT = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}"
DISPATCH_URL = f"{API_ROOT}/actions/workflows/{WORKFLOW_FILE}/dispatches"
RUNS_URL = f"{API_ROOT}/actions/workflows/{WORKFLOW_FILE}/runs"
API_VERSION = "2022-11-28"
VALID_TASK_TYPES = {"full_analysis", "data_refresh", "whale_scan", "report_only"}

STATE_SUCCESS = "success"       # GitHub accepted the dispatch (HTTP 204) only
STATE_FAILURE = "failure"       # Explicit response that the request was rejected
STATE_UNKNOWN = "unknown"       # Acceptance cannot safely be determined

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VAR_DIR = os.path.join(BASE_DIR, "var")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
STATE_FILE = os.path.join(VAR_DIR, "triggered_slots.json")
LOCK_FILE = os.path.join(VAR_DIR, "triggered_slots.lock")
LOG_FILE = os.path.join(LOGS_DIR, "trigger.log")

HTTP_TIMEOUT_SECONDS = 20
MAX_429_RETRIES = 2
MAX_RETRY_WAIT_SECONDS = 60
MAX_RESPONSE_CHARS = 500


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def _redact(value: Any, token: str | None = None) -> str:
    text = str(value)
    if token:
        text = text.replace(token, "[REDACTED]")
    for marker in ("Bearer ", "token="):
        while marker in text:
            start = text.find(marker)
            end = text.find(" ", start + len(marker))
            if end == -1:
                text = text[:start] + marker + "[REDACTED]"
                break
            text = text[:start] + marker + "[REDACTED]" + text[end:]
    return text[:MAX_RESPONSE_CHARS]


def append_log(message: str, token: str | None = None) -> None:
    os.makedirs(LOGS_DIR, exist_ok=True)
    safe = _redact(message, token)
    with open(LOG_FILE, "a", encoding="utf-8") as stream:
        stream.write(f"[{utc_now_iso()}] {safe}\n")


def _atomic_write_state(state: dict[str, Any]) -> None:
    os.makedirs(VAR_DIR, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=VAR_DIR, prefix=".triggered_slots.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_path, STATE_FILE)
        dir_fd = os.open(VAR_DIR, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _load_state_unlocked() -> dict[str, Any] | None:
    if not os.path.exists(STATE_FILE):
        return {}
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as stream:
            state = json.load(stream)
        if not isinstance(state, dict):
            raise ValueError("state root must be a JSON object")
        return state
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        append_log(f"STATE_CORRUPTED file={STATE_FILE} error={exc!r}; preserved")
        return None
    except OSError as exc:
        append_log(f"STATE_READ_ERROR file={STATE_FILE} error={exc!r}; preserved")
        return None


class StateLock:
    """Exclusive process lock. Keep the lock across check + dispatch + record."""

    def __enter__(self):
        os.makedirs(VAR_DIR, exist_ok=True)
        self.fd = os.open(LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc, tb):
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)


def load_state() -> dict[str, Any] | None:
    with StateLock():
        return _load_state_unlocked()


def get_task_state(task_slot: str) -> str | None:
    state = load_state()
    if state is None:
        return "state_corrupted"
    entry = state.get(task_slot)
    return entry.get("status") if isinstance(entry, dict) else None


def _record_state_unlocked(
    task_slot: str,
    task_type: str,
    status: str,
    *,
    status_code: int | None = None,
    response_text: str | None = None,
    run_id: int | None = None,
    candidates: list[int] | None = None,
    note: str | None = None,
    token: str | None = None,
) -> None:
    state = _load_state_unlocked()
    if state is None:
        raise RuntimeError("state file is corrupted; refusing to overwrite it")
    state[task_slot] = {
        "task_type": task_type,
        "status": status,
        "updated_at": utc_now_iso(),
        "status_code": status_code,
        "response": _redact(response_text, token) if response_text else None,
        "run_id": run_id,
        "candidate_run_ids": candidates or [],
        "note": note,
    }
    _atomic_write_state(state)


def _headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": "Sol-test-manual-workflow-dispatcher",
    }


def _request(
    url: str,
    token: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: int = HTTP_TIMEOUT_SECONDS,
) -> tuple[int, dict[str, str], str]:
    data = None
    headers = _headers(token)
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return response.status, dict(response.headers.items()), body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, dict(exc.headers.items()), body


def _retry_delay(headers: dict[str, str]) -> int | None:
    retry_after = headers.get("Retry-After") or headers.get("retry-after")
    if retry_after:
        try:
            seconds = max(0, int(retry_after))
            return seconds if seconds <= MAX_RETRY_WAIT_SECONDS else None
        except ValueError:
            try:
                dt = parsedate_to_datetime(retry_after)
                seconds = max(0, int((dt - utc_now()).total_seconds()))
                return seconds if seconds <= MAX_RETRY_WAIT_SECONDS else None
            except Exception:
                pass
    reset = headers.get("X-RateLimit-Reset") or headers.get("x-ratelimit-reset")
    remaining = headers.get("X-RateLimit-Remaining") or headers.get("x-ratelimit-remaining")
    if reset and remaining == "0":
        try:
            seconds = max(0, int(float(reset) - time.time()))
            return seconds if seconds <= MAX_RETRY_WAIT_SECONDS else None
        except ValueError:
            return None
    return None


def _list_runs(token: str, *, created_after: datetime | None = None) -> list[dict[str, Any]]:
    query = {"per_page": "100", "event": "workflow_dispatch"}
    if created_after:
        query["created"] = ">=" + created_after.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    url = RUNS_URL + "?" + urllib.parse.urlencode(query)
    status, _, body = _request(url, token)
    if status != 200:
        raise RuntimeError(f"Actions runs query failed: HTTP {status}: {_redact(body, token)}")
    parsed = json.loads(body)
    runs = parsed.get("workflow_runs", [])
    return [run for run in runs if isinstance(run, dict)]


def inspect_run(run_id: int, token: str) -> dict[str, Any]:
    url = f"{API_ROOT}/actions/runs/{int(run_id)}"
    status, _, body = _request(url, token)
    if status != 200:
        return {"status": STATE_UNKNOWN, "http_status": status,
                "error": _redact(body, token), "run_id": int(run_id)}
    run = json.loads(body)
    conclusion = run.get("conclusion")
    status_value = run.get("status")
    if status_value == "completed":
        normalized = conclusion if conclusion in {
            "success", "failure", "cancelled", "timed_out", "action_required",
            "neutral", "skipped", "stale"
        } else "unknown"
    elif status_value in {"queued", "in_progress", "requested", "waiting", "pending"}:
        normalized = status_value
    else:
        normalized = "unknown"
    return {
        "run_id": run.get("id"),
        "status": normalized,
        "workflow_status": status_value,
        "conclusion": conclusion,
        "html_url": run.get("html_url"),
        "created_at": run.get("created_at"),
        "updated_at": run.get("updated_at"),
        "event": run.get("event"),
    }


def _dispatch_request(token: str, payload: dict[str, Any]) -> tuple[int, dict[str, str], str]:
    """429 is an explicit rejection and may be retried boundedly.
    Never retry 5xx or transport failures: acceptance may be ambiguous.
    """
    attempts = 0
    while True:
        try:
            status, headers, body = _request(
                DISPATCH_URL, token, method="POST", payload=payload
            )
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            raise TimeoutError(f"dispatch outcome uncertain: {_redact(exc, token)}") from exc

        if status != 429:
            return status, headers, body

        delay = _retry_delay(headers)
        if attempts >= MAX_429_RETRIES or delay is None:
            return status, headers, body
        attempts += 1
        append_log(f"RATE_LIMIT_RETRY attempt={attempts} wait_seconds={delay}", token)
        time.sleep(delay)


def trigger_workflow(
    task_type: str,
    task_slot: str,
    requested_at: str | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    if task_type not in VALID_TASK_TYPES:
        raise ValueError(f"invalid task_type: {task_type}")
    if not task_slot or len(task_slot) > 128:
        raise ValueError("task_slot must contain 1-128 characters")
    token = token if token is not None else os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise RuntimeError("GITHUB_TOKEN environment variable is not set")

    payload = {
        "ref": "main",
        "inputs": {
            "task_type": task_type,
            "task_slot": task_slot,
            "requested_at": requested_at or utc_now_iso(),
        },
    }

    with StateLock():
        state = _load_state_unlocked()
        if state is None:
            return {"status": STATE_FAILURE, "blocked": True,
                    "reason": "state_file_corrupted", "task_slot": task_slot}
        old = state.get(task_slot)
        if isinstance(old, dict):
            old_status = old.get("status")
            if old_status == STATE_SUCCESS:
                return {"status": STATE_SUCCESS, "blocked": True,
                        "reason": "already_accepted", "task_slot": task_slot}
            if old_status == STATE_UNKNOWN:
                return {"status": STATE_UNKNOWN, "blocked": True,
                        "reason": "previous_outcome_uncertain_manual_reconciliation_required",
                        "task_slot": task_slot}

        try:
            before_runs = _list_runs(token)
            before_ids = {run.get("id") for run in before_runs}
        except Exception as exc:
            append_log(f"PRE_DISPATCH_RUN_SNAPSHOT_FAILED task_slot={task_slot} error={exc!r}", token)
            before_ids = None

        try:
            status, headers, body = _dispatch_request(token, payload)
        except TimeoutError as exc:
            _record_state_unlocked(task_slot, task_type, STATE_UNKNOWN,
                                   note=str(exc), token=token)
            append_log(f"DISPATCH_UNKNOWN task_slot={task_slot} reason={exc}", token)
            return {"status": STATE_UNKNOWN, "blocked": False,
                    "task_slot": task_slot, "reason": str(exc)}

        if status == 204:
            candidate_ids: list[int] = []
            if before_ids is not None:
                try:
                    after_runs = _list_runs(token)
                    candidate_ids = [
                        int(run["id"]) for run in after_runs
                        if run.get("id") not in before_ids
                        and run.get("event") == "workflow_dispatch"
                    ]
                except Exception as exc:
                    append_log(f"POST_DISPATCH_RUN_QUERY_FAILED task_slot={task_slot} error={exc!r}", token)
            _record_state_unlocked(
                task_slot, task_type, STATE_SUCCESS, status_code=204,
                response_text="GitHub accepted workflow_dispatch; execution not confirmed",
                candidates=candidate_ids,
                note=("dispatch accepted; candidate run IDs are unverified and are not "
                      "automatically attributed to this task_slot"),
                token=token,
            )
            append_log(f"DISPATCH_ACCEPTED task_slot={task_slot} http_status=204 "
                       f"candidate_run_ids={candidate_ids}", token)
            return {
                "status": STATE_SUCCESS, "blocked": False, "task_slot": task_slot,
                "http_status": 204, "candidate_run_ids": candidate_ids,
                "note": "GitHub accepted the request; workflow completion and run association are not confirmed.",
            }

        if status >= 500:
            normalized = STATE_UNKNOWN
            note = "server error; dispatch acceptance may be ambiguous; do not retry automatically"
        elif status in {408}:
            normalized = STATE_UNKNOWN
            note = "request timeout response; acceptance is uncertain; do not retry automatically"
        else:
            normalized = STATE_FAILURE
            note = f"GitHub explicitly rejected dispatch with HTTP {status}"

        _record_state_unlocked(task_slot, task_type, normalized,
                               status_code=status, response_text=body, note=note,
                               token=token)
        append_log(f"DISPATCH_RESULT task_slot={task_slot} http_status={status} "
                   f"status={normalized} note={note} body={_redact(body, token)}", token)
        return {
            "status": normalized, "blocked": False, "task_slot": task_slot,
            "http_status": status, "note": note, "response": _redact(body, token),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Manually dispatch or inspect Sol_test GitHub Actions workflow"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    dispatch = sub.add_parser("dispatch", help="dispatch workflow_dispatch")
    dispatch.add_argument("--task-type", required=True, choices=sorted(VALID_TASK_TYPES))
    dispatch.add_argument("--task-slot", required=True)
    dispatch.add_argument("--requested-at", default=None)

    inspect = sub.add_parser("inspect-run", help="inspect a known Actions run ID")
    inspect.add_argument("--run-id", required=True, type=int)

    state = sub.add_parser("show-state", help="show local state for a task slot")
    state.add_argument("--task-slot", required=True)

    args = parser.parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN", "")

    try:
        if args.command == "dispatch":
            result = trigger_workflow(args.task_type, args.task_slot,
                                      args.requested_at, token)
        elif args.command == "inspect-run":
            if not token:
                raise RuntimeError("GITHUB_TOKEN environment variable is not set")
            result = inspect_run(args.run_id, token)
        else:
            current = get_task_state(args.task_slot)
            result = {"task_slot": args.task_slot, "status": current}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == "dispatch":
            return 0 if result.get("status") == STATE_SUCCESS else 1
        return 0 if result.get("status") not in {STATE_UNKNOWN, "state_corrupted", None} else 1
    except Exception as exc:
        append_log(f"CLI_ERROR error={exc!r}", token)
        print(json.dumps({"status": STATE_FAILURE, "error": _redact(exc, token)},
                         ensure_ascii=False, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
