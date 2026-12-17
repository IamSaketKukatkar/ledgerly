"""Rule-based invoice extraction: labelled regexes plus layout heuristics.

The input is layout-preserving text (columns separated by runs of spaces), either from
``pdftext.read_pdf`` or pasted by the user. Each value carries a confidence that reflects
how it was found: a labelled match is trusted more than a positional guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .gstin import GSTIN_CANDIDATE, STATES, state_code_from_text
from .models import ExtractedField, LineItem, TaxLine
from .money import DECIMAL_MONEY_RE, money_tokens

# ----------------------------------------------------------------------------- lines


@dataclass
class Segment:
    text: str
    start: int


@dataclass
class Line:
    idx: int
    raw: str
    segments: list[Segment]

    @property
    def flat(self) -> str:
        return re.sub(r"\s+", " ", self.raw).strip()


def split_lines(text: str) -> list[Line]:
    """Split text into lines; each line into column segments separated by 3+ spaces or tabs."""
    out: list[Line] = []
    for raw in text.replace("\t", "    ").splitlines():
        if not raw.strip():
            continue
        segs = [
            Segment(re.sub(r" {2}", " ", m.group(0)).strip(), m.start())
            for m in re.finditer(r"\S+(?: {1,2}\S+)*", raw)
        ]
        out.append(Line(len(out), raw.rstrip(), segs))
    return out


# ----------------------------------------------------------------------------- dates

MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_PATTERNS = [
    re.compile(r"(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})"),
    re.compile(r"(?P<d>\d{1,2})[/.\-](?P<m>\d{1,2})[/.\-](?P<y>\d{4}|\d{2})\b"),
    re.compile(
        rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[\s\-]*(?P<mon>{_MON})[\s,\-]*(?P<y>\d{{4}}|\d{{2}})\b",
        re.I,
    ),
    re.compile(rf"(?P<mon>{_MON})\s+(?P<d>\d{{1,2}}),?\s+(?P<y>\d{{4}})", re.I),
]


def parse_date(text: str) -> tuple[str | None, str]:
    """Return (ISO date, matched text). Day-first, as on Indian invoices."""
    for rx in DATE_PATTERNS:
        m = rx.search(text)
        if not m:
            continue
        g = m.groupdict()
        try:
            year = int(g["y"])
            if year < 100:
                year += 2000
            month = MONTHS[g["mon"][:3].lower()] if g.get("mon") else int(g["m"])
            return date(year, month, int(g["d"])).isoformat(), m.group(0)
        except (ValueError, KeyError):
            continue
    return None, ""


# ----------------------------------------------------------------------------- patterns

VENDOR_HEAD = re.compile(
    r"^(?:billed\s*by|bill\s*from|sold\s*by|supplier|seller|from|vendor)\b", re.I
)
BUYER_HEAD = re.compile(
    r"^(?:billed\s*to|bill\s*to|buyer|customer|recipient|consignee|ship\s*to|sold\s*to|m/s)\b",
    re.I,
)
GSTIN_LABEL = re.compile(
    r"(?:gstin(?:\s*/\s*uin)?|gst\s*(?:no|number|reg(?:istration)?\s*no)\.?|gst\s*in)"
    r"\s*[:#\-]?\s*(?P<v>[0-9][0-9A-Z]{9,17})\b",
    re.I,
)
INVOICE_NO = re.compile(
    r"\b(?:tax\s*)?(?:invoice|inv|bill)\.?\s*(?:no|number|num|#)\.?\s*[:#.\-]?\s*"
    r"(?P<v>[A-Z0-9][A-Z0-9/\-_.]*)",
    re.I,
)
DATE_LABELS = [
    (re.compile(r"\b(?:invoice|inv|bill)\.?\s*date\b\s*[:.\-]?", re.I), 0.95),
    (re.compile(r"\bdate\s*of\s*(?:invoice|issue)\b\s*[:.\-]?", re.I), 0.95),
    (re.compile(r"\bdated\b\s*[:.\-]?", re.I), 0.9),
    (re.compile(r"(?<!due )\b(?:date|dt)\b\.?\s*[:.\-]?", re.I), 0.8),
]
POS_LABEL = re.compile(r"(?:place\s*of\s*supply|\bpos\b)\s*[:.\-]?\s*(?P<v>.*)", re.I)
STATE_ABBR = {
    "MH": "27", "KA": "29", "TN": "33", "DL": "07", "GJ": "24", "RJ": "08", "KL": "32",
    "TS": "36", "TG": "36", "AP": "37", "UP": "09", "WB": "19", "HR": "06", "PB": "03",
    "MP": "23", "GA": "30", "OD": "21", "BR": "10", "CG": "22", "JH": "20", "UK": "05",
}  # fmt: skip

TAXABLE_LABEL = re.compile(
    r"(?:total\s*taxable\s*(?:value|amount)|taxable\s*(?:value|amount)|sub\s*-?\s*total|"
    r"total\s*before\s*tax|amount\s*before\s*tax|net\s*taxable)",
    re.I,
)
TOTAL_LABELS = [
    (re.compile(r"grand\s*total", re.I), 0.97),
    (re.compile(r"(?:invoice\s*total|total\s*invoice\s*(?:value|amount))", re.I), 0.95),
    (re.compile(r"(?:amount\s*payable|net\s*payable|total\s*payable|balance\s*due)", re.I), 0.93),
    (re.compile(r"net\s*amount", re.I), 0.9),
    (re.compile(r"total\s*\((?:inr|rs\.?)\)|total\s*amount|total\s*value", re.I), 0.9),
]
ROUND_LABEL = re.compile(r"(?:round(?:ing|ed)?\s*-?\s*off|r/off)", re.I)
TAX_KIND = [
    ("CGST", re.compile(r"\b(?:cgst|central\s*(?:gst|tax))\b", re.I)),
    ("SGST", re.compile(r"\b(?:sgst|utgst|state\s*(?:gst|tax)|ut\s*tax)\b", re.I)),
    ("IGST", re.compile(r"\b(?:igst|integrated\s*(?:gst|tax))\b", re.I)),
    ("CESS", re.compile(r"\bcess\b", re.I)),
]
PCT = re.compile(r"(\d{1,2}(?:\.\d{1,2})?)\s*%")
TITLE_WORDS = re.compile(
    r"^(?:tax\s*invoice|invoice|bill(?:\s*of\s*supply)?|original(?:\s*for\s*recipient)?|"
    r"duplicate(?:\s*for\s*transporter)?|triplicate|cash\s*memo|estimate|receipt|page\s*\d+)",
    re.I,
)
COMPANY_HINT = re.compile(
    r"\b(?:pvt|private|ltd|limited|llp|inc|co\.?|company|corporation|works|traders|"
    r"enterprises|industries|suppl(?:y|ies)|solutions|services|logistics|labs?|studio|"
    r"electricals|collective|suites|pantry|stores?|agency|associates|& sons)\b",
    re.I,
)
TABLE_HEAD_COLS = re.compile(r"\b(?:hsn|sac)\b", re.I)
AMOUNT_HEAD = re.compile(r"\b(?:amount|value|total)\b", re.I)
QTY_RATE_IN_DESC = re.compile(r"\(\s*(\d+(?:\.\d+)?)\s*[x×]\s*([\d,]+\.\d{2})\s*\)", re.I)
SLABS = (0.0, 0.1, 0.25, 1.5, 3.0, 5.0, 6.0, 12.0, 18.0, 28.0, 40.0)


def _f(value, conf: float, raw: str = "") -> ExtractedField:
    if value in (None, ""):
        return ExtractedField()
    return ExtractedField(value=value, confidence=round(conf, 2), source="rules", raw=raw)


@dataclass
class RuleResult:
    fields: dict[str, ExtractedField] = field(default_factory=dict)
    line_items: list[LineItem] = field(default_factory=list)
    tax_lines: list[TaxLine] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------- parties


def _segment_at(line: Line, col: int) -> Segment | None:
    """The segment in this line that sits in the same column as ``col``."""
    best = None
    for s in line.segments:
        if s.start <= col + 2:
            best = s
    if best and abs(best.start - col) <= 6:
        return best
    return None


def _clean_name(s: str) -> str:
    s = re.sub(r"^(?:m/s\.?|name\s*:)\s*", "", s, flags=re.I).strip(" :,-")
    s = re.split(r",\s*(?=[A-Z0-9][a-z]*\s*\d{6}|\d)", s)[0]  # drop ", Pune 411045"
    return s.strip(" :,-")


def _is_name_like(s: str) -> bool:
    if len(s) < 3 or not re.search(r"[A-Za-z]{3}", s):
        return False
    if TITLE_WORDS.match(s) or GSTIN_LABEL.search(s) or INVOICE_NO.search(s):
        return False
    if re.match(r"^(?:phone|tel|mobile|email|e-mail|www\.|state|address|gstin|pan)\b", s, re.I):
        return False
    return not re.search(r"\b\d{6}\b", s)  # PIN codes mean an address line


def find_parties(lines: list[Line]) -> dict[str, ExtractedField]:
    out: dict[str, ExtractedField] = {}
    # 1) explicit section headers ("Billed By", "Bill To", "Customer", "M/s ...").
    for i, ln in enumerate(lines):
        for seg in ln.segments:
            for role, rx in (("vendor", VENDOR_HEAD), ("buyer", BUYER_HEAD)):
                m = rx.match(seg.text)
                if not m or f"{role}_name" in out:
                    continue
                rest = seg.text[m.end() :]
                rest = re.sub(r"^\s*(?:\([^)]*\))?\s*[:\-]?\s*", "", rest)
                if _is_name_like(_clean_name(rest)):
                    name = _clean_name(rest)
                    out[f"{role}_name"] = _f(name, 0.88, name)
                    continue
                for nxt in lines[i + 1 : i + 3]:
                    s2 = _segment_at(nxt, seg.start)
                    if s2 and _is_name_like(s2.text):
                        name = _clean_name(s2.text)
                        out[f"{role}_name"] = _f(name, 0.9, name)
                        break
    # 2) vendor fallback: the first name-like line at the top of the document.
    if "vendor_name" not in out:
        for ln in lines[:8]:
            if BUYER_HEAD.match(ln.segments[0].text):
                break
            seg = ln.segments[0]
            if _is_name_like(seg.text):
                name = _clean_name(seg.text)
                conf = 0.85 if COMPANY_HINT.search(name) else 0.65
                out["vendor_name"] = _f(name, conf, name)
                break
    return out


def find_gstins(lines: list[Line]) -> dict[str, ExtractedField]:
    """Find GSTINs and decide whose they are from labels, section headers and order."""
    found: list[tuple[str, str, float]] = []  # (gstin, role or "", confidence)
    col_role: dict[int, str] = {}
    current = "vendor"
    seen: set[tuple[int, int]] = set()
    for ln in lines:
        for seg in ln.segments:
            if VENDOR_HEAD.match(seg.text):
                col_role[seg.start] = "vendor"
                current = "vendor"
            elif BUYER_HEAD.match(seg.text):
                col_role[seg.start] = "buyer"
                current = "buyer"
        for seg in ln.segments:
            cands = [
                (m.group("v").upper(), m.start("v"), True) for m in GSTIN_LABEL.finditer(seg.text)
            ]
            cands += [
                (m.group(0), m.start(), False) for m in GSTIN_CANDIDATE.finditer(seg.text.upper())
            ]
            for value, pos, labelled in cands:
                key = (ln.idx, seg.start + pos)
                if key in seen or not re.match(r"^\d{2}[A-Z]", value):
                    continue
                seen.add(key)
                before = seg.text[:pos].lower()
                if re.search(r"buyer|customer|recipient|bill(?:ed)?\s*to|consignee|party", before):
                    role, conf = "buyer", 0.95
                elif re.search(r"supplier|seller|vendor|our\b", before):
                    role, conf = "vendor", 0.95
                else:
                    cols = [c for c in col_role if abs(c - seg.start) <= 6]
                    if cols:
                        role, conf = col_role[cols[0]], 0.9
                    else:
                        role, conf = current, 0.85
                if not labelled:
                    conf -= 0.1
                found.append((value, role, conf))
    out: dict[str, ExtractedField] = {}
    for value, role, conf in found:
        key = f"{role}_gstin"
        if key not in out:
            out[key] = _f(value, conf, value)
    # A lone unassigned second GSTIN: order on the page is the last resort.
    if "buyer_gstin" not in out:
        others = [g for g, _, _ in found if g != out.get("vendor_gstin", ExtractedField()).value]
        if others:
            out["buyer_gstin"] = _f(others[0], 0.6, others[0])
    return out


# ----------------------------------------------------------------------------- header


def find_header(lines: list[Line]) -> dict[str, ExtractedField]:
    out: dict[str, ExtractedField] = {}
    for ln in lines:
        m = INVOICE_NO.search(ln.flat)
        if m and re.search(r"\d", m.group("v")) and "invoice_number" not in out:
            v = m.group("v").rstrip(".-/")
            out["invoice_number"] = _f(v, 0.95, v)
    for rx, conf in DATE_LABELS:
        if "invoice_date" in out:
            break
        for ln in lines:
            for m in rx.finditer(ln.flat):
                if re.search(r"due\s*$", ln.flat[: m.start()], re.I):
                    continue
                iso, raw = parse_date(ln.flat[m.end() : m.end() + 24])
                if iso:
                    out["invoice_date"] = _f(iso, conf, raw)
                    break
            if "invoice_date" in out:
                break
    for ln in lines:
        for seg in ln.segments:
            m = POS_LABEL.search(seg.text)
            if not m:
                continue
            value = m.group("v").strip()
            code = STATE_ABBR.get(value.upper().strip(" .")) or state_code_from_text(value)
            if code:
                raw = value
                out["place_of_supply"] = _f(code, 0.95, raw)
                break
        if "place_of_supply" in out:
            break
    return out


# ----------------------------------------------------------------------------- tables


def _num(tok: str) -> float | None:
    t = tok.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def _is_money(tok: str) -> bool:
    return bool(DECIMAL_MONEY_RE.fullmatch(tok))


def _is_hsn(tok: str) -> bool:
    return bool(re.fullmatch(r"\d{4}|\d{6}|\d{8}", tok))


def parse_item_row(text: str) -> LineItem | None:
    """Parse one table row such as '2 Visiting cards 4911 1898 Nos 1.10 2,087.80'."""
    toks = text.split()
    if len(toks) < 3 or not _is_money(toks[-1]):
        return None
    amount = _num(toks[-1])
    if amount is None:
        return None
    # Tokens between the description and the amount: numbers, units, percentages.
    qty = rate = None
    qi = ri = None
    for j in range(len(toks) - 2, 0, -1):
        rv = _num(toks[j])
        if rv is None or not _is_money(toks[j]):
            continue
        for i in range(j - 1, max(j - 4, -1), -1):
            qv = _num(toks[i])
            if qv is None or qv <= 0 or "%" in toks[i]:
                continue
            if abs(qv * rv - amount) <= max(0.05, amount * 0.0005):
                qty, rate, qi, ri = qv, rv, i, j
                break
        if qi is not None:
            break
    tail_start = qi if qi is not None else len(toks) - 1
    # HSN/SAC: the nearest 4/6/8-digit token to the left of the quantity (or amount).
    hi = None
    for i in range(tail_start - 1, 0, -1):
        if _is_hsn(toks[i]):
            hi = i
            break
        if re.search(r"[A-Za-z]{3,}", toks[i]) and not re.fullmatch(r"[A-Za-z]{1,5}\.?", toks[i]):
            break
    if hi is None:
        return None
    desc_toks = toks[:hi]
    if desc_toks and re.fullmatch(r"\d{1,3}\.?", desc_toks[0]):
        desc_toks = desc_toks[1:]
    desc = " ".join(desc_toks)
    if not re.search(r"[A-Za-z]{2}", desc):
        return None
    gst = None
    unit = ""
    for t in toks[hi + 1 : len(toks) - 1]:
        pm = PCT.fullmatch(t)
        if pm:
            gst = float(pm.group(1))
        elif (
            re.fullmatch(r"[A-Za-z]{1,6}\.?", t)
            and qi is not None
            and (ri is None or toks.index(t) < ri)
        ):
            unit = t
    conf = 0.9
    if qty is None:
        m = QTY_RATE_IN_DESC.search(desc)
        if m:
            q, r = float(m.group(1)), float(m.group(2).replace(",", ""))
            if abs(q * r - amount) <= 0.05:
                qty, rate = q, r
            desc = (desc[: m.start()] + desc[m.end() :]).strip()
        else:
            conf = 0.8  # services rows often print only an amount
    return LineItem(
        description=desc,
        hsn=toks[hi],
        quantity=qty,
        unit=unit,
        rate=rate,
        amount=amount,
        gst_rate=gst,
        confidence=conf,
    )


def _is_totals_line(text: str) -> bool:
    return bool(
        TAXABLE_LABEL.search(text)
        or any(rx.search(text) for rx, _ in TOTAL_LABELS)
        or any(rx.search(text) for _, rx in TAX_KIND)
        or ROUND_LABEL.search(text)
    )


def find_items(lines: list[Line]) -> list[LineItem]:
    items: list[LineItem] = []
    in_table = False
    for ln in lines:
        text = ln.flat
        if TABLE_HEAD_COLS.search(text) and AMOUNT_HEAD.search(text) and not money_tokens(text):
            if items:
                break  # a second table (HSN summary) starts
            in_table = True
            continue
        if not in_table:
            continue
        if _is_totals_line(text) and not items:
            continue
        item = parse_item_row(text)
        if item:
            items.append(item)
        elif items and (_is_totals_line(text) or money_tokens(text)):
            break
    return items


def _kind_of(text: str) -> str | None:
    for kind, rx in TAX_KIND:
        if rx.search(text):
            return kind
    return None


def find_taxes(lines: list[Line], taxable: float | None) -> tuple[list[TaxLine], list[str]]:
    notes: list[str] = []
    labelled: list[TaxLine] = []
    totals_only: list[TaxLine] = []
    summary: dict[tuple[str, float], float] = {}
    summary_kinds: list[str] = []
    for ln in lines:
        text = ln.flat
        money = money_tokens(text)
        # HSN-wise tax summary header: remember the column order of the tax kinds.
        if not money and re.search(r"taxable", text, re.I) and _kind_of(text):
            summary_kinds = [k for k, rx in TAX_KIND for _ in rx.finditer(text) if k != "CESS"]
            summary_kinds = sorted(set(summary_kinds), key=lambda k: text.upper().find(k))
            continue
        toks = text.split()
        if summary_kinds and toks and _is_hsn(toks[0]) and PCT.search(text):
            pairs = re.findall(r"(\d{1,2}(?:\.\d{1,2})?)\s*%\s+([\d,]+\.\d{2})", text)
            for kind, (rate, amt) in zip(summary_kinds, pairs, strict=False):
                key = (kind, float(rate))
                summary[key] = round(summary.get(key, 0.0) + float(amt.replace(",", "")), 2)
            continue
        kind = _kind_of(text)
        if not kind or not money or TAXABLE_LABEL.search(text):
            continue
        if re.match(r"^\s*\d+\s", text) and parse_item_row(text):
            continue
        amount = money[-1][0]
        pct = PCT.search(text)
        if pct:
            labelled.append(
                TaxLine(kind=kind, rate=float(pct.group(1)), amount=amount, confidence=0.95)
            )
        else:
            totals_only.append(TaxLine(kind=kind, rate=None, amount=amount, confidence=0.8))
    if labelled:
        return labelled, notes
    if summary:
        lines_out = [
            TaxLine(kind=k, rate=r, amount=a, confidence=0.9) for (k, r), a in summary.items()
        ]
        # Agreement with the printed "Total CGST" style lines raises confidence.
        for t in totals_only:
            got = round(sum(x.amount for x in lines_out if x.kind == t.kind), 2)
            if abs(got - t.amount) <= 0.05:
                for x in lines_out:
                    if x.kind == t.kind:
                        x.confidence = 0.95
            else:
                notes.append(
                    f"{t.kind} total {t.amount:.2f} differs from the HSN summary sum {got:.2f}."
                )
        return lines_out, notes
    for t in totals_only:
        if taxable:
            pct = t.amount / taxable * 100
            near = min(SLABS, key=lambda s: abs(s - pct * (2 if t.kind in ("CGST", "SGST") else 1)))
            rate = near / 2 if t.kind in ("CGST", "SGST") else near
            if abs(rate - pct) < 0.2:
                t.rate = rate
                t.confidence = 0.7
                notes.append(f"{t.kind} rate inferred as {rate:g}% from amount and taxable value.")
    return totals_only, notes


def find_totals(lines: list[Line]) -> dict[str, ExtractedField]:
    out: dict[str, ExtractedField] = {}
    for ln in lines:
        text = ln.flat
        money = money_tokens(text)
        if not money:
            continue
        if TAXABLE_LABEL.search(text) and "taxable_value" not in out and not _kind_of(text):
            v, raw, _ = money[-1]
            out["taxable_value"] = _f(v, 0.95, raw)
            continue
        if ROUND_LABEL.search(text):
            m = re.search(r"([-(]?)\s*([\d,]+\.\d{2})\)?\s*$", text)
            if m:
                v = float(m.group(2).replace(",", ""))
                out["round_off"] = _f(-v if m.group(1) else v, 0.9, m.group(0).strip())
            continue
    best: tuple[float, float, str] | None = None
    for rx, conf in TOTAL_LABELS:
        for ln in lines:
            text = ln.flat
            money = money_tokens(text)
            if money and rx.search(text) and not TAXABLE_LABEL.search(text):
                v, raw, _ = money[-1]
                best = (v, conf, raw)
        if best:
            break
    if best:
        out["total"] = _f(best[0], best[1], best[2])
    else:
        amounts = [m for ln in lines for m in money_tokens(ln.flat)]
        if amounts:
            v, raw, _ = max(amounts, key=lambda a: a[0])
            out["total"] = _f(v, 0.4, raw)
    return out


# ----------------------------------------------------------------------------- entry


def extract_rules(text: str) -> RuleResult:
    """Run every rule over the text and return fields, items, tax lines and notes."""
    lines = split_lines(text)
    res = RuleResult()
    res.fields.update(find_parties(lines))
    res.fields.update(find_gstins(lines))
    res.fields.update(find_header(lines))
    res.fields.update(find_totals(lines))
    res.line_items = find_items(lines)
    taxable = res.fields.get("taxable_value", ExtractedField()).value
    if taxable is None and res.line_items:
        taxable = round(sum(li.amount or 0 for li in res.line_items), 2)
        res.fields["taxable_value"] = ExtractedField(
            value=taxable, confidence=0.6, source="derived", raw=""
        )
        res.notes.append("Taxable value not printed; using the sum of line items.")
    res.tax_lines, notes = find_taxes(lines, taxable)
    res.notes.extend(notes)
    if "place_of_supply" not in res.fields:
        buyer = res.fields.get("buyer_gstin", ExtractedField()).value
        if buyer and buyer[:2] in STATES:
            res.fields["place_of_supply"] = ExtractedField(
                value=buyer[:2], confidence=0.55, source="derived", raw=""
            )
            res.notes.append("Place of supply not printed; assumed from the buyer GSTIN.")
    if "round_off" not in res.fields:
        res.fields["round_off"] = ExtractedField(value=0.0, confidence=0.8, source="derived")
    return res
