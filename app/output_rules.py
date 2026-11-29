"""Conservative recognition of an explicit scalar output tolerance."""
import math
import re

from .dataset import samples


_NUMBER = r"(?:10\s*\^\s*\{?\s*-\s*\d+\s*\}?|(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)"
_TOLERANCE = re.compile(
    r"\b(?:(?P<en>absolute(?:\s+or\s+relative)?|relative)\s+(?:error|difference)"
    r"(?:\s+(?:must|should|will)\s+be|\s+is)?\s*(?:at most|no more than|<=|≤)|"
    r"(?P<ru>абсолютная(?:\s+или\s+относительная)?|относительная)\s+(?:погрешность|ошибка)"
    r"\s*(?:не (?:должна превышать|превышает|более)|<=|≤))\s*"
    r"(?P<value>" + _NUMBER + r")(?=\s*(?:[.!;](?:\s|$)|$))", re.I | re.M
)
_MODE = {
    "absolute": "float_abs", "абсолютная": "float_abs",
    "relative": "float_rel", "относительная": "float_rel",
    "absolute or relative": "float", "абсолютная или относительная": "float",
}
_OUTPUT_SECTION = re.compile(
    r"^\s{0,3}(?:#{1,6}\s+)?(?:\*\*)?(?:output|формат вывода)(?:\*\*)?\s*:?\s*$", re.M | re.I
)


def scalar_tolerance(statement: str) -> dict:
    section = _OUTPUT_SECTION.search(statement)
    if not section:
        return {}
    body = re.split(r"(?m)^\s{0,3}(?:#{1,6}\s+|\*\*|---+\s*$)", statement[section.end():], maxsplit=1)[0]
    body = body.replace("`", "").replace("$", "").replace("−", "-")
    rules = list(_TOLERANCE.finditer(body))
    examples = samples(statement)
    if len(rules) != 1 or not examples:
        return {}
    remaining = _TOLERANCE.sub("", body)
    if re.search(r"\b(?:absolute|relative|абсолютн\w*|относительн\w*)\b", remaining, re.I):
        return {}
    # Multiple numeric fields can have different rules (counts, IDs, coordinates).
    try:
        if any(not math.isfinite(float(answer.strip())) for _, answer in examples):
            return {}
    except ValueError:
        return {}
    rule = rules[0]
    value = re.sub(r"[\s{}]", "", rule["value"]).lower()
    try:
        eps = 10.0 ** int(value[3:]) if value.startswith("10^") else float(value)
    except (ValueError, OverflowError):
        return {}
    if not 0 < eps < 1:
        return {}
    kind = " ".join((rule["en"] or rule["ru"]).lower().split())
    return {"checker": _MODE[kind], "float_eps": eps}
