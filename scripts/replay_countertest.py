"""Replay original sources and measure child CPU; never submits a test."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import resource
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import sandbox
from app.checker import CHECKER_MODES, check_output
from app.config import settings
from app.dataset import LANGUAGES
from app.storage import atomic_json


def run_measured(program, text, timeout):
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = program.run(text, timeout)
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
    return result, {
        "process_status": result.status,
        "cpu_seconds": round(cpu, 6),
        "wall_ms": result.time_ms,
        "observed_peak_rss_bytes": result.observed_peak_rss_bytes,
        "returncode": result.returncode,
        "stdout_sha256": hashlib.sha256(result.stdout.encode()).hexdigest(),
        "stdout_preview": result.stdout[:1000],
        "stderr_tail": result.stderr[-1000:],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--buggy", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--validator", type=Path, help="Optional executable Python input validator")
    parser.add_argument("--tle-threshold", type=float, required=True, help="Actual organizer CPU threshold, seconds")
    parser.add_argument("--checker", choices=CHECKER_MODES, default="tokens")
    parser.add_argument("--float-eps", type=float, default=settings.checker_float_eps)
    parser.add_argument("--memory-mib", type=int, default=256)
    parser.add_argument("--max-input-bytes", type=int, required=True)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--wall-timeout", type=float, default=10)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    for name in ["tle_threshold", "wall_timeout"]:
        if not math.isfinite(getattr(args, name)) or getattr(args, name) <= 0:
            parser.error(name + " must be positive and finite")
    if not 2 <= args.repeat <= 10 or args.memory_mib <= 0 or args.max_input_bytes <= 0:
        parser.error("Use 2..10 repeats and positive resource bounds")
    if not math.isfinite(args.float_eps) or args.float_eps < 0:
        parser.error("--float-eps must be finite and nonnegative")
    raw = args.input.read_bytes()
    if not raw or len(raw) > args.max_input_bytes:
        parser.error("Input is empty or exceeds --max-input-bytes")
    text = raw.decode("utf-8")
    for source in [args.reference, args.buggy]:
        if source.suffix not in LANGUAGES:
            parser.error("Unsupported source extension: " + source.suffix)
    report = {
        "input": {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
        "sources": {name: {"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                    for name, path in [("reference", args.reference), ("buggy", args.buggy)]},
        "environment": {"platform": platform.platform(), "machine": platform.machine(),
                        "python": sys.version, "python_executable": sys.executable,
                        "cpp_compiler": shutil.which(settings.cpp_compiler) or settings.cpp_compiler,
                        "cpp_flags": list(settings.cpp_flags), "limits_enabled": sandbox.LIMITS_ENABLED},
        "limits": {"cpu_tle_threshold_s": args.tle_threshold, "wall_timeout_s": args.wall_timeout,
                   "memory_mib": args.memory_mib, "max_input_bytes": args.max_input_bytes},
        "checker": args.checker, "float_eps": args.float_eps,
        "input_validity": "not_independently_checked", "trials": [],
        "local_counterexample_reproduced": False, "server_verified": False,
        "note": "CPU evidence depends on this environment. Input validity needs a suitable validator. No submission is performed.",
    }
    if any(path.suffix == ".cpp" for path in [args.reference, args.buggy]):
        compiler = subprocess.run([settings.cpp_compiler, "--version"], capture_output=True, text=True, timeout=5)
        report["environment"]["cpp_version"] = compiler.stdout.splitlines()[:1]
    with tempfile.TemporaryDirectory(prefix="countertest-replay-") as temporary:
        folder = Path(temporary)
        if args.validator:
            validator = sandbox.build("python", args.validator.read_text(), folder, "validator", 1024)
            validation, row = run_measured(validator, text, args.wall_timeout)
            report["validator"] = row
            report["input_validity"] = "accepted_by_supplied_validator" if validation.status == "ok" else "validator_rejected"
            if validation.status != "ok":
                report["failure"] = "Input validator did not accept the test"
                atomic_json(args.report, report)
                print(json.dumps({"failure": report["failure"], "report": str(args.report.resolve())}))
                return 1
        reference = sandbox.build(LANGUAGES[args.reference.suffix], args.reference.read_text(), folder, "reference", args.memory_mib)
        buggy = sandbox.build(LANGUAGES[args.buggy.suffix], args.buggy.read_text(), folder, "buggy", args.memory_mib)
        ref, row = run_measured(reference, text, args.wall_timeout)
        report["reference"] = row
        if ref.status != "ok" or not check_output(text, ref.stdout, ref.stdout, args.checker, args.float_eps):
            report["failure"] = "Reference execution/output could not be used"
            atomic_json(args.report, report)
            print(json.dumps({"failure": report["failure"], "report": str(args.report.resolve())}))
            return 1
        for _ in range(args.repeat):
            result, row = run_measured(buggy, text, args.wall_timeout)
            if result.status == "re":
                verdict = "RE"
            elif row["cpu_seconds"] > args.tle_threshold:
                verdict = "TLE"
            elif result.status == "tle":
                verdict = "WALL_TIMEOUT_CPU_UNCONFIRMED"
            else:
                verdict = "OK" if check_output(text, ref.stdout, result.stdout, args.checker, args.float_eps) else "WA"
            row["local_verdict"] = verdict
            report["trials"].append(row)
            atomic_json(args.report, report)
        verdicts = {row["local_verdict"] for row in report["trials"]}
        report["local_counterexample_reproduced"] = len(verdicts) == 1 and verdicts <= {"WA", "RE", "TLE"}
    atomic_json(args.report, report)
    print(json.dumps({"local_counterexample_reproduced": report["local_counterexample_reproduced"],
                      "input_validity": report["input_validity"],
                      "trials": [{"verdict": r["local_verdict"], "cpu_s": r["cpu_seconds"], "wall_ms": r["wall_ms"]}
                                 for r in report["trials"]], "report": str(args.report.resolve())}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
