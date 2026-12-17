import pytest

from ledgerly.gstin import (
    check_char,
    format_state,
    is_valid_gstin,
    make_gstin,
    state_code_from_text,
    validate_gstin,
)
from ledgerly.samples import BUYER, VENDORS


def test_make_gstin_is_valid_and_has_expected_shape():
    g = make_gstin("27", "ZZTFT9034G")
    assert len(g) == 15 and g[:2] == "27" and g[12:14] == "1Z"
    assert is_valid_gstin(g)


@pytest.mark.parametrize("party", [BUYER, *VENDORS.values()])
def test_every_synthetic_gstin_is_valid_and_marked_synthetic(party):
    assert is_valid_gstin(party.gstin)
    assert party.pan.startswith("ZZ"), "synthetic PANs all start with ZZ"
    assert party.gstin[:2] == party.state


def test_any_single_character_change_is_caught():
    g = make_gstin("29", "ZZBCD7315Q")
    for i in range(15):
        for ch in "0A7Z":
            if ch == g[i]:
                continue
            bad = g[:i] + ch + g[i + 1 :]
            assert not validate_gstin(bad).ok, f"{bad} (position {i}) should fail"


def test_adjacent_transposition_is_caught():
    g = make_gstin("27", "ZZTFT9034G")
    bad = g[:8] + g[9] + g[8] + g[10:]
    assert bad != g and not is_valid_gstin(bad)


def test_check_char_matches_last_character():
    g = make_gstin("07", "ZZGFB3047H")
    assert check_char(g[:14]) == g[14]


@pytest.mark.parametrize(
    ("value", "fragment"),
    [
        (None, "missing"),
        ("27ZZTFT9034G1Z", "14 characters"),
        ("27ZZTFT9034G1Z!", "other than letters"),
        ("27ZZT1T9034G1ZI", "pattern"),
        ("28ZZTFT9034G1ZI", "not a GST state code"),
    ],
)
def test_validate_gstin_reasons(value, fragment):
    res = validate_gstin(value)
    assert not res.ok
    assert fragment in res.reason


def test_checksum_reason_names_the_expected_character():
    good = make_gstin("27", "ZZTFT9034G")
    bad = good[:14] + ("A" if good[14] != "A" else "B")
    res = validate_gstin(bad)
    assert not res.ok and f"should be {good[14]}" in res.reason


def test_lowercase_and_spaces_are_tolerated():
    assert validate_gstin(" " + make_gstin("27", "ZZTFT9034G").lower() + " ").ok


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("27-Maharashtra", "27"),
        ("Maharashtra (27)", "27"),
        ("KARNATAKA", "29"),
        ("New Delhi", "07"),
        ("Tamil Nadu", "33"),
        ("West Bengal", "19"),
        ("Andhra Pradesh", "37"),
        ("Atlantis", None),
        ("", None),
    ],
)
def test_state_code_from_text(text, code):
    assert state_code_from_text(text) == code


def test_format_state():
    assert format_state("29") == "29-Karnataka"
    assert format_state(None) == ""
