import pytest

from ledgerly.extract import (
    extract_rules,
    find_gstins,
    parse_date,
    parse_item_row,
    split_lines,
)

TEXT_INVOICE = """
                     TAX INVOICE
  Sahyadri Paper & Print Works              Invoice No.: SPW/26-27/0999
  Shop 12, Laxmi Road, Pune 411030          Invoice Date: 14/11/2026
  GSTIN: 27ZZAFS4821K1Z0
  Bill To:
  Tamarind Loop Design Studio LLP
  GSTIN: 27ZZTFT9034G1ZI
  Place of Supply: 27-Maharashtra
  S.No Description of Goods      HSN      Qty Unit        Rate     Amount
   1  Visiting cards matt finish 4911    1898 Nos         1.10     2,087.80
   2  Copper wire 1.5 sq mm 90 m 8544       3 Coil   1,640.00     4,920.00
                                Taxable Value           7,007.80
                                CGST @ 9%                 630.70
                                SGST @ 9%                 630.70
                                Round Off                  -0.20
                                Grand Total          Rs. 8,269.00
"""


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("14/11/2026", "2026-11-14"),
        ("14-11-2026", "2026-11-14"),
        ("14.11.2026", "2026-11-14"),
        ("2026-11-14", "2026-11-14"),
        ("14-Nov-2026", "2026-11-14"),
        ("14-Nov-26", "2026-11-14"),
        ("14 November 2026", "2026-11-14"),
        ("November 14, 2026", "2026-11-14"),
        ("3rd Dec 2026", "2026-12-03"),
        ("31/02/2026", None),
        ("no date", None),
    ],
)
def test_parse_date_day_first(text, iso):
    assert parse_date(text)[0] == iso


def test_split_lines_keeps_columns_apart():
    lines = split_lines("Billed By                 Billed To\nAcme  Traders        Buyer Co")
    assert [s.text for s in lines[0].segments] == ["Billed By", "Billed To"]
    assert lines[1].segments[0].text == "Acme Traders"
    assert lines[1].segments[1].start > 10


def test_item_row_four_digit_quantity_is_not_mistaken_for_hsn():
    li = parse_item_row("2 Visiting cards matt finish 4911 1898 Nos 1.10 2,087.80")
    assert (li.hsn, li.quantity, li.rate, li.amount) == ("4911", 1898, 1.10, 2087.80)
    assert li.description == "Visiting cards matt finish" and li.unit == "Nos"


def test_item_row_with_numbers_in_description():
    li = parse_item_row("3 Copper wire 1.5 sq mm 90 m 8544 3 Coil 1,640.00 4,920.00")
    assert li.description == "Copper wire 1.5 sq mm 90 m"
    assert (li.hsn, li.quantity, li.rate) == ("8544", 3, 1640.0)


def test_item_row_with_gst_column():
    li = parse_item_row("1 Recycled notepads A5 4820 5% 35 45.00 1,575.00")
    assert li.gst_rate == 5 and li.quantity == 35 and li.amount == 1575.0


def test_service_row_reads_quantity_from_description():
    li = parse_item_row("SSL certificate renewal (1 year) (9 x 2,999.00) 998315 26,991.00")
    assert li.description == "SSL certificate renewal (1 year)"
    assert (li.hsn, li.quantity, li.rate, li.amount) == ("998315", 9, 2999.0, 26991.0)


def test_service_row_without_quantity_has_lower_confidence():
    li = parse_item_row("Dedicated desks x 4 997212 34,000.00")
    assert li.quantity is None and li.confidence < 0.9


@pytest.mark.parametrize(
    "row",
    ["Taxable Value 7,007.80", "8536 6,441.00 9% 579.69 9% 579.69 1,159.38", "1 2 3 4"],
)
def test_non_item_rows_are_rejected(row):
    assert parse_item_row(row) is None


def test_extract_rules_on_text_invoice():
    r = extract_rules(TEXT_INVOICE)
    f = {k: v.value for k, v in r.fields.items()}
    assert f["vendor_name"] == "Sahyadri Paper & Print Works"
    assert f["vendor_gstin"] == "27ZZAFS4821K1Z0"
    assert f["buyer_name"] == "Tamarind Loop Design Studio LLP"
    assert f["buyer_gstin"] == "27ZZTFT9034G1ZI"
    assert f["invoice_number"] == "SPW/26-27/0999"
    assert f["invoice_date"] == "2026-11-14"
    assert f["place_of_supply"] == "27"
    assert f["taxable_value"] == 7007.80
    assert f["round_off"] == -0.20
    assert f["total"] == 8269.0
    assert len(r.line_items) == 2
    assert [(t.kind, t.rate, t.amount) for t in r.tax_lines] == [
        ("CGST", 9.0, 630.70),
        ("SGST", 9.0, 630.70),
    ]


def test_gstin_roles_from_column_headers():
    text = (
        "Billed By                            Billed To\n"
        "Acme Traders                         Tamarind Loop Design Studio LLP\n"
        "GSTIN 27ZZAFS4821K1Z0                GSTIN 29ZZBCD7315Q1Z1\n"
    )
    out = find_gstins(split_lines(text))
    assert out["vendor_gstin"].value == "27ZZAFS4821K1Z0"
    assert out["buyer_gstin"].value == "29ZZBCD7315Q1Z1"


def test_gstin_role_from_inline_label_and_short_gstin_is_still_captured():
    text = "GST No: 27ZZCFK2290M1ZZ\nBuyer GST No: 27ZZTFT034G1ZI\n"
    out = find_gstins(split_lines(text))
    assert out["vendor_gstin"].value == "27ZZCFK2290M1ZZ"
    assert out["buyer_gstin"].value == "27ZZTFT034G1ZI"  # 14 chars: kept so validation can flag it


def test_hsn_summary_table_gives_tax_per_rate():
    text = """Sl Description of Goods  HSN/SAC  Quantity  Rate  Amount
1 Deluxe room per night 996311 3 Night 4,200.00 12,600.00
2 Conference hall half day 997212 1 Slot 9,500.00 9,500.00
HSN/SAC Taxable Value CGST Rate CGST Amount SGST Rate SGST Amount Total Tax
996311 12,600.00 2.5% 315.00 2.5% 315.00 630.00
997212 9,500.00 9% 855.00 9% 855.00 1,710.00
Total Taxable Value 22,100.00
Total CGST 1,170.00
Total SGST 1,170.00
Invoice Total 24,440.00
"""
    r = extract_rules(text)
    got = sorted((t.kind, t.rate, t.amount) for t in r.tax_lines)
    assert got == [
        ("CGST", 2.5, 315.0),
        ("CGST", 9.0, 855.0),
        ("SGST", 2.5, 315.0),
        ("SGST", 9.0, 855.0),
    ]
    assert all(t.confidence == 0.95 for t in r.tax_lines)  # agrees with the printed totals
    assert len(r.line_items) == 2


def test_rate_is_inferred_when_only_totals_are_printed():
    text = (
        "Item HSN Amount\nWidget repair 998719 1,000.00\n"
        "Sub Total 1,000.00\nIGST 180.00\nTotal Amount 1,180.00\n"
    )
    r = extract_rules(text)
    assert [(t.kind, t.rate) for t in r.tax_lines] == [("IGST", 18.0)]
    assert any("inferred" in n for n in r.notes)


def test_missing_labels_fall_back_with_low_confidence():
    r = extract_rules("Acme Traders\nWidget 1,000.00\nSomething 1,180.00\n")
    assert r.fields["total"].value == 1180.0 and r.fields["total"].confidence < 0.6
    assert "invoice_number" not in r.fields


def test_place_of_supply_falls_back_to_buyer_state():
    text = "Acme Traders\nGSTIN: 27ZZAFS4821K1Z0\nBill To: Buyer Co\nGSTIN: 29ZZBCD7315Q1Z1\n"
    r = extract_rules(text)
    assert r.fields["place_of_supply"].value == "29"
    assert r.fields["place_of_supply"].source == "derived"


def test_place_of_supply_abbreviation():
    r = extract_rules("POS: MH\n")
    assert r.fields["place_of_supply"].value == "27"
