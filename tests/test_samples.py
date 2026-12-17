import json

from conftest import HOLDOUT, SAMPLES

from ledgerly.gstin import is_valid_gstin
from ledgerly.samples import ERROR_CHECKS, SPECS, generate, generate_holdout


def test_ground_truth_matches_files_and_specs(truth):
    assert len(truth) == len(SPECS) == 30
    for row in truth:
        assert (SAMPLES / row["file"]).exists()
        assert row["expected_issues"] == sorted(ERROR_CHECKS[e] for e in row["errors"])
    layouts = {row["layout"] for row in truth}
    assert layouts == {"classic", "split", "services", "hsn_summary", "compact"}
    assert sum(bool(r["errors"]) for r in truth) == 8


def test_clean_invoices_are_internally_consistent(truth):
    for row in truth:
        if row["errors"]:
            continue
        assert is_valid_gstin(row["vendor_gstin"]) and is_valid_gstin(row["buyer_gstin"])
        lines = round(sum(li["amount"] for li in row["line_items"]), 2)
        assert lines == row["taxable_value"]
        tax = row["cgst_amount"] + row["sgst_amount"] + row["igst_amount"]
        assert round(row["taxable_value"] + tax + row["round_off"], 2) == row["total"]


def test_generation_is_deterministic(tmp_path):
    recs = generate(tmp_path / "s")
    assert recs == json.loads((SAMPLES / "ground_truth.json").read_text())
    for row in recs[:3]:
        assert (tmp_path / "s" / row["file"]).read_bytes() == (SAMPLES / row["file"]).read_bytes()
    held = generate_holdout(tmp_path / "h")
    assert held == json.loads((HOLDOUT / "ground_truth.json").read_text())
    assert {r["layout"] for r in held} == {"holdout"}
