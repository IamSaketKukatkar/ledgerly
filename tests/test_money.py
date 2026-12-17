import pytest

from ledgerly.money import fmt_inr, group_indian, money_tokens, parse_money, round2


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Rs. 1,23,456.50", 123456.5),
        ("INR 31,849.38", 31849.38),
        ("₹2,450", 2450.0),
        ("123,456.78", 123456.78),
        ("-0.40", -0.4),
        ("(0.40)", -0.4),
        ("no money", None),
        (None, None),
    ],
)
def test_parse_money(text, value):
    assert parse_money(text) == value


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (0, "₹0.00"),
        (999, "₹999.00"),
        (1000, "₹1,000.00"),
        (123456.5, "₹1,23,456.50"),
        (12345678.9, "₹1,23,45,678.90"),
        (-1500.255, "-₹1,500.26"),
    ],
)
def test_fmt_inr_uses_indian_grouping(value, text):
    assert fmt_inr(value) == text


def test_fmt_inr_none_and_symbol():
    assert fmt_inr(None) == ""
    assert fmt_inr(2450, symbol="") == "2,450.00"


def test_group_indian():
    assert group_indian(100000) == "1,00,000"
    assert group_indian(-1234567) == "-12,34,567"


def test_money_tokens_finds_decimal_amounts_only():
    toks = money_tokens("Courier 22 Pcs 160.00 3,520.00")
    assert [t[0] for t in toks] == [160.0, 3520.0]


def test_round2_half_up():
    assert round2(2.675) == 2.68
