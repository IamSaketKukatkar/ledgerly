from datetime import date

import pytest
from conftest import BUYER, INTERSTATE_VENDOR, make_invoice

from ledgerly.models import LineItem, TaxLine
from ledgerly.validate import norm_invoice_no, rate_bases, validate


def statuses(inv):
    return {c.id: c.status for c in inv.checks}


def reason(inv, cid):
    return next(c.reason for c in inv.checks if c.id == cid)


def test_clean_invoice_passes_everything(clean_invoice):
    inv = validate(clean_invoice)
    assert inv.status == "ok"
    assert set(statuses(inv).values()) == {"pass"}
    assert all(f.score == f.confidence for f in inv.fields.values())


def test_missing_required_fields():
    inv = validate(make_invoice(fields={"invoice_number": None, "total": None}, items=[]))
    assert statuses(inv)["required"] == "fail"
    r = reason(inv, "required")
    assert "invoice number" in r and "invoice total" in r and "line items" in r


def test_bad_vendor_checksum_fails_and_lowers_score():
    good = make_invoice().value("vendor_gstin")
    bad = good[:14] + ("A" if good[14] != "A" else "B")
    inv = validate(make_invoice(fields={"vendor_gstin": bad}))
    assert statuses(inv)["vendor_gstin"] == "fail"
    assert "Check character" in reason(inv, "vendor_gstin")
    assert inv.fields["vendor_gstin"].score == pytest.approx(0.475, abs=0.006)  # 0.95 x 0.5
    assert inv.status == "fail"


def test_missing_buyer_gstin_is_a_warning():
    inv = validate(make_invoice(fields={"buyer_gstin": None}))
    assert statuses(inv)["buyer_gstin"] == "warn"
    assert inv.status == "review"


def test_place_of_supply_other_state_warns():
    inv = validate(
        make_invoice(fields={"place_of_supply": "29", "vendor_gstin": INTERSTATE_VENDOR})
    )
    s = statuses(inv)
    assert s["place_of_supply"] == "warn"
    assert "29-Karnataka" in reason(inv, "place_of_supply")
    assert s["tax_type"] == "pass"  # vendor and POS both in Karnataka: CGST+SGST is right


def test_intra_state_charging_igst_fails():
    inv = validate(make_invoice(taxes=[TaxLine(kind="IGST", rate=18, amount=270.0)]))
    assert statuses(inv)["tax_type"] == "fail"
    assert "intra-state" in reason(inv, "tax_type")


def test_inter_state_charging_cgst_sgst_fails():
    inv = validate(make_invoice(fields={"vendor_gstin": INTERSTATE_VENDOR}))
    assert statuses(inv)["tax_type"] == "fail"
    assert "inter-state" in reason(inv, "tax_type")


def test_inter_state_igst_passes():
    inv = validate(
        make_invoice(
            fields={"vendor_gstin": INTERSTATE_VENDOR},
            taxes=[TaxLine(kind="IGST", rate=18, amount=270.0)],
        )
    )
    assert statuses(inv)["tax_type"] == "pass"
    assert inv.status == "ok"


def test_no_tax_lines_warns():
    inv = validate(make_invoice(taxes=[], fields={"total": 1500.0}))
    assert statuses(inv)["tax_type"] == "warn"
    assert statuses(inv)["tax_amount"] == "skip"


def test_line_math_fails_with_detail():
    items = [
        LineItem(description="Letterheads", hsn="4911", quantity=100, rate=10.0, amount=1100.0),
        LineItem(description="Envelopes", hsn="4817", amount=400.0),
    ]
    inv = validate(make_invoice(items=items))
    assert statuses(inv)["line_math"] == "fail"
    assert "line 1" in reason(inv, "line_math")


def test_lines_not_adding_up_fail():
    inv = validate(make_invoice(fields={"taxable_value": 2000.0, "total": 2360.0},
                                taxes=[TaxLine(kind="CGST", rate=9, amount=180.0),
                                       TaxLine(kind="SGST", rate=9, amount=180.0)]))  # fmt: skip
    s = statuses(inv)
    assert s["line_sum"] == "fail" and s["tax_amount"] == "pass" and s["total"] == "pass"
    assert "₹1,500.00" in reason(inv, "line_sum") and "₹2,000.00" in reason(inv, "line_sum")


def test_wrong_tax_amount_and_unequal_halves():
    taxes = [TaxLine(kind="CGST", rate=9, amount=225.0), TaxLine(kind="SGST", rate=9, amount=135.0)]
    inv = validate(make_invoice(taxes=taxes, fields={"total": 1860.0}))
    s = statuses(inv)
    assert s["tax_amount"] == "fail" and s["total"] == "pass"
    r = reason(inv, "tax_amount")
    assert "must be equal" in r and "should be ₹135.00" in r


def test_tax_within_one_rupee_passes():
    taxes = [TaxLine(kind="CGST", rate=9, amount=135.6), TaxLine(kind="SGST", rate=9, amount=135.6)]
    inv = validate(make_invoice(taxes=taxes, fields={"total": 1771.2}))
    assert statuses(inv)["tax_amount"] == "pass"


def test_wrong_total_fails_with_difference():
    inv = validate(make_invoice(fields={"total": 2770.0}))
    assert statuses(inv)["total"] == "fail"
    assert "difference of ₹1,000.00" in reason(inv, "total")
    assert inv.fields["total"].score < 0.6


def test_round_off_is_used_and_small_unprinted_rounding_is_accepted():
    inv = validate(make_invoice(fields={"total": 1770.4, "round_off": 0.4}))
    assert statuses(inv)["total"] == "pass"
    inv = validate(make_invoice(fields={"total": 1770.4}))
    assert statuses(inv)["total"] == "pass"


def test_odd_rate_and_bad_hsn_warn():
    items = [LineItem(description="Thing", hsn="12", quantity=1, rate=1500, amount=1500.0)]
    taxes = [TaxLine(kind="CGST", rate=7, amount=105.0), TaxLine(kind="SGST", rate=7, amount=105.0)]
    inv = validate(make_invoice(items=items, taxes=taxes, fields={"total": 1710.0}))
    s = statuses(inv)
    assert s["rate_slab"] == "warn" and "14%" in reason(inv, "rate_slab")
    assert s["hsn"] == "warn"


def test_sac_must_be_six_digits():
    items = [LineItem(description="Hosting", hsn="9983", amount=1500.0)]
    inv = validate(make_invoice(items=items))
    assert statuses(inv)["hsn"] == "warn"


def test_future_date_warns():
    inv = validate(make_invoice(), today=date(2026, 10, 1))
    assert statuses(inv)["invoice_date"] == "warn"


def test_duplicate_of_earlier_invoice():
    first = validate(make_invoice(id="a"))
    second = validate(
        make_invoice(id="b", fields={"invoice_number": "spw 26-27 0001"}), earlier=[first]
    )
    assert statuses(second)["duplicate"] == "fail"
    assert second.duplicate_of == "a"
    assert statuses(first)["duplicate"] == "pass"


def test_possible_duplicate_same_date_and_total():
    first = validate(make_invoice(id="a"))
    second = validate(make_invoice(id="b", fields={"invoice_number": "SPW/9"}), earlier=[first])
    assert statuses(second)["duplicate"] == "warn"
    assert second.duplicate_of is None


def test_same_number_from_another_vendor_is_not_a_duplicate():
    first = validate(make_invoice(id="a"))
    other = make_invoice(id="b", fields={"vendor_gstin": BUYER})
    assert statuses(validate(other, earlier=[first]))["duplicate"] == "pass"


def test_rate_bases_assigns_lines_to_rates_by_matching_tax():
    items = [
        LineItem(description="Sketchbooks", hsn="4820", amount=3145.0),
        LineItem(description="Cards", hsn="4911", amount=2087.8),
    ]
    taxes = [
        TaxLine(kind="CGST", rate=2.5, amount=78.63),
        TaxLine(kind="SGST", rate=2.5, amount=78.63),
        TaxLine(kind="CGST", rate=9, amount=187.9),
        TaxLine(kind="SGST", rate=9, amount=187.9),
    ]
    inv = make_invoice(items=items, taxes=taxes, fields={"taxable_value": 5232.8})
    bases, how = rate_bases(inv)
    assert how == "matched" and bases == {5.0: 3145.0, 18.0: 2087.8}


def test_rate_bases_uses_line_rates_when_printed():
    items = [
        LineItem(description="A", hsn="4820", amount=100.0, gst_rate=5),
        LineItem(description="B", hsn="4911", amount=200.0, gst_rate=18),
    ]
    taxes = [TaxLine(kind="IGST", rate=5, amount=5.0), TaxLine(kind="IGST", rate=18, amount=36.0)]
    bases, how = rate_bases(make_invoice(items=items, taxes=taxes))
    assert how == "line_rates" and bases == {5.0: 100.0, 18.0: 200.0}


def test_rate_bases_unknown_gives_warning():
    items = [LineItem(description="A", hsn="4820", amount=100.0)]
    taxes = [TaxLine(kind="IGST", rate=5, amount=50.0), TaxLine(kind="IGST", rate=18, amount=1.0)]
    inv = validate(make_invoice(items=items, taxes=taxes, fields={"taxable_value": 100.0}))
    assert statuses(inv)["tax_amount"] == "warn"


def test_norm_invoice_no():
    assert norm_invoice_no(" spw/26-27/0001 ") == "SPW26270001"
    assert norm_invoice_no(None) == ""
