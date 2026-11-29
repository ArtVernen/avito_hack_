"""Run local release checks from clean state. No API credentials are used."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
# name, pairs, reference samples, expected verified pairs, expected error IDs
SUITES = [
    ("layout-demo", 3, 2, {"1-1", "1-2"}, set()),
    ("extra", 10, 11, {"1-1", "2-1", "3-1", "4-1", "5-1"}, set()),
    ("cses", 10, 5, {"1068-1", "1071-1", "1083-1", "1094-1"}, set()),
    ("open", 25, 11, set(), {"2-5"}),
]


def check_suite(folder, name, pairs, samples, verified, errors):
    output = folder / name
    cmd = [sys.executable, "scripts/run_contest.py", f"benchmarks/{name}.zip",
           "--mode", "samples", "--output", str(output)]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=240)
    try:
        state = json.loads((output / "state.json").read_text())
        summary = json.loads((output / "summary.json").read_text())
        entries = state["entries"]
        found = {key for key, row in entries.items() if (row.get("result") or {}).get("verified")}
        failed = {key for key, row in entries.items() if row.get("status") == "error"}
        checked = sum(item["ok"] for group in state["sample_checks"].values() for item in group)
        ok = (proc.returncode == int(bool(errors)) and checked == samples and
              summary["processed_this_run"] == pairs and summary["processed"] == pairs - len(errors)
              and found == verified and failed == errors and summary["submission_status"] == "disabled")
        if name == "open":
            ok = ok and "DFS" in (entries["2-5"].get("error") or "")
    except (KeyError, ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        ok = False
    if not ok:
        raise RuntimeError(f"{name}: unexpected result\n{proc.stdout}\n{proc.stderr}")
    print(f"{name}: PASS | samples={checked} | pairs={pairs} | verified={len(found)} | "
          f"errors={len(failed)} | seconds={summary['total_runtime_seconds']:.2f}", flush=True)


def main():
    for filename in ("test_release_checks.py", "test_sample_formats.py", "test_output_rules.py"):
        subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", filename],
                       check=True, cwd=ROOT)
    with tempfile.TemporaryDirectory(prefix="countertest-check-") as tmp:
        for suite in SUITES:
            check_suite(Path(tmp), *suite)


if __name__ == "__main__":
    main()
