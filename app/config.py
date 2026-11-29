"""Все настройки в одном месте. Меняются через переменные окружения (.env)."""
import os
import shlex
import sys

from pathlib import Path
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


def cpp_compiler() -> str:
    explicit = os.environ.get("CXX")
    if explicit:
        return explicit
    if sys.platform != "darwin":
        return "g++"
    directories = [Path(d) for d in os.get_exec_path() if d]
    directories.extend(Path(prefix) / "opt/gcc/bin" for prefix in ("/opt/homebrew", "/usr/local"))
    matches = []
    for directory in directories:
        for path in directory.glob("g++-[0-9]*"):
            major = path.name.removeprefix("g++-")
            if major.isdecimal() and path.is_file() and os.access(path, os.X_OK):
                matches.append((int(major), path))
    if matches:
        return str(max(matches, key=lambda entry: entry[0])[1])
    # Report an actionable error only if the selected dataset actually needs C++.
    return "g++-homebrew-missing"


class Settings:
    # --- LLM ---
    llm_provider = _env("LLM_PROVIDER", "qwen")          # mock | qwen | openai | anthropic
    llm_api_key = _env("LLM_API_KEY", "")
    team_api_key = _env("TEAM_API_KEY", "")
    llm_model = _env("LLM_MODEL", "")
    llm_base_url = _env("LLM_BASE_URL", "https://api.openai.com/v1")
    llm_timeout_s = float(_env("LLM_TIMEOUT_S", "90"))
    llm_retries = int(_env("LLM_RETRIES", "2"))
    checker_float_eps = float(_env("CHECKER_FLOAT_EPS", "1e-6"))

    # --- Песочница ---
    solution_python = _env("SOLUTION_PYTHON", sys.executable if sys.platform == "darwin" else "/usr/bin/python3")
    cpp_compiler = cpp_compiler()
    cpp_flags = tuple(shlex.split(_env("CXXFLAGS", "-std=c++17 -O2 -pipe -fmax-errors=3")))
    run_memory_mb = int(_env("RUN_MEMORY_MB", "256"))
    max_output_bytes = int(_env("MAX_OUTPUT_BYTES", str(16_000_000)))
    compile_timeout_s = float(_env("COMPILE_TIMEOUT_S", "30"))
    reference_timeout_s = float(_env("REFERENCE_TIMEOUT_S", "10"))
    default_time_limit_s = float(_env("DEFAULT_TIME_LIMIT_S", "1.0"))
    min_time_limit_s = float(_env("MIN_TIME_LIMIT_S", "1.0"))
    tle_factor = float(_env("TLE_FACTOR", "2.0"))
    tle_grace_s = float(_env("TLE_GRACE_S", "1.0"))

    # --- Агент ---
    job_timeout_s = float(_env("JOB_TIMEOUT_S", "180"))
    stress_seconds = float(_env("STRESS_SECONDS", "30"))
    stress_max_iters = int(_env("STRESS_MAX_ITERS", "300"))
    max_hypotheses = int(_env("MAX_HYPOTHESES", "8"))
    allow_unvalidated = _env("ALLOW_UNVALIDATED", "false").lower() in ("1", "true", "yes", "on")

    # --- Сервер ---
    storage_dir = Path(_env("STORAGE_DIR", "data/countertest")).expanduser().resolve()
    max_concurrent_jobs = int(_env("MAX_CONCURRENT_JOBS", "1"))
    job_ttl_s = float(_env("JOB_TTL_S", "3600"))
    frontend_dir = _env("FRONTEND_DIR", "")


settings = Settings()
