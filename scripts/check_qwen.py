"""Run genuine Qwen evaluation on each bundled task pack, without submitting."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import settings
from app.storage import atomic_json

PACKS = ("nika", "open", "cses", "extra", "layout-demo", "polygon-1", "polygon-2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packs", nargs="+", choices=PACKS, default=PACKS)
    parser.add_argument("--output", type=Path, help="Reuse a prior directory to resume")
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--rerun-not-found", action="store_true")
    args = parser.parse_args()
    if not settings.team_api_key or settings.llm_provider.lower() != "qwen":
        parser.error("Set TEAM_API_KEY and LLM_PROVIDER=qwen in .env")
    target = args.output or ROOT / "runs" / datetime.now(timezone.utc).strftime("qwen-%Y%m%d-%H%M%S-%f")
    target = target.resolve()
    target.mkdir(parents=True, exist_ok=True)
    print(f"Qwen benchmark output: {target}", flush=True)
    report = {}
    code = 0
    for pack in dict.fromkeys(args.packs):
        folder = target / pack
        summary = folder / "summary.json"
        previous = summary.stat().st_mtime_ns if summary.exists() else None
        cmd = [sys.executable, str(ROOT / "run_closed_eval.py"), str(ROOT / "benchmarks" / f"{pack}.zip"),
               "--mode", "qwen", "--no-submit", "--output", str(folder)]
        if args.retry_errors:
            cmd.append("--retry-errors")
        if args.rerun_not_found:
            cmd.append("--rerun-not-found")
        result = subprocess.run(cmd, cwd=ROOT)
        fresh = summary.is_file() and summary.stat().st_mtime_ns != previous
        data = json.loads(summary.read_text()) if fresh else {}
        report[pack] = {"exit_code": result.returncode, "summary": data}
        atomic_json(target / "benchmark.json", report)
        if result.returncode:
            code = max(code, result.returncode)
        if not fresh or data.get("quota_exhausted"):
            break
    return code


if __name__ == "__main__":
    raise SystemExit(main())
