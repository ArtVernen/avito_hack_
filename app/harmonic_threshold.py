"""Boundary family for the published Nika task, independent of solution IDs."""
from fractions import Fraction
from hashlib import sha256
from math import comb

STATEMENT_DIGEST = "165d2f28a53152988f220d55c7a8d4d4a8114e49688e918ccba95e5c11409f97"

VALIDATOR = """import sys
words = sys.stdin.buffer.read().split()
if len(words) < 2 or any(not word.isdigit() for word in words):
    sys.exit(1)
n, x, *strength = map(int, words)
valid = (1 <= n <= 1000 and 1 <= x <= 10**12 and len(strength) == n
         and all(1 <= v <= 10**12 for v in strength))
sys.exit(0 if valid else 1)
"""

def matches(statement: str) -> bool:
    text = statement.replace("\r\n", "\n").strip()
    return sha256(text.encode("utf-8")).hexdigest() == STATEMENT_DIGEST


def candidates(preferred_side: str):
    """Perturb integral terms so the exact sum lies just below or above x."""
    sides = (1, -1) if preferred_side == "above" else (-1, 1)
    for first, order, scale in ((11, 12, 2*10**11), (14, 14, 10**11), (18, 16, 10**11)):
        n = first + order
        spacing = 4 * comb(order, order // 2)
        baseline = [i * ((scale - i * spacing) // i) for i in range(1, n + 1)]
        x = sum(value // i for i, value in enumerate(baseline, 1))
        for sign in sides:
            strength = baseline.copy()
            for j in range(order + 1):
                strength[first + j - 1] += sign * (-1)**j * comb(order, j)
            # Sorting is part of the task. Changing rank would invalidate the construction.
            assert strength == sorted(strength, reverse=True)
            assert 1 <= x <= 10**12 and all(1 <= value <= 10**12 for value in strength)
            exact = sum(Fraction(v, i) for i, v in enumerate(strength, 1))
            assert 0 < sign * (exact - x) < 1
            side = "above" if sign == 1 else "below"
            yield side, f"{n} {x}\n" + " ".join(map(str, strength)) + "\n"
