import csv
import io

from conftest import INTERSTATE_VENDOR, make_invoice
from openpyxl import load_workbook

from ledgerly.export import (
    B2B_COLUMNS,
    b2b_rows,
    itc_status,
    months,
    summary,
    summary_csv,
    to_csv,
    to_xlsx,
)
from ledgerly.models import LineItem, TaxLine
from ledgerly.store import InvoiceStore


def mixed_rate_invoice(**over):
    items = [
        LineItem(description="Sketchbooks", hsn="4820", amount=1000.0),
        LineItem(description="Cards", hsn="4911", amount=500.0),
    ]
    taxes = [
        TaxLine(kind="IGST", rate=5, amount=50.0),
        TaxLine(kind="IGST", rate=18, amount=90.0),
    ]
    fields = {"vendor_gstin": INTERSTATE_VENDOR, "vendor_name": "Deccan Cloudline Hosting Pvt Ltd",
              "total": 1640.0, "invoice_number": "D/1"}  # fmt: skip
    fields.update(over.pop("fields", {}))
    return make_invoice(items=items, taxes=taxes, fields=fields, **over)


def store_with(*invs):
    s = InvoiceStore()
    for inv in invs:
        s.add(inv)
    return s.list()


def test_b2b_rows_one_row_per_rate():
    [inv] = store_with(mixed_rate_invoice())
    rows = b2b_rows([inv])
    assert [r["Rate"] for r in rows] == [5.0, 18.0]
    assert [r["Taxable Value"] for r in rows] == [1000.0, 500.0]
    assert rows[0]["Integrated Tax"] == 50.0 and rows[0]["Central Tax"] == 0.0
    assert rows[0]["Invoice Date"] == "02-11-2026"
    assert rows[0]["Place Of Supply"] == "27-Maharashtra"
    assert rows[0]["ITC Eligible"] == "Yes"


def test_b2b_rows_intra_state_single_rate():
    [inv] = store_with(make_invoice())
    [row] = b2b_rows([inv])
    assert row["Rate"] == 18.0 and row["Central Tax"] == 135.0 and row["State/UT Tax"] == 135.0


def test_itc_held_for_failures_duplicates_and_other_state():
    a, b, c = store_with(
        make_invoice(id="a"),
        make_invoice(id="b"),  # duplicate of a
        make_invoice(
            id="c",
            fields={
                "invoice_number": "X/2",
                "place_of_supply": "29",
                "vendor_gstin": INTERSTATE_VENDOR,
            },
        ),
    )
    assert itc_status(a) == (True, "")
    assert itc_status(b)[1].startswith("Duplicate")
    assert "29-Karnataka" in itc_status(c)[1]
    bad = store_with(make_invoice(id="d", fields={"total": 99.0}))[0]
    assert itc_status(bad)[1].startswith("Fix first: Invoice total")


def test_summary_totals_by_vendor_rate_and_itc():
    invs = store_with(
        make_invoice(id="a"),
        make_invoice(id="b"),  # duplicate, excluded from totals
        mixed_rate_invoice(id="c"),
        make_invoice(id="d", fields={"invoice_number": "OCT/1", "invoice_date": "2026-10-05"}),
    )
    s = summary(invs, "2026-11")
    assert s["invoices"] == 3 and s["counted"] == 2
    assert s["totals"]["taxable"] == 3000.0
    assert s["totals"]["tax"] == 410.0
    assert s["totals"]["total"] == 1770.0 + 1640.0
    assert [v["invoices"] for v in s["by_vendor"]] == [1, 1]
    assert {r["rate"]: r["taxable"] for r in s["by_rate"]} == {5.0: 1000.0, 18.0: 2000.0}
    assert s["itc"] == {"igst": 140.0, "cgst": 135.0, "sgst": 135.0, "cess": 0.0, "total": 410.0}
    assert len(s["itc_held"]) == 1 and s["itc_held_tax"] == 270.0
    assert summary(invs)["invoices"] == 4
    assert months(invs) == ["2026-11", "2026-10"]


def test_csv_outputs():
    invs = store_with(make_invoice(), mixed_rate_invoice(id="c"))
    text = to_csv(b2b_rows(invs))
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0]) == B2B_COLUMNS and len(rows) == 3
    assert to_csv([]).startswith("GSTIN of Supplier,")
    s = summary_csv(summary(invs))
    assert s.splitlines()[0].startswith("Section,Key") and "ITC eligible" in s


def test_xlsx_workbook():
    invs = store_with(make_invoice(), make_invoice(id="dup"))
    wb = load_workbook(io.BytesIO(to_xlsx(invs)))
    assert wb.sheetnames == ["B2B", "By vendor", "By rate", "ITC", "Checks"]
    b2b = wb["B2B"]
    assert [c.value for c in b2b[1]][:3] == B2B_COLUMNS[:3]
    assert b2b.max_row == 3
    assert "##,##0.00" in b2b.cell(row=2, column=5).number_format
    checks = [r for r in wb["Checks"].iter_rows(min_row=2, values_only=True)]
    assert any(r[2] == "Duplicate" for r in checks)
