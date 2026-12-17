"""Synthetic GST invoice generator: fictional vendors, five layouts, ground truth.

Every company is invented for this project. GSTINs are built from made-up PANs that all
start with "ZZ" and carry a correct check character, so they pass format validation
without pointing at any real registration. Run ``python -m ledgerly samples`` to rebuild
``ledgerly/data/samples``. Requires ``fpdf2`` (installed with the ``dev`` extra).
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from .gstin import CHARSET, format_state, make_gstin, state_name

SAMPLES_DIR = Path(__file__).parent / "data" / "samples"
TWO = Decimal("0.01")


@dataclass(frozen=True)
class Item:
    description: str
    hsn: str
    unit: str
    price: str
    gst: str
    qty_range: tuple[int, int] = (1, 10)


@dataclass(frozen=True)
class Party:
    key: str
    name: str
    address: str
    city: str
    state: str
    pan: str
    template: str
    items: tuple[Item, ...] = ()
    phone: str = ""
    email: str = ""

    @property
    def gstin(self) -> str:
        return make_gstin(self.state, self.pan)


BUYER = Party(
    "buyer",
    "Tamarind Loop Design Studio LLP",
    "2nd Floor, Plot 18, Baner Road",
    "Pune 411045",
    "27",
    "ZZTFT9034G",
    "",
)

VENDORS: dict[str, Party] = {
    p.key: p
    for p in (
        Party(
            "sahyadri",
            "Sahyadri Paper & Print Works",
            "Shop 12, Laxmi Road, Sadashiv Peth",
            "Pune 411030",
            "27",
            "ZZAFS4821K",
            "classic",
            (
                Item("Letterheads A4 100 GSM", "4911", "Nos", "4.20", "18", (300, 900)),
                Item("Visiting cards matt finish", "4911", "Nos", "1.10", "18", (500, 2000)),
                Item("Kraft envelopes 9x12 in", "4817", "Nos", "6.50", "18", (100, 400)),
                Item("Sketchbooks A3 spiral", "4820", "Nos", "185.00", "5", (5, 20)),
            ),
            "020-2445 0192",
        ),
        Party(
            "deccan",
            "Deccan Cloudline Hosting Pvt Ltd",
            "No. 44, 3rd Cross, Koramangala 5th Block",
            "Bengaluru 560095",
            "29",
            "ZZBCD7315Q",
            "services",
            (
                Item("Cloud VPS 8 vCPU / 16 GB - monthly", "998315", "Month", "4800.00", "18"),
                Item("Managed backup 500 GB", "998315", "Month", "1250.00", "18"),
                Item("SSL certificate renewal (1 year)", "998315", "Nos", "2999.00", "18"),
            ),
            "",
            "billing@deccancloudline.example",
        ),
        Party(
            "konkan",
            "Konkan Coastal Logistics",
            "Gala 7, Sector 19, Turbhe MIDC",
            "Navi Mumbai 400705",
            "27",
            "ZZCFK2290M",
            "compact",
            (
                Item("Courier Pune to Mumbai parcels", "996812", "Pcs", "160.00", "18", (4, 24)),
                Item("Express document delivery", "996812", "Pcs", "95.00", "18", (2, 15)),
                Item("Sample box pickup and drop", "996812", "Trip", "650.00", "18", (1, 4)),
            ),
        ),
        Party(
            "indrayani",
            "Indrayani Office Supplies",
            "14 Kumthekar Road, Narayan Peth",
            "Pune 411030",
            "27",
            "ZZDPI6408R",
            "split",
            (
                Item("Ergonomic mesh chair", "9401", "Nos", "6450.00", "18", (1, 4)),
                Item("Whiteboard markers (box of 10)", "9608", "Box", "320.00", "18", (2, 8)),
                Item("Heavy duty stapler", "8472", "Nos", "540.00", "18", (1, 3)),
                Item("Recycled notepads A5", "4820", "Nos", "45.00", "5", (20, 60)),
            ),
        ),
        Party(
            "narmada",
            "Narmada Tile & Stone Traders",
            "Plot 22, Naroda GIDC Phase 1",
            "Ahmedabad 382330",
            "24",
            "ZZEFN5173D",
            "classic",
            (
                Item("Vitrified tiles 600x600 mm", "6907", "Box", "1180.00", "18", (8, 30)),
                Item("Tile adhesive 20 kg", "3214", "Bag", "465.00", "18", (4, 16)),
            ),
            "079-2281 4430",
        ),
        Party(
            "bluejay",
            "Bluejay Studio Lighting Co",
            "B-17, Okhla Industrial Area Phase 2",
            "New Delhi 110020",
            "07",
            "ZZGFB3047H",
            "split",
            (
                Item("LED panel light 40W", "9405", "Nos", "2150.00", "18", (2, 8)),
                Item("Track spotlight 12W", "9405", "Nos", "1380.00", "18", (4, 12)),
                Item("Light stand 2.4 m", "9620", "Nos", "1890.00", "18", (1, 4)),
            ),
        ),
        Party(
            "chettinad",
            "Chettinad Handloom Collective",
            "41 Kutchery Road, Mylapore",
            "Chennai 600004",
            "33",
            "ZZHFC8812L",
            "compact",
            (
                Item("Handloom cotton fabric", "5208", "Mtr", "310.00", "5", (20, 80)),
                Item("Cushion covers 16x16 in", "6304", "Nos", "240.00", "5", (10, 40)),
            ),
        ),
        Party(
            "gulmohar",
            "Gulmohar Desk Coworking LLP",
            "Level 3, Gulmohar Arcade, Aundh",
            "Pune 411007",
            "27",
            "ZZJFG1956T",
            "services",
            (
                Item("Dedicated desks x 4", "997212", "Month", "34000.00", "18", (1, 1)),
                Item("Meeting room hours", "997212", "Hrs", "750.00", "18", (2, 12)),
            ),
        ),
        Party(
            "pinecrest",
            "Pinecrest Software Labs Pvt Ltd",
            "Unit 902, Cyber Pearl, HITEC City",
            "Hyderabad 500081",
            "36",
            "ZZKCP4470B",
            "services",
            (
                Item("Design review tool licence (5 seats)", "998314", "Year", "54000.00", "18"),
                Item("Implementation support hours", "998314", "Hrs", "2200.00", "18", (2, 10)),
            ),
        ),
        Party(
            "malabar",
            "Malabar Spice Pantry",
            "XXVI/411, Bazaar Road, Mattancherry",
            "Kochi 682002",
            "32",
            "ZZLFM2638W",
            "hsn_summary",
            (
                Item("Black pepper whole 1 kg", "0904", "Kg", "780.00", "5", (1, 4)),
                Item("Green cardamom 500 g", "0908", "Pkt", "1450.00", "5", (1, 3)),
                Item("Filter coffee powder 1 kg", "0901", "Kg", "690.00", "5", (2, 6)),
            ),
        ),
        Party(
            "godavari",
            "Godavari Electricals",
            "Shop 5, Old Agra Road, Dwarka",
            "Nashik 422011",
            "27",
            "ZZMFG7721E",
            "hsn_summary",
            (
                Item("Modular switch 6A", "8536", "Nos", "68.00", "18", (20, 80)),
                Item("Copper wire 1.5 sq mm 90 m", "8544", "Coil", "1640.00", "18", (2, 6)),
                Item("MCB 32A double pole", "8536", "Nos", "415.00", "18", (2, 8)),
            ),
        ),
        Party(
            "saffronfield",
            "Saffronfield Furniture Works",
            "E-41, Sitapura Industrial Area",
            "Jaipur 302022",
            "08",
            "ZZNFS3385P",
            "classic",
            (
                Item("Sheesham work table 6 ft", "9403", "Nos", "18500.00", "18", (1, 3)),
                Item("Open bookshelf 5 tier", "9403", "Nos", "9200.00", "18", (1, 2)),
            ),
        ),
        Party(
            "kaveri",
            "Kaveri Crest Business Suites",
            "88 Residency Road",
            "Bengaluru 560025",
            "29",
            "ZZPCK6052N",
            "hsn_summary",
            (
                Item("Deluxe room per night", "996311", "Night", "4200.00", "5", (2, 3)),
                Item("Conference hall half day", "997212", "Slot", "9500.00", "18", (1, 1)),
            ),
        ),
    )
}

# (vendor, invoice number, date, deliberate errors). Order matters for duplicate detection.
SPECS: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("sahyadri", "SPW/26-27/0388", "2026-10-03", ()),
    ("deccan", "DCH-INV-10233", "2026-10-05", ()),
    ("konkan", "KCL/2026/118", "2026-10-07", ()),
    ("indrayani", "IOS/26-27/0087", "2026-10-09", ()),
    ("godavari", "GE/0981/26-27", "2026-10-12", ()),
    ("narmada", "NTS-0923", "2026-10-14", ("bad_vendor_gstin",)),
    ("gulmohar", "GDC-2026-1007", "2026-10-15", ()),
    ("malabar", "MSP/26-27/442", "2026-10-20", ()),
    ("bluejay", "BJ/1104", "2026-10-23", ("wrong_total",)),
    ("chettinad", "CHC/26-27/031", "2026-10-28", ()),
    ("sahyadri", "SPW/26-27/0412", "2026-11-02", ("line_sum",)),
    ("deccan", "DCH-INV-10391", "2026-11-05", ()),
    ("pinecrest", "PSL/INV/2311", "2026-11-06", ()),
    ("konkan", "KCL/2026/131", "2026-11-09", ()),
    ("indrayani", "IOS/26-27/0102", "2026-11-11", ("wrong_tax",)),
    ("gulmohar", "GDC-2026-1107", "2026-11-14", ()),
    ("kaveri", "KCB/2611/014", "2026-11-16", ("pos_mismatch",)),
    ("godavari", "GE/1043/26-27", "2026-11-18", ()),
    ("saffronfield", "SFW-26-0067", "2026-11-20", ("wrong_tax_type",)),
    ("malabar", "MSP/26-27/479", "2026-11-24", ()),
    ("chettinad", "CHC/26-27/038", "2026-11-25", ("bad_buyer_gstin",)),
    ("narmada", "NTS-0961", "2026-11-27", ()),
    ("bluejay", "BJ/1131", "2026-11-30", ()),
    ("deccan", "DCH-INV-10547", "2026-12-04", ()),
    ("sahyadri", "SPW/26-27/0447", "2026-12-05", ()),
    ("konkan", "KCL/2026/144", "2026-12-08", ()),
    ("pinecrest", "PSL/INV/2347", "2026-12-09", ()),
    ("godavari", "GE/1043/26-27", "2026-11-18", ("duplicate",)),
    ("gulmohar", "GDC-2026-1207", "2026-12-11", ()),
    ("saffronfield", "SFW-26-0071", "2026-12-14", ()),
]

# Which validator check each deliberate error should trip.
ERROR_CHECKS = {
    "bad_vendor_gstin": "vendor_gstin",
    "bad_buyer_gstin": "buyer_gstin",
    "wrong_total": "total",
    "line_sum": "line_sum",
    "wrong_tax": "tax_amount",
    "wrong_tax_type": "tax_type",
    "pos_mismatch": "place_of_supply",
    "duplicate": "duplicate",
}


def _d(x: Any) -> Decimal:
    return Decimal(str(x)).quantize(TWO, rounding=ROUND_HALF_UP)


def inr(x: Any) -> str:
    """Indian digit grouping without a currency symbol: 123456.5 -> '1,23,456.50'."""
    from .money import fmt_inr

    return fmt_inr(float(x), symbol="")


def _rate_str(r: Decimal) -> str:
    return f"{r.normalize():f}"


@dataclass
class Built:
    """Everything printed on one invoice plus its ground truth."""

    vendor: Party
    number: str
    when: date
    pos: str
    lines: list[dict[str, Any]]
    taxable: Decimal
    taxes: list[dict[str, Any]]  # kind, rate, amount, base
    round_off: Decimal
    total: Decimal
    vendor_gstin: str
    buyer_gstin: str
    errors: tuple[str, ...]
    filename: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def tax_sum(self) -> Decimal:
        return sum((t["amount"] for t in self.taxes), Decimal("0"))


def build(spec: tuple[str, str, str, tuple[str, ...]], seed: int, discounts: bool = False) -> Built:
    vkey, number, when, errors = spec
    v = VENDORS[vkey]
    rng = random.Random(f"{seed}-{vkey}-{number}-{when}")
    items = list(v.items)
    if "line_sum" in errors:
        items = [i for i in items if i.gst == "18"]
    k = rng.randint(1, min(3, len(items))) if len(items) > 1 else 1
    if vkey == "kaveri":
        k = 2
    chosen = rng.sample(items, k) if vkey != "kaveri" else items
    lines = []
    for it in chosen:
        qty = rng.randint(*it.qty_range)
        price = Decimal(it.price)
        disc = Decimal(rng.choice([0, 0, 5, 10])) if discounts else Decimal(0)
        lines.append(
            {
                "description": it.description,
                "hsn": it.hsn,
                "qty": qty,
                "unit": it.unit,
                "rate": price,
                "disc": disc,
                "amount": _d(price * qty * (100 - disc) / 100),
                "gst": Decimal(it.gst),
            }
        )
    taxable = sum((li["amount"] for li in lines), Decimal("0"))
    pos = BUYER.state
    if "pos_mismatch" in errors:
        pos = v.state
    intra = v.state == pos
    if "wrong_tax_type" in errors:
        intra = True
    printed_taxable = taxable + (Decimal("500.00") if "line_sum" in errors else 0)

    by_rate: dict[Decimal, Decimal] = {}
    for li in lines:
        by_rate[li["gst"]] = by_rate.get(li["gst"], Decimal("0")) + li["amount"]
    if len(by_rate) == 1:
        by_rate = {next(iter(by_rate)): printed_taxable}
    taxes = []
    for rate, base in sorted(by_rate.items()):
        if intra:
            half = rate / 2
            amt = _d(base * half / 100)
            taxes.append({"kind": "CGST", "rate": half, "amount": amt, "base": base})
            taxes.append({"kind": "SGST", "rate": half, "amount": amt, "base": base})
        else:
            taxes.append(
                {"kind": "IGST", "rate": rate, "amount": _d(base * rate / 100), "base": base}
            )
    if "wrong_tax" in errors:
        cg = next(t for t in taxes if t["kind"] == "CGST")
        cg["amount"] = cg["amount"] + Decimal("90.00")

    exact = printed_taxable + sum((t["amount"] for t in taxes), Decimal("0"))
    use_round = v.template in ("classic", "compact", "hsn_summary")
    total = exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP) if use_round else exact
    round_off = total - exact
    if "wrong_total" in errors:
        total += Decimal("1000.00")

    vg = v.gstin
    if "bad_vendor_gstin" in errors:
        vg = vg[:14] + CHARSET[(CHARSET.index(vg[14]) + 7) % 36]
    bg = BUYER.gstin
    if "bad_buyer_gstin" in errors:
        bg = bg[:6] + bg[7:]
    return Built(
        v,
        number,
        date.fromisoformat(when),
        pos,
        lines,
        printed_taxable,
        taxes,
        round_off,
        total,
        vg,
        bg,
        errors,
    )


# --------------------------------------------------------------------------- layouts


def _pdf():
    from fpdf import FPDF

    pdf = FPDF(format="A4", unit="mm")
    pdf.set_creation_date(datetime(2026, 12, 1, tzinfo=UTC))
    pdf.set_auto_page_break(False)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    return pdf


def _text(pdf, x, y, s, size=9, style="", align="L", w=0):
    pdf.set_font("Helvetica", style, size)
    pdf.set_xy(x, y)
    pdf.cell(w, size * 0.45, s, align=align)


def _table(pdf, x, y, widths, header, rows, aligns, size=8.5, fill=(235, 235, 235)):
    h = 6.4
    pdf.set_font("Helvetica", "B", size)
    pdf.set_fill_color(*fill)
    pdf.set_draw_color(150, 150, 150)
    pdf.set_xy(x, y)
    for w, head, a in zip(widths, header, aligns, strict=True):
        pdf.cell(w, h, head, border=1, align=a, fill=True)
    pdf.set_font("Helvetica", "", size)
    yy = y + h
    for row in rows:
        pdf.set_xy(x, yy)
        for w, cell, a in zip(widths, row, aligns, strict=True):
            pdf.cell(w, h, cell, border=1, align=a)
        yy += h
    return yy


def _words(n: Decimal) -> str:
    ones = [
        "Zero",
        "One",
        "Two",
        "Three",
        "Four",
        "Five",
        "Six",
        "Seven",
        "Eight",
        "Nine",
        "Ten",
        "Eleven",
        "Twelve",
        "Thirteen",
        "Fourteen",
        "Fifteen",
        "Sixteen",
        "Seventeen",
        "Eighteen",
        "Nineteen",
    ]
    tens = ["_", "_", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def two(x: int) -> str:
        if x < 20:
            return ones[x]
        return tens[x // 10] + ("" if x % 10 == 0 else " " + ones[x % 10])

    def three(x: int) -> str:
        h, r = divmod(x, 100)
        parts = []
        if h:
            parts.append(ones[h] + " Hundred")
        if r:
            parts.append(two(r))
        return " ".join(parts)

    rupees = int(n)
    out = []
    for size, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        q, rupees = divmod(rupees, size)
        if q:
            out.append(f"{three(q)} {name}")
    if rupees:
        out.append(three(rupees))
    paise = int((n - int(n)) * 100)
    text = "Rupees " + (" ".join(out) or "Zero")
    if paise:
        text += f" and {two(paise)} Paise"
    return text + " Only"


def _tax_label(t: dict[str, Any], style: str) -> str:
    r = _rate_str(t["rate"])
    if style == "at":
        return f"{t['kind']} @ {r}%"
    if style == "paren":
        return f"{t['kind']} ({r}%)"
    if style == "long":
        name = {"CGST": "Central GST", "SGST": "State GST", "IGST": "Integrated GST"}[t["kind"]]
        return f"{name} {r}%"
    return f"Add: {t['kind']} {r}%"


def layout_classic(b: Built):
    pdf = _pdf()
    v = b.vendor
    _text(pdf, 15, 14, "TAX INVOICE", 13, "B", "C", 180)
    _text(pdf, 15, 20, "Original for Recipient", 7.5, "", "C", 180)
    _text(pdf, 15, 28, v.name, 12, "B")
    _text(pdf, 15, 34, v.address, 8.5)
    _text(pdf, 15, 38.5, f"{v.city}, {state_name(v.state)}", 8.5)
    _text(pdf, 15, 43, f"GSTIN: {b.vendor_gstin}", 8.5, "B")
    _text(pdf, 15, 47.5, f"State: {state_name(v.state)}   State Code: {v.state}", 8.5)
    if v.phone:
        _text(pdf, 15, 52, f"Phone: {v.phone}", 8.5)
    _text(pdf, 130, 28, f"Invoice No.: {b.number}", 9, "B")
    _text(pdf, 130, 33, f"Invoice Date: {b.when.strftime('%d/%m/%Y')}", 9)
    _text(pdf, 130, 38, "Reverse Charge: No", 9)
    pdf.set_draw_color(150, 150, 150)
    pdf.line(15, 58, 195, 58)
    _text(pdf, 15, 61, "Bill To:", 8.5, "B")
    _text(pdf, 15, 66, BUYER.name, 9.5, "B")
    _text(pdf, 15, 71, f"{BUYER.address}, {BUYER.city}", 8.5)
    _text(pdf, 15, 75.5, f"GSTIN: {b.buyer_gstin}", 8.5)
    _text(pdf, 15, 80, f"Place of Supply: {format_state(b.pos)}", 8.5)
    rows = [
        [
            str(i + 1),
            li["description"],
            li["hsn"],
            str(li["qty"]),
            li["unit"],
            inr(li["rate"]),
            inr(li["amount"]),
        ]
        for i, li in enumerate(b.lines)
    ]
    y = _table(
        pdf,
        15,
        88,
        [10, 64, 18, 16, 16, 26, 30],
        ["S.No", "Description of Goods", "HSN", "Qty", "Unit", "Rate", "Amount"],
        rows,
        ["C", "L", "C", "R", "C", "R", "R"],
    )
    y += 4
    totals = [("Taxable Value", b.taxable)]
    totals += [(_tax_label(t, "at"), t["amount"]) for t in b.taxes]
    if b.round_off:
        totals.append(("Round Off", b.round_off))
    for label, amt in totals:
        _text(pdf, 120, y, label, 9)
        _text(pdf, 160, y, inr(amt), 9, "", "R", 35)
        y += 5.5
    pdf.line(120, y, 195, y)
    _text(pdf, 120, y + 2, "Grand Total", 10, "B")
    _text(pdf, 160, y + 2, f"Rs. {inr(b.total)}", 10, "B", "R", 35)
    _text(pdf, 15, y + 12, _words(b.total), 8, "I")
    _text(pdf, 15, y + 28, "Declaration: goods once sold will not be taken back.", 7.5)
    _text(pdf, 130, y + 28, f"For {v.name}", 8.5, "B")
    _text(pdf, 130, y + 42, "Authorised Signatory", 8)
    return pdf


def layout_split(b: Built):
    pdf = _pdf()
    v = b.vendor
    pdf.set_fill_color(40, 48, 60)
    pdf.rect(0, 0, 210, 26, "F")
    pdf.set_text_color(255, 255, 255)
    _text(pdf, 15, 9, v.name.upper(), 15, "B")
    _text(pdf, 150, 10, "INVOICE", 14, "B", "R", 45)
    pdf.set_text_color(20, 20, 20)
    _text(pdf, 15, 34, "Billed By", 8, "B")
    _text(pdf, 110, 34, "Billed To", 8, "B")
    left = [v.name, v.address, f"{v.city}, {state_name(v.state)}", f"GSTIN {b.vendor_gstin}"]
    right = [
        BUYER.name,
        BUYER.address,
        f"{BUYER.city}, {state_name(BUYER.state)}",
        f"GSTIN {b.buyer_gstin}",
    ]
    for i, (lt, rt) in enumerate(zip(left, right, strict=True)):
        _text(pdf, 15, 39 + i * 4.6, lt, 8.5, "B" if i == 0 else "")
        _text(pdf, 110, 39 + i * 4.6, rt, 8.5, "B" if i == 0 else "")
    _text(pdf, 15, 62, f"Invoice # {b.number}", 9, "B")
    _text(pdf, 75, 62, f"Invoice Date {b.when.strftime('%d-%b-%Y')}", 9)
    _text(pdf, 135, 62, f"Place of Supply {state_name(b.pos)} ({b.pos})", 9)
    rows = [
        [
            str(i + 1),
            li["description"],
            li["hsn"],
            f"{_rate_str(li['gst'])}%",
            str(li["qty"]),
            inr(li["rate"]),
            inr(li["amount"]),
        ]
        for i, li in enumerate(b.lines)
    ]
    y = _table(
        pdf,
        15,
        70,
        [8, 66, 18, 14, 14, 28, 32],
        ["#", "Item", "HSN/SAC", "GST%", "Qty", "Price", "Amount"],
        rows,
        ["C", "L", "C", "C", "R", "R", "R"],
        fill=(253, 236, 200),
    )
    y += 5
    totals = [("Sub Total", b.taxable)] + [(_tax_label(t, "paren"), t["amount"]) for t in b.taxes]
    for label, amt in totals:
        _text(pdf, 125, y, label, 9)
        _text(pdf, 160, y, inr(amt), 9, "", "R", 35)
        y += 5.5
    pdf.set_fill_color(40, 48, 60)
    pdf.rect(122, y, 73, 8, "F")
    pdf.set_text_color(255, 255, 255)
    _text(pdf, 125, y + 2, "Total (INR)", 10, "B")
    _text(pdf, 160, y + 2, inr(b.total), 10, "B", "R", 33)
    pdf.set_text_color(20, 20, 20)
    _text(
        pdf, 15, y + 18, "Bank: Example Co-operative Bank, A/c 000000000000, IFSC EXMP0000001", 7.5
    )
    _text(pdf, 15, y + 23, "Payment due within 15 days. Thank you for your business.", 7.5)
    return pdf


def layout_services(b: Built):
    pdf = _pdf()
    v = b.vendor
    _text(pdf, 15, 15, v.name, 14, "B")
    _text(pdf, 15, 22, f"{v.address}, {v.city}", 8.5)
    _text(pdf, 15, 26.5, f"GSTIN: {b.vendor_gstin}" + (f"  |  {v.email}" if v.email else ""), 8.5)
    _text(pdf, 15, 38, "INVOICE", 20, "B")
    _text(pdf, 120, 36, "Invoice Number:", 9)
    _text(pdf, 152, 36, b.number, 9, "B")
    _text(pdf, 120, 41, "Invoice Date:", 9)
    _text(pdf, 152, 41, b.when.isoformat(), 9)
    _text(pdf, 120, 46, "Place of Supply:", 9)
    _text(pdf, 152, 46, format_state(b.pos), 9)
    _text(pdf, 15, 52, "Customer", 8, "B")
    _text(pdf, 15, 57, BUYER.name, 9.5, "B")
    _text(pdf, 15, 62, f"{BUYER.address}, {BUYER.city}", 8.5)
    _text(pdf, 15, 66.5, f"Customer GSTIN: {b.buyer_gstin}", 8.5)
    rows = []
    for li in b.lines:
        desc = li["description"]
        if li["qty"] != 1:
            desc = f"{desc} ({li['qty']} x {inr(li['rate'])})"
        rows.append([desc, li["hsn"], inr(li["amount"])])
    y = _table(
        pdf,
        15,
        76,
        [120, 25, 35],
        ["Description", "SAC", "Amount (Rs.)"],
        rows,
        ["L", "C", "R"],
        fill=(240, 240, 240),
    )
    y += 5
    totals = [("Taxable Amount", b.taxable)] + [
        (_tax_label(t, "long"), t["amount"]) for t in b.taxes
    ]
    for label, amt in totals:
        _text(pdf, 115, y, label, 9)
        _text(pdf, 160, y, inr(amt), 9, "", "R", 35)
        y += 5.5
    pdf.line(115, y, 195, y)
    _text(pdf, 115, y + 2, "Amount Payable", 10, "B")
    _text(pdf, 160, y + 2, f"INR {inr(b.total)}", 10, "B", "R", 35)
    _text(
        pdf, 15, y + 16, "This is a computer generated invoice and does not need a signature.", 7.5
    )
    return pdf


def layout_hsn_summary(b: Built):
    pdf = _pdf()
    v = b.vendor
    _text(pdf, 15, 14, v.name, 13, "B", "C", 180)
    _text(pdf, 15, 20, f"{v.address}, {v.city}", 8.5, "", "C", 180)
    _text(
        pdf,
        15,
        24.5,
        f"GSTIN/UIN: {b.vendor_gstin}   State Name: {state_name(v.state)}, Code: {v.state}",
        8.5,
        "",
        "C",
        180,
    )
    _text(pdf, 15, 31, "Tax Invoice", 11, "B", "C", 180)
    pdf.set_draw_color(150, 150, 150)
    pdf.rect(15, 37, 180, 22)
    _text(pdf, 17, 39, "Buyer (Bill to)", 8, "B")
    _text(pdf, 17, 43.5, BUYER.name, 9, "B")
    _text(pdf, 17, 48, f"{BUYER.address}, {BUYER.city}", 8)
    _text(pdf, 17, 52.5, f"GSTIN/UIN: {b.buyer_gstin}", 8)
    _text(pdf, 125, 39, f"Invoice No. {b.number}", 8.5, "B")
    _text(pdf, 125, 44, f"Dated {b.when.strftime('%d-%b-%y')}", 8.5)
    _text(pdf, 125, 49, f"Place of Supply: {state_name(b.pos)}", 8.5)
    rows = [
        [
            str(i + 1),
            li["description"],
            li["hsn"],
            f"{li['qty']} {li['unit']}",
            inr(li["rate"]),
            inr(li["amount"]),
        ]
        for i, li in enumerate(b.lines)
    ]
    y = _table(
        pdf,
        15,
        64,
        [10, 70, 20, 24, 26, 30],
        ["Sl", "Description of Goods", "HSN/SAC", "Quantity", "Rate", "Amount"],
        rows,
        ["C", "L", "C", "R", "R", "R"],
    )
    intra = any(t["kind"] == "CGST" for t in b.taxes)
    by_hsn: dict[tuple[str, Decimal], Decimal] = {}
    for li in b.lines:
        key = (li["hsn"], li["gst"])
        by_hsn[key] = by_hsn.get(key, Decimal("0")) + li["amount"]
    single = len({li["gst"] for li in b.lines}) == 1
    srows = []
    for (hsn, rate), base in by_hsn.items():
        if single and len(by_hsn) == 1:
            base = b.taxable
        if intra:
            half = rate / 2
            amt = _d(base * half / 100)
            srows.append(
                [
                    hsn,
                    inr(base),
                    f"{_rate_str(half)}%",
                    inr(amt),
                    f"{_rate_str(half)}%",
                    inr(amt),
                    inr(amt * 2),
                ]
            )
        else:
            amt = _d(base * rate / 100)
            srows.append([hsn, inr(base), f"{_rate_str(rate)}%", inr(amt), inr(amt)])
    y += 6
    if intra:
        y = _table(
            pdf,
            15,
            y,
            [24, 30, 20, 28, 20, 28, 30],
            [
                "HSN/SAC",
                "Taxable Value",
                "CGST Rate",
                "CGST Amount",
                "SGST Rate",
                "SGST Amount",
                "Total Tax",
            ],
            srows,
            ["C", "R", "C", "R", "C", "R", "R"],
            size=8,
        )
    else:
        y = _table(
            pdf,
            15,
            y,
            [30, 40, 30, 40, 40],
            ["HSN/SAC", "Taxable Value", "IGST Rate", "IGST Amount", "Total Tax"],
            srows,
            ["C", "R", "C", "R", "R"],
            size=8,
        )
    y += 5
    totals = [("Total Taxable Value", b.taxable)]
    for kind in ("CGST", "SGST", "IGST"):
        amt = sum((t["amount"] for t in b.taxes if t["kind"] == kind), Decimal("0"))
        if amt:
            totals.append((f"Total {kind}", amt))
    if b.round_off:
        totals.append(("Rounding Off", b.round_off))
    for label, amt in totals:
        _text(pdf, 120, y, label, 9)
        _text(pdf, 160, y, inr(amt), 9, "", "R", 35)
        y += 5.5
    _text(pdf, 120, y + 1, "Invoice Total", 10, "B")
    _text(pdf, 160, y + 1, inr(b.total), 10, "B", "R", 35)
    _text(pdf, 15, y + 10, "Amount Chargeable (in words): " + _words(b.total), 8)
    _text(pdf, 15, y + 22, "E. & O.E.", 7.5)
    return pdf


def layout_compact(b: Built):
    pdf = _pdf()
    v = b.vendor
    _text(pdf, 15, 14, v.name, 12, "B")
    _text(pdf, 15, 19.5, f"{v.address}, {v.city}", 8)
    _text(pdf, 15, 23.5, f"GST No: {b.vendor_gstin}", 8)
    _text(pdf, 150, 14, "BILL", 12, "B", "R", 45)
    pdf.line(15, 29, 195, 29)
    _text(pdf, 15, 32, f"Inv No: {b.number}", 8.5, "B")
    _text(pdf, 80, 32, f"Dt: {b.when.strftime('%d.%m.%Y')}", 8.5)
    _text(pdf, 140, 32, f"POS: {format_state(b.pos)}", 8.5)
    _text(pdf, 15, 38, f"M/s {BUYER.name}, {BUYER.city}", 8.5)
    _text(pdf, 15, 42.5, f"Buyer GST No: {b.buyer_gstin}", 8.5)
    rows = [
        [li["description"], li["hsn"], f"{li['qty']}", inr(li["rate"]), inr(li["amount"])]
        for li in b.lines
    ]
    y = _table(
        pdf,
        15,
        49,
        [80, 22, 18, 28, 32],
        ["Particulars", "HSN Code", "Qty", "Rate", "Value"],
        rows,
        ["L", "C", "R", "R", "R"],
        size=8,
        fill=(255, 255, 255),
    )
    y += 4
    totals = [("Total Before Tax", b.taxable)] + [
        (_tax_label(t, "add"), t["amount"]) for t in b.taxes
    ]
    if b.round_off:
        totals.append(("R/Off", b.round_off))
    for label, amt in totals:
        _text(pdf, 110, y, label, 8.5)
        _text(pdf, 160, y, inr(amt), 8.5, "", "R", 35)
        y += 5
    _text(pdf, 110, y + 1, "Net Amount", 9.5, "B")
    _text(pdf, 160, y + 1, inr(b.total), 9.5, "B", "R", 35)
    _text(pdf, 15, y + 12, "Subject to Mumbai jurisdiction. E&OE.", 7)
    return pdf


def layout_holdout(b: Built):
    """A sixth layout written after the extractor rules were frozen, used only for scoring."""
    pdf = _pdf()
    v = b.vendor
    _text(pdf, 15, 14, f"Seller: {v.name}", 11, "B")
    _text(pdf, 15, 20, f"{v.address}, {v.city}", 8)
    _text(pdf, 15, 24.5, f"GST Reg. No. {b.vendor_gstin}", 8)
    _text(pdf, 140, 14, "TAX INVOICE", 11, "B", "R", 55)
    _text(pdf, 140, 20, f"Bill No. {b.number}", 8.5, "", "R", 55)
    _text(
        pdf,
        140,
        24.5,
        f"Date of Invoice: {b.when.day} {b.when.strftime('%B %Y')}",
        8.5,
        "",
        "R",
        55,
    )
    pdf.line(15, 30, 195, 30)
    _text(pdf, 15, 33, f"Purchaser: {BUYER.name}", 9, "B")
    _text(pdf, 15, 38, f"{BUYER.address}, {BUYER.city}", 8)
    _text(pdf, 15, 42.5, f"Purchaser GSTIN - {b.buyer_gstin}", 8)
    _text(pdf, 140, 33, f"State of Supply: {state_name(b.pos)}", 8.5, "", "R", 55)
    rows = [
        [
            li["description"],
            li["hsn"],
            str(li["qty"]),
            inr(li["rate"]),
            f"{li['disc']}%",
            inr(li["amount"]),
        ]
        for li in b.lines
    ]
    y = _table(
        pdf,
        15,
        50,
        [70, 20, 14, 28, 16, 32],
        ["Item", "HSN", "Qty", "Unit Price", "Disc", "Line Total"],
        rows,
        ["L", "C", "R", "R", "R", "R"],
        size=8,
        fill=(225, 232, 240),
    )
    y += 5
    _text(pdf, 95, y, "Value of supply", 8.5)
    _text(pdf, 160, y, inr(b.taxable), 8.5, "", "R", 35)
    y += 5
    for t in b.taxes:
        base = t["base"]
        _text(pdf, 95, y, f"Output {t['kind']} {t['rate']:.2f}% on {inr(base)} =", 8.5)
        _text(pdf, 160, y, inr(t["amount"]), 8.5, "", "R", 35)
        y += 5
    if b.round_off:
        _text(pdf, 95, y, "Rounded off", 8.5)
        _text(pdf, 160, y, inr(b.round_off), 8.5, "", "R", 35)
        y += 5
    _text(pdf, 95, y + 1, "TOTAL PAYABLE (Rs.)", 10, "B")
    _text(pdf, 160, y + 1, inr(b.total), 10, "B", "R", 35)
    return pdf


HOLDOUT_SPECS: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("pinecrest", "PSL/INV/2399", "2026-12-01", ()),
    ("bluejay", "BJ/1158", "2026-12-02", ()),
    ("narmada", "NTS-0990", "2026-12-03", ("wrong_total",)),
    ("indrayani", "IOS/26-27/0131", "2026-12-07", ()),
    ("malabar", "MSP/26-27/503", "2026-12-10", ()),
    ("konkan", "KCL/2026/152", "2026-12-12", ()),
]
HOLDOUT_DIR = Path(__file__).parent / "data" / "holdout"


LAYOUTS = {
    "classic": layout_classic,
    "split": layout_split,
    "services": layout_services,
    "hsn_summary": layout_hsn_summary,
    "compact": layout_compact,
    "holdout": layout_holdout,
}


def hides_qty(b: Built, li: dict[str, Any]) -> bool:
    return b.extra.get("layout") == "services" and li["qty"] == 1


def truth(b: Built) -> dict[str, Any]:
    taxes: dict[str, Any] = {}
    for kind in ("CGST", "SGST", "IGST"):
        ts = [t for t in b.taxes if t["kind"] == kind]
        taxes[f"{kind.lower()}_amount"] = float(sum((t["amount"] for t in ts), Decimal("0")))
        taxes[f"{kind.lower()}_rates"] = sorted({float(t["rate"]) for t in ts})
    return {
        "file": b.filename,
        "layout": b.extra["layout"],
        "vendor_name": b.vendor.name,
        "vendor_gstin": b.vendor_gstin,
        "buyer_name": BUYER.name,
        "buyer_gstin": b.buyer_gstin,
        "invoice_number": b.number,
        "invoice_date": b.when.isoformat(),
        "place_of_supply": b.pos,
        "hsn_codes": sorted({li["hsn"] for li in b.lines}),
        "line_items": [
            {
                "description": li["description"],
                "hsn": li["hsn"],
                # The services layout prints no quantity or rate for a single unit.
                "quantity": None if hides_qty(b, li) else li["qty"],
                "rate": None if hides_qty(b, li) else float(li["rate"]),
                "amount": float(li["amount"]),
            }
            for li in b.lines
        ],
        "taxable_value": float(b.taxable),
        **taxes,
        "round_off": float(b.round_off),
        "total": float(b.total),
        "errors": list(b.errors),
        "expected_issues": sorted(ERROR_CHECKS[e] for e in b.errors),
    }


def generate(out: Path = SAMPLES_DIR, seed: int = 7) -> list[dict[str, Any]]:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.pdf"):
        old.unlink()
    records = []
    first: dict[tuple[str, str], Built] = {}
    for n, spec in enumerate(SPECS, 1):
        key = (spec[0], spec[1])
        if "duplicate" in spec[3] and key in first:
            orig = first[key]
            b = Built(**{**orig.__dict__, "errors": spec[3], "extra": {}})
            layout = "classic"
            b.filename = f"{n:02d}_{spec[0]}_{spec[1].replace('/', '-')}_resent.pdf"
        else:
            b = build(spec, seed)
            first.setdefault(key, b)
            layout = b.vendor.template
            b.filename = f"{n:02d}_{spec[0]}_{spec[1].replace('/', '-')}.pdf"
        b.extra["layout"] = layout
        LAYOUTS[layout](b).output(str(out / b.filename))
        records.append(truth(b))
    (out / "ground_truth.json").write_text(json.dumps(records, indent=2) + "\n")
    return records


def generate_holdout(out: Path = HOLDOUT_DIR, seed: int = 11) -> list[dict[str, Any]]:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.pdf"):
        old.unlink()
    records = []
    for n, spec in enumerate(HOLDOUT_SPECS, 1):
        b = build(spec, seed, discounts=True)
        b.extra["layout"] = "holdout"
        b.filename = f"h{n:02d}_{spec[0]}_{spec[1].replace('/', '-')}.pdf"
        layout_holdout(b).output(str(out / b.filename))
        records.append(truth(b))
    (out / "ground_truth.json").write_text(json.dumps(records, indent=2) + "\n")
    return records


def main(out: str | None = None) -> int:
    root = Path(out) if out else None
    recs = generate(root / "samples" if root else SAMPLES_DIR)
    held = generate_holdout(root / "holdout" if root else HOLDOUT_DIR)
    print(f"wrote {len(recs)} sample and {len(held)} held-out invoices with ground truth")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
