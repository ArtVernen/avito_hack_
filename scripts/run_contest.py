"""Resumable local agent run, organizer ZIP, optional official client submission."""
from __future__ import annotations

from collections import deque
from itertools import zip_longest
import argparse
import asyncio
import hashlib
import json
import math
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import sandbox, agent, harmonic_threshold, interval_arrays
from app.checker import CHECKER_MODES, check_output
from app.config import settings
from app.custom_checker import accepts
from app.platform_submit import credentials, submit
from app.output_rules import scalar_tolerance
from app.dataset import Task, load_dataset, samples
from app.jobs import JobManager
from app.llm import LLM, make_llm
from app.storage import atomic_bytes, atomic_json
from app.submission import build_submission


# Conservative wall-clock limits leave time for the organizer client and process shutdown.
SINGLE_TASK_BUDGET_S = 350.0   # 5m50s: below the 6-minute single-task ceiling
MULTI_TASK_BUDGET_S = 1740.0  # 29m: below the 30-minute multi-task ceiling
SUBMISSION_RESERVE_S = 65.0   # client.py has a 30-second network timeout


def resolve_runtime_budget(task_count: int, requested: float | None = None) -> float:
    if task_count < 1:
        raise ValueError("At least one task must be selected")
    hard_limit = SINGLE_TASK_BUDGET_S if task_count == 1 else MULTI_TASK_BUDGET_S
    if requested is None:
        return hard_limit
    if not 0 < requested <= hard_limit:
        raise ValueError(f"--max-runtime must be in (0, {int(hard_limit)}] seconds for this selection")
    return float(requested)


class SamplesLLM(LLM):
    """Offline smoke mode: tests are ONLY public samples, never a Qwen benchmark."""
    async def complete(self, prompt: str, system: str = "") -> str:
        sample_inputs = [inp for inp, _ in samples(prompt.split("PROBLEM STATEMENT:\n", 1)[-1].split("\nSOLUTION (", 1)[0])]
        kind = prompt.splitlines()[0]
        if kind == "TASK=spec":
            # Only accept inputs published verbatim in the statement. This is NOT a general validator.
            allowed = [s.split() for s in sample_inputs]
            validator = f"import sys\nassert sys.stdin.read().split() in {allowed!r}\n"
            return json.dumps({"checker": "tokens", "multiple_answers": False, "time_limit_s": 2,
                               "constraints": "Public samples only (offline smoke)", "validator_code": validator})
        if kind == "TASK=hypotheses":
            return json.dumps({"hypotheses": [{"name": f"Public sample {i}", "kind": "input", "content": inp}
                                               for i, inp in enumerate(sample_inputs, 1)]})
        if kind == "TASK=explain":
            return json.dumps({"explanation": "Расхождение воспроизводится на опубликованном примере условия."})
        if kind == "TASK=stress":
            # No new inputs in sample mode. The seed just selects a public example.
            return json.dumps({"generator_code": f"import sys\na = {sample_inputs!r}\nprint(a[(int(sys.argv[1])-1)%len(a)], end='')\n"})
        if kind == "TASK=fix_validator":
            return json.dumps({"verdict": "tests_were_wrong"})
        return json.dumps({"tests": []})


class ExhaustiveLLM(LLM):
    async def complete(self, prompt: str, system: str = "") -> str:
        if prompt.startswith("TASK=explain"):
            return json.dumps({"explanation": "Контртест автоматически найден полным перебором малых входов; вердикт повторно подтверждён."})
        raise ValueError("Exhaustive mode needs an explicit validator, checker, time limit and multiple_answers")


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def run_identity(tasks: list[Task], config: dict, mode: str) -> str:
    source_hash = hashlib.sha256()
    for path in sorted((ROOT / "app").glob("*.py")) + [Path(__file__)]:
        source_hash.update(path.name.encode() + path.read_bytes())
    needs_cpp = any(t.reference_language == "cpp" or any(s.language == "cpp" for s in t.solutions) for t in tasks)
    compiler = (shutil.which(settings.cpp_compiler) or settings.cpp_compiler) if needs_cpp else "unused"
    if needs_cpp and not shutil.which(settings.cpp_compiler):
        raise ValueError("GNU g++ not found. On macOS install Homebrew GCC (brew install gcc) or set CXX.")
    compiler_version = (subprocess.run([compiler, "--version"], capture_output=True, text=True, timeout=5).stdout.splitlines()
                        if needs_cpp else [])
    return digest({"version": 1, "mode": mode, "config": config,
                   "solution_python": settings.solution_python,
                   "compiler": compiler, "compiler_version": compiler_version[:1], "cpp_flags": settings.cpp_flags,
                   "dataset": [{"id": t.id, "statement": t.statement, "reference": t.reference_code,
                                "reference_language": t.reference_language,
                                "solutions": [vars(s) for s in t.solutions]} for t in tasks],
                   "provider": settings.llm_provider if mode == "qwen" else mode,
                   "model": settings.llm_model, "source": source_hash.hexdigest(),
                   "budgets": {k: str(getattr(settings, k)) for k in
                               ("job_timeout_s", "stress_seconds", "stress_max_iters", "max_hypotheses",
                                "reference_timeout_s", "tle_factor", "tle_grace_s", "checker_float_eps",
                                "run_memory_mb", "max_output_bytes", "llm_retries", "llm_timeout_s",
                               "max_concurrent_jobs")}})


def options_for(task: Task, config: dict) -> dict:
    options = {**config.get("defaults", {}), **config.get("tasks", {}).get(task.id, {})}
    if "checker" not in options:
        for key, value in scalar_tolerance(task.statement).items():
            options.setdefault(key, value)
    known_checkers = {
        "4a62e0e1f78abc36909880cae0d22ea2513ab064bed4b2d51f4a2f3dfee272b9": "beautiful_permutation",
        "8b0c8ca6e10ded6961cfd2687ba9208fd0377e9c89f75c10bdad0027c71247d4": "radio",
        "acd20c3f333873fddae98913149528190e039a9bf8f4ebb2bd016bbeb5965010": "roof",
    }
    if task.statement_hash in known_checkers:
        options.setdefault("checker", known_checkers[task.statement_hash])
        options.setdefault("multiple_answers", True)
        options.setdefault("time_limit_s", 1.0 if known_checkers[task.statement_hash] == "beautiful_permutation" else 2.0)
    expected_hash = options.pop("statement_sha256", None)
    if expected_hash is not None and expected_hash != task.statement_hash:
        raise ValueError(f"Task {task.id}: config is for a different statement; use a matching config")
    unknown = set(options) - {"checker_code", "checker", "float_eps", "time_limit_s", "multiple_answers", "validator_code", "exhaustive_bounds", "tle_threshold_s"}
    if unknown or options.get("checker", "tokens") not in CHECKER_MODES:
        raise ValueError(f"Task {task.id}: invalid config options {unknown or options}")
    if "checker_code" in options:
        compile(options["checker_code"], "<custom checker>", "exec")
        options["multiple_answers"] = True
    if "float_eps" in options:
        eps = options["float_eps"]
        if type(eps) not in (int, float) or not math.isfinite(eps) or eps < 0:
            raise ValueError("float_eps must be finite and nonnegative")
    if "time_limit_s" in options and not 0 < float(options["time_limit_s"]) <= 10:
        raise ValueError("time_limit_s must be in (0, 10]")
    if "tle_threshold_s" in options and not 0 < float(options["tle_threshold_s"]) <= 60:
        raise ValueError("tle_threshold_s must be in (0, 60]")
    if "multiple_answers" in options and not isinstance(options["multiple_answers"], bool):
        raise ValueError("multiple_answers must be a boolean")
    if "validator_code" in options and (not isinstance(options["validator_code"], str) or not options["validator_code"].strip()):
        raise ValueError("validator_code must be a nonempty Python program")
    return {"reference_code": task.reference_code, "reference_language": task.reference_language, **options}


async def check_author_samples(task: Task, options: dict, output: Path) -> list[dict]:
    examples = samples(task.statement)
    if not examples:
        print(f"Task {task.id}: no recognized samples; continuing with provided reference.", flush=True)
        return []
    reference = await asyncio.to_thread(sandbox.build, task.reference_language, task.reference_code,
                                        output / "sample_checks" / task.id, "reference")
    custom = None
    if options.get("checker_code"):
        custom = await asyncio.to_thread(sandbox.build, "python", options["checker_code"],
                                         output / "sample_checks" / task.id, "checker")
    checks = []
    for i, (inp, expected) in enumerate(examples, 1):
        result = await asyncio.to_thread(reference.run, inp, settings.reference_timeout_s)
        checker = options.get("checker", "tokens")
        ok = result.status == "ok" and check_output(inp, expected, result.stdout, checker, options.get("float_eps", settings.checker_float_eps))
        if custom and result.status == "ok":
            ok = await asyncio.to_thread(accepts, custom, inp, expected, result.stdout)
        if not ok and result.status == "ok" and not custom and not options.get("checker"):
            print(f"Task {task.id}: sample {i} differs from reference; proceeding conservatively.", flush=True)
            options["multiple_answers"] = True
            checks.append({"sample": i, "ok": False, "status": "unconfirmed_output_rule"})
            continue
        checks.append({"sample": i, "ok": ok, "status": result.status})
        if not ok:
            raise ValueError(f"author solution failed public sample {i} (process={result.status}, checker={checker}); check output rules")
    return checks


def valid_saved_test(output: Path, pair_id: str, row: dict) -> bool:
    result = row.get("result") or {}
    if not result.get("found"):
        return True
    try:
        raw = (output / "tests" / f"{pair_id}.in").read_bytes()
        return hashlib.sha256(raw).hexdigest() == result.get("inputSha256")
    except OSError:
        return False


async def run(args) -> int:
    run_started = time.monotonic()
    tasks = load_dataset(args.dataset)
    config = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
    for entry in [config.get("defaults", {}), *config.get("tasks", {}).values()]:
        if "checker_file" in entry:
            entry["checker_code"] = (args.config.parent / entry.pop("checker_file")).read_text(encoding="utf-8")
    if args.submit:
        if args.mode != "qwen":
            raise ValueError("Only Qwen runs can submit")
        credentials()
    # Validate the whole manifest before starting any model request.
    task_options = {t.id: options_for(t, config) for t in tasks}
    all_ids = {f"{t.id}-{s.id}" for t in tasks for s in t.solutions}
    selected = set(args.only.split(",")) if args.only else set(all_ids)
    if not selected or selected - all_ids:
        unknown = selected - all_ids
        raise ValueError("Unknown or empty pair selection" + (f": {', '.join(sorted(unknown))}" if unknown else ""))
    selected_task_ids = {pair.split("-", 1)[0] for pair in selected}
    runtime_budget = resolve_runtime_budget(len(selected_task_ids), args.max_runtime)
    deadline = run_started + runtime_budget
    submit_reserve = SUBMISSION_RESERVE_S if args.submit else 0.0
    workers = max(1, min(int(settings.max_concurrent_jobs), 5))

    if args.mode == "qwen":
        # Keep a large old .env job timeout from consuming the whole selection.
        waves = math.ceil(len(selected) / workers)
        search_budget = max(1.0, runtime_budget - submit_reserve - 5.0)
        job_limit = min(settings.job_timeout_s, search_budget / waves)
        print(f"Budget: {runtime_budget:.0f}s for this launch, {submit_reserve:.0f}s reserved for submission; "
              f"{workers} worker(s), up to {job_limit:.1f}s per variant.", flush=True)
        for task in tasks:
            if harmonic_threshold.matches(task.statement):
                for key, value in {"validator_code": harmonic_threshold.VALIDATOR, "time_limit_s": 1.0,
                                   "multiple_answers": False, "checker": "tokens"}.items():
                    task_options[task.id].setdefault(key, value)
            if interval_arrays.matches(task.statement):
                options = task_options[task.id]
                for key, value in {"validator_code": interval_arrays.VALIDATOR, "time_limit_s": 2.0,
                                   "multiple_answers": False, "checker": "tokens",
                                   "tle_threshold_s": 3.0}.items():
                    options.setdefault(key, value)
        if settings.llm_provider.lower() != "qwen":
            raise ValueError("Contest mode requires LLM_PROVIDER=qwen (or use --mode samples for an offline smoke)")
        if not settings.team_api_key:
            raise ValueError("TEAM_API_KEY is missing. Set it in .env to run Qwen.")
        logging.basicConfig(format="%(message)s")
        logging.getLogger("countertest.qwen").setLevel(logging.INFO)
        llm = make_llm()
    elif args.mode == "samples":
        llm = SamplesLLM()
        settings.stress_max_iters = 0
    else:
        llm = ExhaustiveLLM()

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    identity = run_identity(tasks, config, args.mode)
    if args.mode == "qwen":
        settings.job_timeout_s = job_limit
    state_path = output / "state.json"
    state = {"identity": identity, "mode": args.mode, "entries": {}, "sample_checks": {}}
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("identity") != identity:
            raise ValueError("Dataset/code/model/settings changed. Choose a new --output directory to keep results separate.")

    pipeline = [agent.ParseStep(), agent.ExhaustiveTupleStep(), agent.VerifyStep()] if args.mode == "exhaustive" else None
    manager = JobManager(llm, storage_dir=output / "jobs_store", pipeline=pipeline)
    deadline_reached = False
    quota_exhausted = False
    processed_this_run = 0
    by_task = []

    for task in tasks:
        solutions = [solution for solution in task.solutions if f"{task.id}-{solution.id}" in selected]
        if not solutions:
            continue

        if task.id not in state["sample_checks"]:
            available = deadline - time.monotonic() - submit_reserve
            if available <= 1:
                deadline_reached = True
                break
            try:
                state["sample_checks"][task.id] = await asyncio.wait_for(
                    check_author_samples(task, task_options[task.id], output), timeout=available)
            except asyncio.TimeoutError:
                print(f"Runtime budget reached during public-sample preflight for task {task.id}.", flush=True)
                deadline_reached = True
                break
            except (ValueError, sandbox.CompileError, sandbox.UnsupportedLanguage) as exc:
                print(f"Task {task.id}: {exc}", flush=True)
                for solution in solutions:
                    state["entries"][f"{task.id}-{solution.id}"] = {
                        "status": "error", "error_code": "sample_preflight", "error": str(exc)}
                atomic_json(state_path, state)
                continue
            atomic_json(state_path, state)

        if any(item["status"] == "unconfirmed_output_rule" for item in state["sample_checks"][task.id]):
            task_options[task.id]["multiple_answers"] = True
        queue = []
        for solution in solutions:
            pair_id = f"{task.id}-{solution.id}"
            old = state["entries"].get(pair_id)
            if old and valid_saved_test(output, pair_id, old):
                if old.get("status") == "done" and not (args.rerun_not_found and not (old.get("result") or {}).get("found")):
                    print(f"{pair_id}: saved, skipped", flush=True)
                    continue
                if old.get("status") == "error" and not args.retry_errors:
                    print(f"{pair_id}: saved error (use --retry-errors)", flush=True)
                    continue
            queue.append((pair_id, task, solution))

        by_task.append(queue)

    # Offer every task a worker before processing later variants of the same task.
    queue = deque(item for group in zip_longest(*by_task) for item in group if item is not None)
    pending: dict[asyncio.Task, tuple[str, object, object]] = {}
    while (queue or pending) and not deadline_reached:
        # Fill only the configured number of active worker slots.
        while queue and len(pending) < workers:
            available = deadline - time.monotonic() - submit_reserve
            if available <= 1:
                deadline_reached = True
                break
            pair_id, task, solution = queue.popleft()
            state["entries"][pair_id] = {"status": "running", "started_at": time.time()}
            atomic_json(state_path, state)
            print(f"{pair_id}: running ({args.mode})", flush=True)
            job = manager.create(solution.language, task.statement, solution.code, **task_options[task.id])
            waiter = asyncio.create_task(manager.wait(job))
            pending[waiter] = (pair_id, solution, job)

        if deadline_reached or not pending:
            break

        available = deadline - time.monotonic() - submit_reserve
        if available <= 0:
            deadline_reached = True
            break
        done, _ = await asyncio.wait(
            set(pending), timeout=available, return_when=asyncio.FIRST_COMPLETED)
        if not done:
            deadline_reached = True
            print("Global runtime budget reached; keeping completed counter-tests and preparing partial submission.", flush=True)
            break

        for waiter in done:
            pair_id, _solution, job = pending.pop(waiter)
            try:
                waiter.result()
            except Exception as exc:
                job.status = "error"
                job.error = f"Worker wait failed: {exc}"
            row = {"status": job.status, "job_id": job.id, "result": job.result, "error": job.error,
                   "error_code": job.error_code, "debug": job.debug}
            if job.result and job.result.get("found"):
                atomic_bytes(output / "tests" / f"{pair_id}.in", job.test_input.encode("utf-8"))
            state["entries"][pair_id] = row
            atomic_json(state_path, state)
            result = job.result or {}
            processed_this_run += 1
            display = result.get("verdict", job.status)
            if job.status == "done" and not result.get("found"):
                display = "NO_COUNTEREXAMPLE"
            print(f"{pair_id}: {display}; verified={result.get('verified', False)}; "
                  f"tests={result.get('tests', 0)}; {result.get('timeMs', 0)/1000:.1f}s", flush=True)
            if job.error:
                print(f"  {job.error}", flush=True)
            # Checkpoint a usable ZIP after every completed pair.
            build_submission(output, {k: v for k, v in state["entries"].items() if k in selected},
                             output / "submission.zip")
            if job.error_code == "insufficient_quota":
                quota_exhausted = True
                print("Qwen quota exhausted; stopping new model requests. Completed tests are preserved.", flush=True)

        if quota_exhausted:
            break

    if deadline_reached or quota_exhausted:
        # Cooperatively stop jobs that have not finished. asyncio.run() will also
        # cancel remaining worker tasks during shutdown; their finally blocks clean temp dirs.
        for waiter, (pair_id, _solution, job) in list(pending.items()):
            manager.cancel(job)
            state["entries"][pair_id] = {
                "status": "error",
                "error": "Global runtime budget reached; pair was not completed." if deadline_reached
                         else "Qwen quota exhausted before this pair completed."
            }
            waiter.cancel()
        if pending:
            atomic_json(state_path, state)

    # At a normal exit all waiters have reached terminal states. Avoid an unbounded
    # drain after a deadline; unfinished jobs are cancelled above.
    if not deadline_reached and not quota_exhausted:
        await manager.drain()

    packed = build_submission(output, {k: v for k, v in state["entries"].items() if k in selected},
                              output / "submission.zip")
    selected_rows = [state["entries"].get(pair) for pair in selected if pair in state["entries"]]
    rows = [row for row in selected_rows if row]
    summary = {
        "mode": args.mode,
        "selected_tasks": sorted(selected_task_ids, key=int),
        "selected_pairs": len(selected),
        "processed_this_run": processed_this_run,
        "processed": sum(r.get("status") == "done" for r in rows),
        "verified_countertests": packed,
        "errors": sum(r.get("status") == "error" for r in rows),
        "not_found": sum(r.get("status") == "done" and not (r.get("result") or {}).get("found") for r in rows),
        "runtime_budget_seconds": runtime_budget,
        "deadline_reached": deadline_reached,
        "quota_exhausted": quota_exhausted,
        "submission_requested": bool(args.submit),
        "submission_status": "pending" if args.submit and packed else ("nothing_to_submit" if args.submit else "disabled"),
        "note": ("Public samples only; NOT Qwen search coverage" if args.mode == "samples" else
                 "Small tuple exhaustive search; no model calls" if args.mode == "exhaustive" else "Qwen agent run")
    }
    task_results = {}
    for task_id in summary["selected_tasks"]:
        ids = [pair for pair in selected if pair.startswith(task_id + "-")]
        entries = [state["entries"].get(pair, {}) for pair in ids]
        task_results[task_id] = {
            "selected": len(ids),
            "model_calls_in_saved_rows": sum((row.get("debug") or {}).get("llm_calls", 0) for row in entries),
            "done": sum(row.get("status") == "done" for row in entries),
            "errors": sum(row.get("status") == "error" for row in entries),
            "pending": sum(row.get("status") not in ("done", "error") for row in entries),
            "verified": sum(bool((row.get("result") or {}).get("verified")) for row in entries),
            "reference_samples_passed": sum(bool(item["ok"]) for item in state["sample_checks"].get(task_id, [])),
        }
    summary["tasks"] = task_results
    summary["pipeline_seconds"] = round(time.monotonic() - run_started, 2)
    atomic_json(output / "summary.json", summary)

    if args.submit and packed:
        remaining = deadline - time.monotonic()
        if remaining < 2:
            summary["submission_status"] = "skipped_runtime_budget"
            summary["total_runtime_seconds"] = round(time.monotonic() - run_started, 2)
            atomic_json(output / "summary.json", summary)
            raise ValueError("Runtime budget exhausted before official submission; verified ZIP remains saved locally.")
        submit_started = time.monotonic()
        try:
            summary["submission_status"] = submit(output, timeout=remaining - 1.0)
        except Exception as exc:
            summary["submission_status"] = "failed"
            summary["submission_error"] = str(exc)
            summary["submission_seconds"] = round(time.monotonic() - submit_started, 2)
            summary["total_runtime_seconds"] = round(time.monotonic() - run_started, 2)
            atomic_json(output / "summary.json", summary)
            raise
        summary["submission_seconds"] = round(time.monotonic() - submit_started, 2)
    elif args.submit and not packed:
        print("No independently verified counter-tests were found; nothing was submitted.", flush=True)

    summary["total_runtime_seconds"] = round(time.monotonic() - run_started, 2)
    atomic_json(output / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

    if summary["submission_status"] in {"server_failed", "server_error", "server_rejected", "server_cancelled"}:
        return 1
    if deadline_reached or quota_exhausted:
        return 2
    return 1 if summary["errors"] else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="problems.zip or directory with NUMBER/statement.md")
    parser.add_argument("--config", type=Path, help="Task limits and checker overrides (start from configs/final.template.json)")
    parser.add_argument("--output", type=Path, default=Path("runs/contest"))
    parser.add_argument("--mode", choices=("qwen", "samples", "exhaustive"), default="qwen")
    parser.add_argument("--only", help="Comma-separated pair IDs, e.g. 1-1,7-3")
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--rerun-not-found", action="store_true")
    parser.add_argument("--submit", action="store_true", help="Send the generated ZIP through the official client")
    parser.add_argument("--max-runtime", type=float, help="Wall-clock budget in seconds (maximum 350s for one task, 1740s for multiple tasks)")
    args = parser.parse_args()
    try:
        return asyncio.run(run(args))
    except (ValueError, OSError, sandbox.CompileError, sandbox.UnsupportedLanguage) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted; completed pairs are saved. Re-run the same command to resume.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
