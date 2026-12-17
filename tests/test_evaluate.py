import json

from conftest import HOLDOUT, SAMPLES

from ledgerly.evaluate import SCORED_FIELDS, field_correct, format_report, run_set
from ledgerly.pipeline import process


def test_samples_set_scores_and_check_detection():
    r = run_set(SAMPLES)
    assert r["invoices"] == 30 and r["fields_scored"] == 30 * len(SCORED_FIELDS)
    # Regression guard for the numbers quoted in the README.
    assert r["overall_field_accuracy"] == 1.0
    c = r["checks"]
    assert (c["true_positives"], c["false_positives"], c["false_negatives"]) == (8, 0, 0)
    assert c["clean_with_false_alarm"] == 0 and c["clean_invoices"] == 22


def test_holdout_set_scores_are_reported_not_tuned():
    r = run_set(HOLDOUT)
    assert r["invoices"] == 6
    assert r["fields_correct"] == 72 and r["fields_scored"] == 84
    assert r["field_accuracy"]["buyer_name"] == 0.0
    assert r["field_accuracy"]["line_items"] == 0.0
    assert r["checks"]["true_positives"] == 1 and r["checks"]["false_positives"] == 1


def test_field_correct_rules():
    truth = json.loads((SAMPLES / "ground_truth.json").read_text())[0]
    inv = process(data=(SAMPLES / truth["file"]).read_bytes(), filename=truth["file"], llm="never")
    assert all(field_correct(f, inv, truth) for f in SCORED_FIELDS)
    inv.fields["vendor_name"].value = "sahyadri paper  &  print works."
    assert field_correct("vendor_name", inv, truth)  # case and punctuation insensitive
    inv.fields["total"].value += 0.01
    assert not field_correct("total", inv, truth)
    inv.line_items.pop()
    assert not field_correct("line_items", inv, truth)


def test_format_report_lists_misses():
    text = format_report([run_set(HOLDOUT)])
    assert "miss h01_" in text and "overall" in text
