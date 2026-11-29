"""Structured input families for the contest's masked-XOR interval problem."""
import hashlib
import random

STATEMENT_HASH = "85ade94d5fcb9872c113e582de552ab625be59924e664f7725310556a6c3d54e"
SIZE = 200_000
HIGH_BIT = 1 << 17
FULL_MASK = (1 << 18) - 1
FAMILIES = ("gap", "peaks", "sparse")
DESCRIPTIONS = ("gap: two distant endpoints separated by a plateau; peaks: ordered groups "
                "of near-maximum masks; sparse: separated maxima and varying unmasked prefix bits")


def matches(statement):
    return hashlib.sha256(statement.replace("\r\n", "\n").encode()).hexdigest() == STATEMENT_HASH


VALIDATOR = """import sys
lines = iter(sys.stdin.read().splitlines())
t = int(next(lines))
assert 1 <= t <= 10000
total = 0
for _ in range(t):
    n = int(next(lines))
    a = list(map(int, next(lines).split()))
    total += n
    assert 2 <= n <= 200000 and total <= 200000
    assert len(a) == n and all(0 <= x < 262144 for x in a)
assert all(not line.strip() for line in lines)
"""


def ordered_peaks(rng):
    prefixes = [0]
    # Each pair shares its upper-bit label. Vary only the low seven
    # bits of the peak and keep the background in a separate label range.
    for i in range(960):
        label = (i + 1) << 7
        prefixes.extend((label, FULL_MASK ^ label ^ (i // 8)))
    prefixes.extend(rng.randrange(961 << 7, HIGH_BIT) for _ in range(SIZE + 1 - len(prefixes)))
    return [x ^ y for x, y in zip(prefixes, prefixes[1:])][::-1]


def sparse_masks(rng):
    mask = HIGH_BIT | 7
    previous = 7
    values = []
    for group in range(6):
        phase = group % 2
        offset = mask if phase else 0
        for _ in range(SIZE // 6 - 2):
            prefix = ((rng.randrange(HIGH_BIT) & ~7) | (7 - phase)) ^ offset
            values.append(previous ^ prefix)
            previous = prefix
        prefix = ((previous & (HIGH_BIT - 8)) | group) ^ offset
        values.extend((previous ^ prefix, mask))
        previous = prefix ^ mask
    return values


def make_input(family, seed):
    rng = random.Random(seed)
    if family == "peaks":
        values = ordered_peaks(rng)
    elif family == "sparse":
        values = sparse_masks(rng)
    elif family == "gap":
        values = [7, 1] + [0] * 8192 + [1]
    else:
        raise ValueError(f"Unknown interval input family: {family}")
    return f"1\n{len(values)}\n" + " ".join(map(str, values)) + "\n"
