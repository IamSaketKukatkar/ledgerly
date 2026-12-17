import pytest
from conftest import make_invoice

from ledgerly.store import EditError, InvoiceStore, coerce_field


def test_add_assigns_unique_ids_and_flags_later_duplicate():
    s = InvoiceStore()
    a = s.add(make_invoice(id="x"))
    b = s.add(make_invoice(id="x"))
    assert a.id == "x" and b.id == "x-2"
    assert b.duplicate_of == "x" and b.status == "fail"
    assert a.status == "ok"


def test_deleting_the_original_clears_the_duplicate():
    s = InvoiceStore()
    s.add(make_invoice(id="a"))
    b = s.add(make_invoice(id="b"))
    assert b.duplicate_of == "a"
    assert s.delete("a")
    assert s.get("b").duplicate_of is None and s.get("b").status == "ok"
    assert not s.delete("nope")


def test_update_marks_user_source_and_revalidates():
    s = InvoiceStore()
    s.add(make_invoice(id="a", fields={"total": 2770.0}))
    assert s.get("a").status == "fail"
    inv = s.update("a", {"fields": {"total": "Rs. 1,770.00"}})
    assert inv.value("total") == 1770.0
    assert inv.fields["total"].source == "user" and inv.fields["total"].confidence == 1.0
    assert inv.status == "ok" and inv.edited


def test_update_line_items_and_taxes():
    s = InvoiceStore()
    s.add(make_invoice(id="a"))
    inv = s.update(
        "a",
        {
            "line_items": [{"description": "All", "hsn": "4911", "amount": 1500}],
            "tax_lines": [{"kind": "IGST", "rate": 18, "amount": 270}],
        },
    )
    assert len(inv.line_items) == 1 and inv.line_items[0].source == "user"
    assert {c.id: c.status for c in inv.checks}["tax_type"] == "fail"


@pytest.mark.parametrize(
    ("patch", "msg"),
    [
        ({"fields": {"nope": 1}}, "Unknown field"),
        ({"fields": {"total": "abc"}}, "not an amount"),
        ({"fields": {"invoice_date": "someday"}}, "not a date"),
        ({"fields": {"place_of_supply": "Atlantis"}}, "not a state"),
        ({"tax_lines": [{"kind": "VAT", "amount": 1}]}, "Tax lines"),
    ],
)
def test_update_rejects_bad_values(patch, msg):
    s = InvoiceStore()
    s.add(make_invoice(id="a"))
    with pytest.raises(EditError, match=msg):
        s.update("a", patch)


def test_update_unknown_invoice():
    with pytest.raises(KeyError):
        InvoiceStore().update("zzz", {})


def test_coerce_field():
    assert coerce_field("vendor_gstin", " 27zzafs4821k1z0 ") == "27ZZAFS4821K1Z0"
    assert coerce_field("invoice_date", "14-Nov-2026") == "2026-11-14"
    assert coerce_field("place_of_supply", "Karnataka") == "29"
    assert coerce_field("taxable_value", 12) == 12.0
    assert coerce_field("vendor_name", "  ") is None


def test_persistence_round_trip(tmp_path):
    root = tmp_path / "data"
    s = InvoiceStore(persist=True, root=root)
    s.add(make_invoice(id="a"), pdf=b"%PDF-1.4 fake")
    s.update("a", {"fields": {"vendor_name": "Renamed Co"}})
    again = InvoiceStore(persist=True, root=root)
    assert len(again) == 1
    assert again.get("a").value("vendor_name") == "Renamed Co"
    assert again.file("a") == b"%PDF-1.4 fake"
    again.clear()
    assert len(InvoiceStore(persist=True, root=root)) == 0
    assert not (root / "files" / "a.pdf").exists()


def test_replace_keeps_position():
    s = InvoiceStore()
    s.add(make_invoice(id="a"))
    s.add(make_invoice(id="b", fields={"invoice_number": "OTHER/2", "invoice_date": "2026-11-03"}))
    s.replace(make_invoice(id="a", fields={"vendor_name": "New"}))
    assert [i.id for i in s.list()] == ["a", "b"]
    with pytest.raises(KeyError):
        s.replace(make_invoice(id="zzz"))
