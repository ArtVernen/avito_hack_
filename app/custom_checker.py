"""Adapter for a trusted task checker running in the same sandbox as solutions."""
import json


def accepts(program, stdin: str, expected: str, actual: str) -> bool:
    payload = json.dumps({"input": stdin, "expected": expected, "actual": actual}, ensure_ascii=False)
    result = program.run(payload, 5.0)
    if result.status != "ok" or result.stdout.strip() not in {"ACCEPT", "REJECT"}:
        raise ValueError("Custom checker failed or returned neither ACCEPT nor REJECT")
    return result.stdout.strip() == "ACCEPT"
