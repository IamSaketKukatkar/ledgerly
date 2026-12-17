"""GSTIN structure, check digit and Indian state codes."""

from __future__ import annotations

import re
from dataclasses import dataclass

CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# GST state and union territory codes, as printed in "Place of Supply".
STATES: dict[str, str] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
}

# Common alternative spellings seen on invoices.
_ALIASES = {
    "new delhi": "07",
    "nct of delhi": "07",
    "orissa": "21",
    "pondicherry": "34",
    "tamilnadu": "33",
    "j&k": "01",
    "jammu & kashmir": "01",
    "andaman & nicobar islands": "35",
    "daman and diu": "26",
    "dadra and nagar haveli": "26",
}

GSTIN_SHAPE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
# Loose pattern used to find candidates in text (any 15 alphanumerics that start with 2 digits).
GSTIN_CANDIDATE = re.compile(r"\b[0-9]{2}[A-Z0-9]{13}\b")


def check_char(first14: str) -> str:
    """Return the GSTIN check character for the first 14 characters (Luhn mod 36)."""
    total = 0
    for i, ch in enumerate(first14.upper()):
        value = CHARSET.index(ch)
        product = value * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return CHARSET[(36 - total % 36) % 36]


@dataclass(frozen=True)
class GstinResult:
    ok: bool
    reason: str = ""


def validate_gstin(gstin: str | None) -> GstinResult:
    """Check length, structure, state code and check digit. Reasons are plain language."""
    if not gstin:
        return GstinResult(False, "GSTIN is missing.")
    g = gstin.strip().upper()
    if len(g) != 15:
        return GstinResult(False, f"GSTIN has {len(g)} characters; a GSTIN always has 15.")
    if any(c not in CHARSET for c in g):
        return GstinResult(False, "GSTIN contains characters other than letters and digits.")
    if not GSTIN_SHAPE.match(g):
        return GstinResult(
            False,
            "GSTIN does not follow the pattern: 2-digit state code, 10-character PAN, "
            "entity number, the letter Z, then a check character.",
        )
    if g[:2] not in STATES:
        return GstinResult(False, f"GSTIN starts with {g[:2]}, which is not a GST state code.")
    expected = check_char(g[:14])
    if g[14] != expected:
        return GstinResult(
            False,
            f"Check character is {g[14]} but should be {expected}: "
            "the GSTIN has a typo or was misread.",
        )
    return GstinResult(True)


def is_valid_gstin(gstin: str | None) -> bool:
    return validate_gstin(gstin).ok


def make_gstin(state: str, pan: str, entity: str = "1") -> str:
    """Build a checksum-valid GSTIN from a state code, PAN and entity number."""
    body = f"{state}{pan.upper()}{entity}Z"
    return body + check_char(body)


def state_name(code: str | None) -> str:
    return STATES.get(code or "", "")


def state_code_from_text(text: str | None) -> str | None:
    """Resolve '29-Karnataka', 'Karnataka (29)', 'KARNATAKA' or '29' to a state code."""
    if not text:
        return None
    t = text.strip()
    m = re.search(r"\b(\d{2})\b", t)
    if m and m.group(1) in STATES:
        return m.group(1)
    low = re.sub(r"[^a-z& ]", " ", t.lower())
    low = re.sub(r"\s+", " ", low).strip()
    for alias, code in _ALIASES.items():
        if alias in low:
            return code
    best: tuple[int, str] | None = None
    for code, name in STATES.items():
        n = name.lower()
        if n in low and (best is None or len(n) > best[0]):
            best = (len(n), code)
    return best[1] if best else None


def format_state(code: str | None) -> str:
    if not code:
        return ""
    name = state_name(code)
    return f"{code}-{name}" if name else code
