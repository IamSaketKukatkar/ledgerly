"""Parsing and formatting of rupee amounts (Indian and Western digit grouping)."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

# 1,23,456.78 | 123,456.78 | 123456.78 | 2450 ; optional Rs./INR/₹ prefix and (negative) brackets.
MONEY_RE = re.compile(
    r"(?P<neg>[-(])?\s*(?:(?:rs\.?|inr|₹)\s*)?"
    r"(?P<num>\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+\.\d{1,2}|\d+)(?P<close>\))?",
    re.I,
)
DECIMAL_MONEY_RE = re.compile(
    r"(?P<neg>[-(])?\s*(?:(?:rs\.?|inr|₹)\s*)?"
    r"(?P<num>\d{1,3}(?:,\d{2,3})+\.\d{2}|\d+\.\d{2})(?P<close>\))?",
    re.I,
)


def parse_money(text: str | None) -> float | None:
    """Parse one amount such as 'Rs. 1,23,456.50', '2450', '(0.40)' or '-0.40'."""
    if text is None:
        return None
    m = MONEY_RE.search(str(text))
    if not m:
        return None
    value = float(m.group("num").replace(",", ""))
    if m.group("neg"):
        value = -value
    return round(value, 2)


def money_tokens(line: str, decimals_only: bool = True) -> list[tuple[float, str, int]]:
    """All amounts in a line as (value, raw text, start offset)."""
    rx = DECIMAL_MONEY_RE if decimals_only else MONEY_RE
    out = []
    for m in rx.finditer(line):
        value = float(m.group("num").replace(",", ""))
        if m.group("neg") == "-" or (m.group("neg") == "(" and m.group("close")):
            value = -value
        out.append((round(value, 2), m.group("num"), m.start("num")))
    return out


def round2(value: float | Decimal) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def group_indian(integer: int) -> str:
    s = str(abs(integer))
    if len(s) <= 3:
        head = s
    else:
        last3, rest = s[-3:], s[:-3]
        parts = []
        while len(rest) > 2:
            parts.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.insert(0, rest)
        head = ",".join([*parts, last3])
    return ("-" if integer < 0 else "") + head


def fmt_inr(value: float | None, symbol: str = "₹") -> str:
    """1234567.5 -> '₹12,34,567.50'."""
    if value is None:
        return ""
    d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    d = abs(d)
    whole = int(d)
    frac = f"{d - whole:.2f}"[2:]
    return f"{sign}{symbol}{group_indian(whole)}.{frac}"
