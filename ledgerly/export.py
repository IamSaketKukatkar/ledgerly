"""GSTR-friendly exports and the monthly summary (totals by vendor, by rate, input tax credit)."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from typing import Any

from .gstin import format_state
from .models import Invoice
from .validate import effective_rate, rate_bases

# Column names follow the B2B section of the GSTR-2 purchase register.
B2B_COLUMNS = [
    "GSTIN of Supplier",
    "Trade/Legal Name",
    "Invoice Number",
    "Invoice Date",
    "Invoice Value",
    "Place Of Supply",
    "Reverse Charge",
    "Invoice Type",
    "Rate",
    "Taxable Value",
    "Integrated Tax",
    "Central Tax",
    "State/UT Tax",
    "Cess",
    "ITC Eligible",
    "Ledgerly Status",
    "Issues",
]


def month_of(inv: Invoice) -> str:
    d = inv.value("invoice_date") or ""
    return d[:7] if len(d) >= 7 else "undated"


def months(invoices: list[Invoice]) -> list[str]:
    return sorted({month_of(i) for i in invoices}, reverse=True)


def in_month(invoices: list[Invoice], month: str | None) -> list[Invoice]:
    if not month or month == "all":
        return list(invoices)
    return [i for i in invoices if month_of(i) == month]


def itc_status(inv: Invoice) -> tuple[bool, str]:
    """Simplified input tax credit eligibility, with the reason when it is held back."""
    if inv.duplicate_of:
        return False, "Duplicate of an invoice already recorded."
    fails = [c for c in inv.checks if c.status == "fail"]
    if fails:
        return False, "Fix first: " + "; ".join(c.label for c in fails) + "."
    buyer = (inv.value("buyer_gstin") or "")[:2]
    pos = inv.value("place_of_supply")
    if not inv.value("buyer_gstin"):
        return False, "No buyer GSTIN on the invoice."
    if pos and buyer and pos != buyer and (inv.tax_total("CGST") or inv.tax_total("SGST")):
        return False, f"CGST/SGST charged for {format_state(pos)}, not your state."
    return True, ""


def _ddmmyyyy(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return date.fromisoformat(iso).strftime("%d-%m-%Y")
    except ValueError:
        return iso


def b2b_rows(invoices: list[Invoice]) -> list[dict[str, Any]]:
    """One row per invoice per tax rate, as the GST portal expects."""
    rows = []
    for inv in invoices:
        bases, _ = rate_bases(inv)
        eligible, why = itc_status(inv)
        by_rate: dict[float, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for t in inv.tax_lines:
            if t.rate is None:
                continue
            by_rate[effective_rate(t.kind, t.rate)][t.kind] += t.amount
        if not by_rate:
            by_rate[0.0] = defaultdict(float)
            bases = {0.0: inv.value("taxable_value") or 0.0}
        issues = "; ".join(c.label for c in inv.checks if c.status in ("fail", "warn"))
        for rate in sorted(by_rate):
            amounts = by_rate[rate]
            rows.append(
                {
                    "GSTIN of Supplier": inv.value("vendor_gstin") or "",
                    "Trade/Legal Name": inv.value("vendor_name") or "",
                    "Invoice Number": inv.value("invoice_number") or "",
                    "Invoice Date": _ddmmyyyy(inv.value("invoice_date")),
                    "Invoice Value": inv.value("total"),
                    "Place Of Supply": format_state(inv.value("place_of_supply")),
                    "Reverse Charge": "N",
                    "Invoice Type": "Regular",
                    "Rate": rate,
                    "Taxable Value": round(bases.get(rate, 0.0), 2),
                    "Integrated Tax": round(amounts.get("IGST", 0.0), 2),
                    "Central Tax": round(amounts.get("CGST", 0.0), 2),
                    "State/UT Tax": round(amounts.get("SGST", 0.0), 2),
                    "Cess": round(amounts.get("CESS", 0.0), 2),
                    "ITC Eligible": "Yes" if eligible else f"No - {why}",
                    "Ledgerly Status": inv.status,
                    "Issues": issues,
                }
            )
    return rows


def summary(invoices: list[Invoice], month: str | None = None) -> dict[str, Any]:
    chosen = in_month(invoices, month)
    totals = defaultdict(float)
    vendors: dict[str, dict[str, Any]] = {}
    rates: dict[float, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    itc = {"igst": 0.0, "cgst": 0.0, "sgst": 0.0, "cess": 0.0}
    held: list[dict[str, Any]] = []
    for inv in chosen:
        if inv.duplicate_of:
            held.append(_held(inv, "Duplicate of an invoice already recorded."))
            continue
        taxable = inv.value("taxable_value") or 0.0
        igst, cgst, sgst = inv.tax_total("IGST"), inv.tax_total("CGST"), inv.tax_total("SGST")
        cess = inv.tax_total("CESS")
        total = inv.value("total") or 0.0
        totals["taxable"] += taxable
        totals["igst"] += igst
        totals["cgst"] += cgst
        totals["sgst"] += sgst
        totals["cess"] += cess
        totals["total"] += total
        key = inv.value("vendor_gstin") or inv.value("vendor_name") or "unknown"
        v = vendors.setdefault(
            key,
            {
                "vendor_name": inv.value("vendor_name") or "",
                "vendor_gstin": inv.value("vendor_gstin") or "",
                "invoices": 0,
                "taxable": 0.0,
                "tax": 0.0,
                "total": 0.0,
            },
        )
        v["invoices"] += 1
        v["taxable"] += taxable
        v["tax"] += igst + cgst + sgst + cess
        v["total"] += total
        bases, _ = rate_bases(inv)
        for t in inv.tax_lines:
            if t.rate is None:
                continue
            r = effective_rate(t.kind, t.rate)
            rates[r][t.kind.lower()] += t.amount
        for r, b in bases.items():
            rates[r]["taxable"] += b
        eligible, why = itc_status(inv)
        if eligible:
            itc["igst"] += igst
            itc["cgst"] += cgst
            itc["sgst"] += sgst
            itc["cess"] += cess
        else:
            held.append(_held(inv, why))
    by_vendor = sorted(
        (
            {**v, **{k: round(v[k], 2) for k in ("taxable", "tax", "total")}}
            for v in vendors.values()
        ),
        key=lambda v: -v["total"],
    )
    by_rate = [
        {
            "rate": r,
            "taxable": round(d.get("taxable", 0.0), 2),
            "igst": round(d.get("igst", 0.0), 2),
            "cgst": round(d.get("cgst", 0.0), 2),
            "sgst": round(d.get("sgst", 0.0), 2),
            "tax": round(d.get("igst", 0.0) + d.get("cgst", 0.0) + d.get("sgst", 0.0), 2),
        }
        for r, d in sorted(rates.items())
    ]
    itc = {k: round(v, 2) for k, v in itc.items()}
    itc["total"] = round(sum(itc.values()), 2)
    held_tax = round(sum(h["tax"] for h in held), 2)
    return {
        "month": month or "all",
        "months": months(invoices),
        "invoices": len(chosen),
        "counted": len(chosen) - sum(1 for i in chosen if i.duplicate_of),
        "status": {s: sum(1 for i in chosen if i.status == s) for s in ("ok", "review", "fail")},
        "totals": {k: round(v, 2) for k, v in totals.items()}
        | {"tax": round(totals["igst"] + totals["cgst"] + totals["sgst"] + totals["cess"], 2)},
        "by_vendor": by_vendor,
        "by_rate": by_rate,
        "itc": itc,
        "itc_held": held,
        "itc_held_tax": held_tax,
    }


def _held(inv: Invoice, why: str) -> dict[str, Any]:
    tax = round(sum(t.amount for t in inv.tax_lines), 2)
    return {
        "id": inv.id,
        "vendor_name": inv.value("vendor_name") or "",
        "invoice_number": inv.value("invoice_number") or "",
        "tax": tax,
        "reason": why,
    }


def to_csv(rows: list[dict[str, Any]], columns: list[str] | None = None) -> str:
    buf = io.StringIO()
    cols = columns or (list(rows[0]) if rows else B2B_COLUMNS)
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def summary_csv(s: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Section", "Key", "Invoices", "Taxable", "IGST", "CGST", "SGST", "Tax", "Total"])
    t = s["totals"]
    amounts = [t.get(k, 0) for k in ("taxable", "igst", "cgst", "sgst", "tax", "total")]
    w.writerow(["Totals", s["month"], s["counted"], *amounts])
    for v in s["by_vendor"]:
        key = f"{v['vendor_name']} ({v['vendor_gstin']})"
        w.writerow(["Vendor", key, v["invoices"], v["taxable"], "", "", "", v["tax"], v["total"]])
    for r in s["by_rate"]:
        rates = [r["taxable"], r["igst"], r["cgst"], r["sgst"], r["tax"]]
        w.writerow(["Rate", f"{r['rate']:g}%", "", *rates, ""])
    i = s["itc"]
    w.writerow(["ITC eligible", "", "", "", i["igst"], i["cgst"], i["sgst"], i["total"], ""])
    for h in s["itc_held"]:
        key = f"{h['vendor_name']} {h['invoice_number']}: {h['reason']}"
        w.writerow(["ITC held", key, "", "", "", "", "", h["tax"], ""])
    return buf.getvalue()


INR_FORMAT = "[>=10000000]##\\,##\\,##\\,##0.00;[>=100000]##\\,##\\,##0.00;##,##0.00"


def to_xlsx(invoices: list[Invoice], month: str | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    chosen = in_month(invoices, month)
    s = summary(invoices, month)
    wb = Workbook()
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="3A3F47")

    def sheet(title: str, columns: list[str], rows: list[list[Any]], money_cols: set[int]):
        ws = wb.create_sheet(title)
        ws.append(columns)
        for c in ws[1]:
            c.font, c.fill = head_font, head_fill
            c.alignment = Alignment(vertical="center")
        for row in rows:
            ws.append(row)
        for col in money_cols:
            for cell in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                cell[0].number_format = INR_FORMAT
        for i, col in enumerate(columns, 1):
            width = max([len(str(col))] + [len(str(r[i - 1] or "")) for r in rows]) + 2
            ws.column_dimensions[get_column_letter(i)].width = min(width, 60)
        ws.freeze_panes = "A2"
        return ws

    wb.remove(wb.active)
    b2b = b2b_rows(chosen)
    money_names = {"Invoice Value", "Taxable Value", "Integrated Tax", "Central Tax"}
    money_names |= {"State/UT Tax", "Cess"}
    money = {i + 1 for i, c in enumerate(B2B_COLUMNS) if c in money_names}
    sheet("B2B", B2B_COLUMNS, [[r[c] for c in B2B_COLUMNS] for r in b2b], money)
    sheet(
        "By vendor",
        ["Vendor", "GSTIN", "Invoices", "Taxable", "Tax", "Total"],
        [
            [v["vendor_name"], v["vendor_gstin"], v["invoices"], v["taxable"], v["tax"], v["total"]]
            for v in s["by_vendor"]
        ],
        {4, 5, 6},
    )
    sheet(
        "By rate",
        ["Rate %", "Taxable", "IGST", "CGST", "SGST", "Tax"],
        [
            [r["rate"], r["taxable"], r["igst"], r["cgst"], r["sgst"], r["tax"]]
            for r in s["by_rate"]
        ],
        {2, 3, 4, 5, 6},
    )
    i = s["itc"]
    itc_rows: list[list[Any]] = [
        ["Eligible", "", i["igst"], i["cgst"], i["sgst"], i["total"]],
        *[
            [
                "Held back",
                f"{h['vendor_name']} {h['invoice_number']}: {h['reason']}",
                "",
                "",
                "",
                h["tax"],
            ]
            for h in s["itc_held"]
        ],
    ]
    sheet("ITC", ["Status", "Detail", "IGST", "CGST", "SGST", "Total"], itc_rows, {3, 4, 5, 6})
    checks = [
        [inv.filename, inv.value("invoice_number") or "", c.label, c.status, c.reason]
        for inv in chosen
        for c in inv.checks
        if c.status in ("fail", "warn")
    ]
    sheet("Checks", ["File", "Invoice", "Check", "Status", "Reason"], checks, set())
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
