"""Сравнение ответов. Под конкретное ТЗ меняется ЗДЕСЬ (или подставляется свой checker)."""
from __future__ import annotations

import math
import re


def tokens_equal(expected: str, actual: str) -> bool:
    return expected.split() == actual.split()


def exact_equal(expected: str, actual: str) -> bool:
    return expected.rstrip() == actual.rstrip()


def floats_close(expected: str, actual: str, eps: float = 1e-6, mode: str = "float") -> bool:
    if not math.isfinite(eps) or eps < 0:
        raise ValueError("eps must be finite and nonnegative")
    a, b = expected.split(), actual.split()
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        try:
            fx, fy = float(x), float(y)
        except ValueError:
            if x != y:
                return False
            continue
        if not math.isfinite(fx) or not math.isfinite(fy):
            return False
        scale = {"float_abs": 1.0, "float_rel": abs(fx), "float": max(1.0, abs(fx))}[mode]
        if abs(fx - fy) > eps * scale:
            return False
    return True


CHECKERS = {"tokens": tokens_equal, "exact": exact_equal, "float": floats_close}
SEMANTIC_CHECKERS = ("tournament", "file_manager", "radio", "roof", "beautiful_permutation")
CHECKER_MODES = (*CHECKERS, "float_abs", "float_rel", *SEMANTIC_CHECKERS)


def beautiful_permutation(inp: str, actual: str) -> bool:
    try:
        n = int(inp.strip())
    except ValueError:
        return False
    if not 1 <= n <= 10**6:
        return False
    tokens = actual.split()
    if n in (2, 3):
        return tokens == ["NO", "SOLUTION"]
    if len(tokens) != n:
        return False
    seen = bytearray(n + 1)
    previous = None
    for token in tokens:
        try:
            if not re.fullmatch(r"[+-]?[0-9]+", token):
                return False
            value = int(token)
        except ValueError:
            return False
        if not 1 <= value <= n or seen[value] or (previous is not None and abs(value - previous) == 1):
            return False
        seen[value] = 1
        previous = value
    return True


def file_manager_input(inp: str) -> tuple[list[str], list[int]] | None:
    fields = inp.split()
    try:
        n = int(fields[0])
        if not 1 <= n <= 1000 or len(fields) < n + 2:
            return None
        names = fields[1:n + 1]
        k = int(fields[n + 1])
        targets = list(map(int, fields[n + 2:]))
    except (ValueError, IndexError):
        return None
    if not 1 <= k <= 10 or len(targets) != k or any(not 1 <= v <= n for v in targets):
        return None
    if len(set(names)) != n or any(not 1 <= len(s) <= 2000 or re.fullmatch(r"[a-z]+", s) is None for s in names):
        return None
    return names, targets


def file_manager_costs(inp: str, output: str) -> list[int] | None:
    """Check every declared key, Alt release, cyclic move and requested destination.

    Optimal costs are taken from the supplied author solution, never its exact key sequence.
    """
    parsed = file_manager_input(inp)
    if parsed is None:
        return None
    names, targets = parsed
    n, cursor, at = len(names), 0, 0
    tokens, costs = output.split(), []
    for target in targets:
        if at >= len(tokens) or re.fullmatch(r"[+-]?[0-9]+", tokens[at]) is None:
            return None
        try:
            length = int(tokens[at])
        except ValueError:
            return None
        at += 1
        # Arrow keys always give a route of at most floor(n/2) presses.
        if not 0 <= length <= n // 2 or at + length > len(tokens):
            return None
        keys = tokens[at:at + length]
        at += length
        i = 0
        while i < len(keys):
            key = keys[i]
            i += 1
            if key == "up":
                cursor = (cursor - 1) % n
            elif key == "down":
                cursor = (cursor + 1) % n
            elif key == "Alt":
                letters = []
                while i < len(keys) and re.fullmatch(r"[a-z]", keys[i]) is not None:
                    letters.append(keys[i])
                    i += 1
                if not letters:
                    return None
                prefix = "".join(letters)
                for distance in range(n):
                    candidate = (cursor + distance) % n
                    if names[candidate].startswith(prefix):
                        cursor = candidate
                        break
            else:
                return None
        if cursor != target - 1:
            return None
        costs.append(length)
    return costs if at == len(tokens) else None


def file_manager_valid(inp: str, expected: str, actual: str) -> bool:
    reference_costs = file_manager_costs(inp, expected)
    actual_costs = file_manager_costs(inp, actual)
    return reference_costs is not None and actual_costs == reference_costs


def tournament_input(inp: str) -> tuple[int, list[int]] | None:
    """Landau inequalities for score sequences with 0/1/2 points per match."""
    tokens = inp.split()
    if not tokens or any(re.fullmatch(r"[+-]?[0-9]+", s) is None for s in tokens):
        return None
    try:
        n, *scores = map(int, tokens)
    except ValueError:
        return None
    if not 1 <= n <= 100 or len(scores) != n:
        return None
    if any(not 0 <= s <= 2 * (n - 1) for s in scores):
        return None
    if scores != sorted(scores, reverse=True) or sum(scores) != n * (n - 1):
        return None
    total = 0
    for k, score in enumerate(reversed(scores), 1):
        total += score
        if total < k * (k - 1):
            return None
    return n, scores


def tournament_valid(inp: str, actual: str) -> bool:
    parsed = tournament_input(inp)
    if parsed is None:
        return False
    n, scores = parsed
    # The specification requires exactly n rows with n integers per row.
    lines = actual.strip().splitlines()
    if len(lines) != n:
        return False
    table = []
    for line in lines:
        row = line.split()
        if len(row) != n or any(re.fullmatch(r"[+-]?[0-9]+", s) is None for s in row):
            return False
        try:
            values = list(map(int, row))
        except ValueError:
            return False
        if any(x not in (0, 1, 2) for x in values):
            return False
        table.append(values)
    for i in range(n):
        if table[i][i] != 0 or sum(table[i]) != scores[i]:
            return False
        for j in range(i):
            if table[i][j] + table[j][i] != 2:
                return False
    return True


def compare(expected: str, actual: str, mode: str = "tokens", eps: float = 1e-6) -> bool:
    if mode in ("float", "float_abs", "float_rel"):
        return floats_close(expected, actual, eps, mode)
    if mode not in CHECKERS:
        raise ValueError(f"Unknown output checker: {mode}")
    return CHECKERS[mode](expected, actual)


def check_output(inp: str, expected: str, actual: str, mode: str = "tokens", eps: float = 1e-6) -> bool:
    if mode == "beautiful_permutation":
        return beautiful_permutation(inp, actual)
    if mode in ("radio", "roof"):
        try:
            fields = list(map(int, inp.split()))
            tokens = actual.split()
            answer = expected.split()
            if mode == "radio":
                n = fields[0]
                radius = float(tokens[0])
                colors = tokens[1:]
                if (len(fields) != 1 + 2*n or len(colors) != n or set(colors) - {"1","2"}
                        or not math.isfinite(radius) or abs(radius - float(answer[0])) > 1e-6):
                    return False
                minimum_sq = max(0., 2*radius - 2e-6)**2
                points = list(zip(fields[1::2], fields[2::2]))
                return all((x - points[j][0])**2 + (y - points[j][1])**2 >= minimum_sq
                           for i, (x, y) in enumerate(points) for j in range(i) if colors[i] == colors[j])
            if answer[0] == "NO":
                return tokens == ["NO"]
            n, width, length = fields[:3]
            k = int(answer[1])
            if tokens[:2] != ["YES", str(k)] or len(tokens) != 2+k or len(fields) != 3+6*n:
                return False
            ids = {int(v) for v in tokens[2:]}
            if len(ids) != k or min(ids) < 1 or max(ids) > n:
                return False
            blocks = [fields[3+6*(i-1):3+6*i] for i in ids]
            # The statement guarantees nonoverlap, so full area at a shared height suffices.
            return (max(b[2] for b in blocks) < min(b[5] for b in blocks)
                    and sum((b[3]-b[0])*(b[4]-b[1]) for b in blocks) == width*length)
        except (IndexError, ValueError, OverflowError):
            return False
    if mode == "tournament":
        return tournament_valid(inp, actual)
    if mode == "file_manager":
        return file_manager_valid(inp, expected, actual)
    return compare(expected, actual, mode, eps)
