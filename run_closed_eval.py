#!/usr/bin/env python3
"""One-command closed-evaluation entry point.

By default, it runs the Qwen harness and submits all verified counter-tests
through the bundled organizer client.py. Use --no-submit only for local checks.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNNER = ROOT / "scripts" / "run_contest.py"
DEFAULT_CONFIG = ROOT / "configs" / "final.template.json"


def main() -> int:
    started = time.monotonic()
    parser = argparse.ArgumentParser(
        description="Run CounterTest on one/multiple tasks or a task ZIP and submit verified tests."
    )
    parser.add_argument("dataset", type=Path, help="ZIP archive or folder: NUMBER/statement.md + source files")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG,
                        help="Task metadata/checker overrides (default: configs/final.template.json)")
    parser.add_argument("--output", type=Path, default=Path("runs/closed-eval"),
                        help="Directory for state, logs, tests, archive and receipt")
    parser.add_argument("--only", help="Optional pair IDs, e.g. 2-1,2-3")
    parser.add_argument("--max-runtime", type=float,
                        help="Lower wall-clock budget in seconds; cannot exceed 350s/1740s")
    parser.add_argument("--no-submit", action="store_true",
                        help="Do not upload; use only for local smoke/debug runs")
    parser.add_argument("--mode", choices=("qwen",), default="qwen")
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--rerun-not-found", action="store_true")
    args = parser.parse_args()

    if not args.dataset.exists():
        parser.error(f"Dataset not found: {args.dataset}")
    if not args.config.exists():
        parser.error(f"Config not found: {args.config}")

    command = [
        sys.executable,
        str(RUNNER),
        str(args.dataset.resolve()),
        "--config", str(args.config.resolve()),
        "--output", str((ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()),
        "--mode", args.mode,
    ]
    if args.only:
        command += ["--only", args.only]
    if args.max_runtime is not None:
        command += ["--max-runtime", str(args.max_runtime)]
    if not args.no_submit:
        command.append("--submit")
    if args.retry_errors:
        command.append("--retry-errors")
    if args.rerun_not_found:
        command.append("--rerun-not-found")

    print("CounterTest closed-evaluation runner", flush=True)
    print("Dataset:", args.dataset.resolve(), flush=True)
    print("Output:", (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve(), flush=True)
    print("Automatic official submission:", "disabled" if args.no_submit else "enabled", flush=True)
    from app.dataset import load_dataset
    from scripts.run_contest import resolve_runtime_budget
    import psutil

    try:
        task_count = (len({pair.split("-", 1)[0] for pair in args.only.split(",")})
                      if args.only else len(load_dataset(args.dataset)))
        budget = resolve_runtime_budget(task_count, args.max_runtime)
    except ValueError as exc:
        parser.error(str(exc))

    # Independent wall-clock guard also covers worker-thread shutdown after cancellation.
    process = subprocess.Popen(command, cwd=ROOT)
    try:
        code = process.wait(timeout=max(0.0, started + budget + 4 - time.monotonic()))
    except subprocess.TimeoutExpired:
        try:
            root = psutil.Process(process.pid)
            root.suspend()
            children = root.children(recursive=True)
            for child in reversed(children):
                try:
                    child.kill()
                except psutil.NoSuchProcess:
                    pass
            root.kill()
        except psutil.NoSuchProcess:
            pass
        process.wait()
        print("Wall-clock limit reached. Check the saved state and receipt.", flush=True)
        code = 2
    print(f"Elapsed wall time: {time.monotonic() - started:.2f}s", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
