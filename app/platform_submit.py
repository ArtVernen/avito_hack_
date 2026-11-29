"""Budgeted submission and polling through the unmodified contest client."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from .storage import atomic_json

ROOT = Path(__file__).resolve().parents[1]


def credentials():
    env = os.environ.copy()
    env.pop("TEAM_API_KEY", None)
    env.pop("LLM_API_KEY", None)
    path = Path(env.get("HACK_TOKEN_FILE") or ROOT / ".secrets/participant.token")
    if not env.get("HACK_TOKEN") and not (path.is_file() and path.read_text().strip()):
        raise ValueError("Set HACK_TOKEN or HACK_TOKEN_FILE for submission")
    return env


def pause(deadline, seconds):
    remaining = deadline - time.monotonic()
    if remaining <= seconds:
        raise TimeoutError("Insufficient time before deadline")
    time.sleep(seconds)


def call(env, deadline, *args):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Client deadline reached")
    proc = subprocess.run([sys.executable, str(ROOT / "client.py"), *args], cwd=ROOT,
                          env=env, capture_output=True, text=True, timeout=min(30, remaining))
    try:
        result = json.loads(proc.stdout)
    except ValueError as exc:
        raise ValueError("Contest client returned no JSON; check token and connection") from exc
    if proc.returncode or not isinstance(result, dict) or "error" in result:
        raise ValueError(f"Contest client {args[0]} failed (exit {proc.returncode})")
    return result


@contextmanager
def submit_slot(deadline):
    path = ROOT / "runs" / ".submission-clock"
    path.parent.mkdir(exist_ok=True)
    with path.open("a+") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                pause(deadline, 0.5)
        lock.seek(0)
        last = float(lock.read().strip() or 0)
        delay = 30 - (time.time() - last)
        if delay > 0:
            pause(deadline, delay)
        yield lock


def submit(output: Path, timeout: float = 35.0):
    deadline = time.monotonic() + timeout
    archive = output / "submission.zip"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    key = "countertest-" + digest
    path = output / "submission_receipt.json"
    env = credentials()

    def receipt():
        if path.exists():
            saved = json.loads(path.read_text())
            if saved.get("archive_sha256") == digest:
                return saved["response"]
        return None

    response = receipt()
    if response is None:
        with submit_slot(deadline) as lock:
            response = receipt()
            if response is None:
                while True:
                    progress = call(env, deadline, "progress")
                    pending = progress.get("pending_submissions")
                    if pending is not None and not isinstance(pending, list):
                        raise ValueError("Unexpected progress.pending_submissions format")
                    if len(pending or []) < 3:
                        break
                    pause(deadline, 3)
                lock.seek(0)
                lock.truncate()
                lock.write(str(time.time()))
                lock.flush()
                try:
                    response = call(env, deadline, "submit", str(archive), "--key", key)
                except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                    atomic_json(output / "submission_error.json", {"archive_sha256": digest, "error": str(exc)})
                    raise
                atomic_json(path, {"archive_sha256": digest, "idempotency_key": key, "response": response})
    obj = response.get("submission", response)
    sid = (obj.get("submission_id") or obj.get("id")) if isinstance(obj, dict) else obj
    sid = sid or response.get("submission_id") or response.get("id")
    if not isinstance(sid, str) or not sid:
        return "accepted_missing_status_id"
    last_file = output / "server_status.json"
    while time.monotonic() < deadline:
        try:
            payload = call(env, deadline, "status", sid)
            obj = payload.get("submission", payload)
            state = str(obj.get("status", obj.get("state", ""))).lower() if isinstance(obj, dict) else ""
            atomic_json(last_file, {"submission_id": sid, "state": state, "response": payload})
            if state in {"completed", "finished", "done", "judged", "processed", "failed", "rejected", "error", "cancelled"}:
                return "server_" + state
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            atomic_json(output / "poll_error.json", {"submission_id": sid, "error": str(exc)})
        try:
            pause(deadline, 3)
        except TimeoutError:
            break
    return "accepted_awaiting_verdict"
