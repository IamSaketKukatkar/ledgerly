"""Validators. Every failed check carries a reason written for a person, not a log file."""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterable
from datetime import date

from .gstin import STATES, format_state, validate_gstin
from .models import FIELD_LABELS, REQUIRED_FIELDS, Check, Invoice
from .money import fmt_inr

TOLERANCE = 1.00  # rupees; invoices round each tax line separately
SLABS = (0.0, 0.1, 0.25, 1.5, 3.0, 5.0, 6.0, 12.0, 18.0, 28.0, 40.0)

CHECK_LABELS = {
    "required": "Required fields",
    "vendor_gstin": "Vendor GSTIN",
    "buyer_gstin": "Buyer GSTIN",
    "place_of_supply": "Place of supply",
    "tax_type": "CGST+SGST vs IGST",
    "line_math": "Qty × rate",
    "line_sum": "Lines = taxable value",
    "tax_amount": "Tax = rate × value",
    "rate_slab": "GST rate slab",
    "hsn": "HSN/SAC codes",
    "total": "Invoice total",
    "invoice_date": "Invoice date",
    "duplicate": "Duplicate",
}
# Which fields a failing check casts doubt on (used to lower their confidence).
CHECK_FIELDS = {
    "required": [],
    "vendor_gstin": ["vendor_gstin"],
    "buyer_gstin": ["buyer_gstin"],
    "place_of_supply": ["place_of_supply"],
    "tax_type": ["place_of_supply", "vendor_gstin"],
    "line_math": [],
    "line_sum": ["taxable_value"],
    "tax_amount": ["taxable_value"],
    "rate_slab": [],
    "hsn": [],
    "total": ["total", "round_off"],
    "invoice_date": ["invoice_date"],
    "duplicate": ["invoice_number"],
}


def _rs(v: float) -> str:
    return fmt_inr(v)


def _c(cid: str, status: str, reason: str, fields: list[str] | None = None) -> Check:
    return Check(
        id=cid,
        label=CHECK_LABELS[cid],
        status=status,  # type: ignore[arg-type]
        reason=reason,
        fields=fields if fields is not None else CHECK_FIELDS[cid],
    )


def effective_rate(kind: str, rate: float) -> float:
    """CGST 9% and SGST 9% are an 18% supply; IGST 18% is already the full rate."""
    return round(rate * 2, 3) if kind in ("CGST", "SGST") else rate


def norm_invoice_no(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def rate_bases(inv: Invoice) -> tuple[dict[float, float], str]:
    """Taxable value per full GST rate, and how it was worked out.

    Uses per-line GST rates when printed; with a single rate the whole taxable value; with
    several rates and no per-line rates, assigns lines to rates so the printed tax matches.
    """
    taxable = inv.value("taxable_value") or 0.0
    rates = sorted({effective_rate(t.kind, t.rate) for t in inv.tax_lines if t.rate is not None})
    if not rates:
        return {}, "none"
    if len(rates) == 1:
        return {rates[0]: taxable}, "single"
    items = [li for li in inv.line_items if li.amount is not None]
    if items and all(li.gst_rate is not None for li in items):
        bases: dict[float, float] = {}
        for li in items:
            bases[li.gst_rate] = round(bases.get(li.gst_rate, 0.0) + (li.amount or 0), 2)  # type: ignore[index]
        return bases, "line_rates"
    if items and len(items) <= 10 and len(rates) <= 4:
        targets: dict[float, float] = {}
        for t in inv.tax_lines:
            if t.rate is not None and t.kind != "SGST":
                r = effective_rate(t.kind, t.rate)
                targets[r] = targets.get(r, 0.0) + t.amount
        for combo in itertools.product(rates, repeat=len(items)):
            bases = {r: 0.0 for r in rates}
            for li, r in zip(items, combo, strict=True):
                bases[r] += li.amount or 0
            ok = True
            for r, amt in targets.items():
                share = r / 2 if any(t.kind == "CGST" for t in inv.tax_lines) else r
                if abs(bases[r] * share / 100 - amt) > TOLERANCE:
                    ok = False
                    break
            if ok:
                return {r: round(b, 2) for r, b in bases.items()}, "matched"
    return {}, "unknown"


def _check_required(inv: Invoice) -> Check:
    missing = [k for k in REQUIRED_FIELDS if inv.value(k) in (None, "")]
    if not inv.line_items:
        missing.append("line_items")
    if not missing:
        return _c("required", "pass", "All required fields were found.")
    names = ", ".join(FIELD_LABELS.get(m, "Line items").lower() for m in missing)
    return _c("required", "fail", f"Could not find: {names}. Fill them in before export.", missing)


def _check_gstin(inv: Invoice, role: str) -> Check:
    cid = f"{role}_gstin"
    g = inv.value(cid)
    if not g:
        if role == "buyer":
            return _c(
                cid,
                "warn",
                "No buyer GSTIN on the invoice. Without it the invoice is B2C and "
                "input tax credit cannot be claimed.",
            )
        return _c(cid, "fail", "No vendor GSTIN found on the invoice.")
    res = validate_gstin(g)
    if res.ok:
        return _c(cid, "pass", f"{g} has a valid structure and check character.")
    return _c(cid, "fail", res.reason)


def _vendor_state(inv: Invoice) -> str | None:
    g = (inv.value("vendor_gstin") or "")[:2]
    return g if g in STATES else None


def _buyer_state(inv: Invoice) -> str | None:
    g = (inv.value("buyer_gstin") or "")[:2]
    return g if g in STATES else None


def _check_pos(inv: Invoice) -> Check:
    pos = inv.value("place_of_supply")
    if not pos:
        return _c("place_of_supply", "warn", "Place of supply is not printed on the invoice.")
    if pos not in STATES:
        return _c("place_of_supply", "fail", f"{pos} is not a valid GST state code.")
    buyer = _buyer_state(inv)
    if buyer and buyer != pos:
        return _c(
            "place_of_supply",
            "warn",
            f"Place of supply is {format_state(pos)} but the buyer is registered in "
            f"{format_state(buyer)}. That is normal for things like hotel stays, but "
            f"CGST/SGST of another state usually cannot be claimed as credit in yours.",
        )
    return _c(
        "place_of_supply", "pass", f"Place of supply {format_state(pos)} matches the buyer's state."
    )


def _check_tax_type(inv: Invoice) -> Check:
    vs, pos = _vendor_state(inv), inv.value("place_of_supply")
    kinds = {t.kind for t in inv.tax_lines if t.amount}
    if not inv.tax_lines:
        return _c(
            "tax_type",
            "warn",
            "No CGST, SGST or IGST lines were found. Either the supply is exempt or the "
            "tax lines were not read; check the invoice.",
            ["taxable_value"],
        )
    if not vs or pos not in STATES:
        return _c("tax_type", "skip", "Needs both the vendor GSTIN and the place of supply.")
    if vs == pos:
        if "IGST" in kinds:
            return _c(
                "tax_type",
                "fail",
                f"Vendor and place of supply are both in {format_state(vs)}, so this is an "
                "intra-state supply and should carry CGST + SGST, not IGST.",
            )
        if not {"CGST", "SGST"} <= kinds:
            return _c("tax_type", "fail", "Intra-state supply must show both CGST and SGST.")
        return _c("tax_type", "pass", "Intra-state supply charged CGST + SGST, as expected.")
    if kinds & {"CGST", "SGST"}:
        return _c(
            "tax_type",
            "fail",
            f"Vendor is in {format_state(vs)} and place of supply is {format_state(pos)}, so this "
            "is an inter-state supply and should carry IGST, not CGST + SGST.",
        )
    return _c("tax_type", "pass", "Inter-state supply charged IGST, as expected.")


def _check_line_math(inv: Invoice) -> Check:
    bad = []
    for n, li in enumerate(inv.line_items, 1):
        if li.quantity is None or li.rate is None or li.amount is None:
            continue
        expect = li.quantity * li.rate
        if abs(expect - li.amount) > max(0.05, li.amount * 0.001):
            bad.append(
                f"line {n} ({li.description[:30]}): {li.quantity:g} × {_rs(li.rate)} = "
                f"{_rs(expect)}, printed {_rs(li.amount)}"
            )
    if bad:
        return _c(
            "line_math",
            "fail",
            "Quantity × rate does not match the amount on " + "; ".join(bad) + ".",
        )
    return _c("line_math", "pass", "Every line's quantity × rate matches its amount.")


def _check_line_sum(inv: Invoice) -> Check:
    taxable = inv.value("taxable_value")
    if taxable is None or not inv.line_items:
        return _c("line_sum", "skip", "Needs line items and a taxable value.")
    s = round(sum(li.amount or 0 for li in inv.line_items), 2)
    diff = round(taxable - s, 2)
    if abs(diff) <= TOLERANCE:
        return _c("line_sum", "pass", f"Line items add up to the taxable value {_rs(taxable)}.")
    return _c(
        "line_sum",
        "fail",
        f"Line items add up to {_rs(s)} but the taxable value printed is {_rs(taxable)} "
        f"(off by {_rs(abs(diff))}). A line is missing, misread, or the subtotal is wrong.",
    )


def _check_tax_amount(inv: Invoice) -> Check:
    if not inv.tax_lines:
        return _c("tax_amount", "skip", "No tax lines to check.")
    if inv.value("taxable_value") is None:
        return _c("tax_amount", "skip", "Needs the taxable value.")
    problems = []
    cg = {t.rate: t.amount for t in inv.tax_lines if t.kind == "CGST"}
    sg = {t.rate: t.amount for t in inv.tax_lines if t.kind == "SGST"}
    for rate in sorted(set(cg) & set(sg), key=lambda r: r or 0):
        if abs(cg[rate] - sg[rate]) > 0.05:
            problems.append(
                f"CGST {rate:g}% is {_rs(cg[rate])} but SGST {rate:g}% is {_rs(sg[rate])}; "
                "the two halves must be equal"
            )
    bases, how = rate_bases(inv)
    if how == "unknown":
        if problems:
            return _c("tax_amount", "fail", "; ".join(problems) + ".")
        return _c(
            "tax_amount",
            "warn",
            "Several tax rates and no per-line rates, so tax per rate could not be verified.",
        )
    for t in inv.tax_lines:
        if t.rate is None:
            problems.append(f"{t.kind} {_rs(t.amount)} has no rate printed")
            continue
        full = effective_rate(t.kind, t.rate)
        base = bases.get(full)
        if base is None:
            problems.append(f"no taxable value found for the {full:g}% slab")
            continue
        expect = round(base * t.rate / 100, 2)
        if abs(expect - t.amount) > TOLERANCE:
            problems.append(
                f"{t.kind} at {t.rate:g}% on {_rs(base)} should be {_rs(expect)}, "
                f"invoice shows {_rs(t.amount)}"
            )
    if problems:
        text = "; ".join(dict.fromkeys(problems))
        return _c("tax_amount", "fail", text[0].upper() + text[1:] + ".")
    return _c("tax_amount", "pass", "Every tax line equals its rate × taxable value, within ₹1.")


def _check_rate_slab(inv: Invoice) -> Check:
    odd = sorted(
        {
            effective_rate(t.kind, t.rate)
            for t in inv.tax_lines
            if t.rate is not None and t.kind != "CESS"
        }
        - set(SLABS)
    )
    if odd:
        rates = ", ".join(f"{r:g}%" for r in odd)
        return _c("rate_slab", "warn", f"{rates} is not a standard GST rate; check for a misread.")
    return _c("rate_slab", "pass", "Tax rates are standard GST slabs.")


def _check_hsn(inv: Invoice) -> Check:
    bad = []
    for n, li in enumerate(inv.line_items, 1):
        code = li.hsn or ""
        if not re.fullmatch(r"\d{4}|\d{6}|\d{8}", code):
            bad.append(f"line {n} has {'no code' if not code else repr(code)}")
        elif code.startswith("99") and len(code) != 6:
            bad.append(f"line {n} SAC {code} should have 6 digits")
    if bad:
        return _c("hsn", "warn", "HSN/SAC must be 4, 6 or 8 digits: " + "; ".join(bad) + ".")
    if not inv.line_items:
        return _c("hsn", "skip", "No line items.")
    return _c("hsn", "pass", "Every line has a well-formed HSN or SAC code.")


def _check_total(inv: Invoice) -> Check:
    taxable, total = inv.value("taxable_value"), inv.value("total")
    if taxable is None or total is None:
        return _c("total", "skip", "Needs the taxable value and the total.")
    tax = round(sum(t.amount for t in inv.tax_lines), 2)
    ro = inv.value("round_off") or 0.0
    expect = round(taxable + tax + ro, 2)
    diff = round(total - expect, 2)
    if abs(diff) <= 0.05 or (not ro and abs(diff) < 1.0):
        return _c(
            "total",
            "pass",
            f"Taxable {_rs(taxable)} + tax {_rs(tax)}"
            + (f" + round off {_rs(ro)}" if ro else "")
            + f" = {_rs(total)}.",
        )
    return _c(
        "total",
        "fail",
        f"Invoice total is {_rs(total)} but taxable {_rs(taxable)} + tax {_rs(tax)}"
        + (f" + round off {_rs(ro)}" if ro else "")
        + f" = {_rs(expect)}, a difference of {_rs(abs(diff))}.",
    )


def _check_date(inv: Invoice, today: date | None = None) -> Check:
    d = inv.value("invoice_date")
    if not d:
        return _c("invoice_date", "skip", "No invoice date.")
    try:
        when = date.fromisoformat(d)
    except ValueError:
        return _c("invoice_date", "fail", f"{d} is not a valid date.")
    today = today or date.today()
    if when > today:
        return _c(
            "invoice_date", "warn", f"Invoice is dated {when:%d %b %Y}, which is in the future."
        )
    return _c("invoice_date", "pass", f"Dated {when:%d %b %Y}.")


def _check_duplicate(inv: Invoice, earlier: Iterable[Invoice]) -> Check:
    g = (inv.value("vendor_gstin") or "").upper()
    num = norm_invoice_no(inv.value("invoice_number"))
    possible = None
    for other in earlier:
        if other.id == inv.id:
            continue
        og = (other.value("vendor_gstin") or "").upper()
        if not g or og != g:
            continue
        if num and norm_invoice_no(other.value("invoice_number")) == num:
            inv.duplicate_of = other.id
            return _c(
                "duplicate",
                "fail",
                f"Same vendor GSTIN and invoice number as {other.filename or other.id}. "
                "Recording it twice would double-count input tax credit.",
            )
        if (
            other.value("invoice_date") == inv.value("invoice_date")
            and other.value("total") is not None
            and other.value("total") == inv.value("total")
        ):
            possible = other
    inv.duplicate_of = None
    if possible:
        return _c(
            "duplicate",
            "warn",
            f"Same vendor, date and total as {possible.filename or possible.id} but a different "
            "invoice number. Possibly the same bill issued twice.",
        )
    return _c("duplicate", "pass", "No earlier invoice with this vendor and number.")


def validate(inv: Invoice, earlier: Iterable[Invoice] = (), today: date | None = None) -> Invoice:
    """Run every check, then set per-field scores and the invoice status. Mutates ``inv``."""
    checks = [
        _check_required(inv),
        _check_gstin(inv, "vendor"),
        _check_gstin(inv, "buyer"),
        _check_pos(inv),
        _check_tax_type(inv),
        _check_line_math(inv),
        _check_line_sum(inv),
        _check_tax_amount(inv),
        _check_rate_slab(inv),
        _check_hsn(inv),
        _check_total(inv),
        _check_date(inv, today),
        _check_duplicate(inv, earlier),
    ]
    inv.checks = checks
    _score(inv)
    return inv


def _score(inv: Invoice) -> None:
    """Field score = extraction confidence, discounted by checks that involve the field."""
    factor: dict[str, float] = {}
    for c in inv.checks:
        f = {"fail": 0.5, "warn": 0.85}.get(c.status)
        if not f:
            continue
        for name in c.fields:
            factor[name] = min(factor.get(name, 1.0), f)
    for name, fld in inv.fields.items():
        fld.score = round(fld.confidence * factor.get(name, 1.0), 2)
    statuses = {c.status for c in inv.checks}
    low = any(
        inv.fields.get(k) is not None
        and inv.fields[k].score < 0.6
        and inv.fields[k].value is not None
        for k in REQUIRED_FIELDS
    )
    if "fail" in statuses:
        inv.status = "fail"
    elif "warn" in statuses or low:
        inv.status = "review"
    else:
        inv.status = "ok"
