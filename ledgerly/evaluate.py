"""Field-level accuracy and check detection against the synthetic ground truth."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from .models import Invoice
from .pipeline import LLMMode, process
from .store import InvoiceStore

DATA = Path(__file__).parent / "data"
SETS = {"samples": DATA / "samples", "holdout": DATA / "holdout"}

SCORED_FIELDS = [
    "vendor_name",
    "vendor_gstin",
    "buyer_name",
    "buyer_gstin",
    "invoice_number",
    "invoice_date",
    "place_of_supply",
    "hsn_codes",
    "line_items",
    "taxable_value",
    "cgst",
    "sgst",
    "igst",
    "total",
]


def _name(s: Any) -> str:
    return re.sub(r"[^a-z0-9&]+", " ", str(s or "").lower()).strip()


def _money_eq(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 0.005


def _items_eq(pred: Invoice, truth: list[dict[str, Any]]) -> bool:
    if len(pred.line_items) != len(truth):
        return False
    for p, t in zip(pred.line_items, truth, strict=True):
        if p.hsn != t["hsn"] or not _money_eq(p.amount, t["amount"]):
            return False
        if t.get("quantity") is not None and not _money_eq(p.quantity, t["quantity"]):
            return False
        if t.get("rate") is not None and not _money_eq(p.rate, t["rate"]):
            return False
    return True


def field_correct(name: str, pred: Invoice, truth: dict[str, Any]) -> bool:
    if name in ("vendor_name", "buyer_name"):
        return _name(pred.value(name)) == _name(truth[name])
    if name in ("taxable_value", "total"):
        return _money_eq(pred.value(name), truth[name])
    if name in ("cgst", "sgst", "igst"):
        kind = name.upper()
        return (
            _money_eq(pred.tax_total(kind), truth[f"{name}_amount"])
            and pred.tax_rates(kind) == truth[f"{name}_rates"]
        )
    if name == "hsn_codes":
        return pred.hsn_codes == truth["hsn_codes"]
    if name == "line_items":
        return _items_eq(pred, truth["line_items"])
    return (pred.value(name) or None) == (truth[name] or None)


def run_set(folder: Path, llm: LLMMode = "never") -> dict[str, Any]:
    truth = json.loads((folder / "ground_truth.json").read_text())
    store = InvoiceStore()
    started = time.perf_counter()
    for t in truth:
        data = (folder / t["file"]).read_bytes()
        store.add(process(data=data, filename=t["file"], llm=llm), pdf=data)
    elapsed = time.perf_counter() - started
    by_file = {inv.filename: inv for inv in store.list()}

    per_field = {f: 0 for f in SCORED_FIELDS}
    rows = []
    tp = fp = fn = 0
    clean_alarms = 0
    clean = 0
    for t in truth:
        inv = by_file[t["file"]]
        wrong = [f for f in SCORED_FIELDS if not field_correct(f, inv, t)]
        for f in SCORED_FIELDS:
            per_field[f] += f not in wrong
        raised = {c.id for c in inv.checks if c.status in ("fail", "warn")}
        expected = set(t["expected_issues"])
        tp += len(raised & expected)
        fp += len(raised - expected)
        fn += len(expected - raised)
        if not expected:
            clean += 1
            clean_alarms += bool(raised)
        rows.append(
            {
                "file": t["file"],
                "layout": t["layout"],
                "wrong_fields": wrong,
                "expected_issues": sorted(expected),
                "raised_issues": sorted(raised),
                "method": inv.method,
            }
        )
    n = len(truth)
    total_fields = n * len(SCORED_FIELDS)
    correct = sum(per_field.values())
    return {
        "set": folder.name,
        "invoices": n,
        "llm": llm,
        "seconds": round(elapsed, 2),
        "field_accuracy": {f: per_field[f] / n for f in SCORED_FIELDS},
        "field_correct": per_field,
        "overall_field_accuracy": correct / total_fields,
        "fields_scored": total_fields,
        "fields_correct": correct,
        "invoices_all_correct": sum(not r["wrong_fields"] for r in rows),
        "checks": {
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn,
            "precision": tp / (tp + fp) if tp + fp else 1.0,
            "recall": tp / (tp + fn) if tp + fn else 1.0,
            "clean_invoices": clean,
            "clean_with_false_alarm": clean_alarms,
        },
        "rows": rows,
    }


def evaluate(sets: list[str] | None = None, llm: LLMMode = "never") -> list[dict[str, Any]]:
    return [run_set(SETS[s], llm) for s in (sets or list(SETS))]


def format_report(results: list[dict[str, Any]]) -> str:
    out = []
    for r in results:
        out.append(f"{r['set']}: {r['invoices']} invoices, LLM {r['llm']}, {r['seconds']:.2f} s\n")
        out.append(f"  {'field':<16} {'accuracy':>9}")
        for f, acc in r["field_accuracy"].items():
            out.append(f"  {f:<16} {acc * 100:8.1f}%  ({r['field_correct'][f]}/{r['invoices']})")
        out.append(
            f"  {'overall':<16} {r['overall_field_accuracy'] * 100:8.1f}%  "
            f"({r['fields_correct']}/{r['fields_scored']} fields)"
        )
        out.append(
            f"  invoices with every field right: {r['invoices_all_correct']}/{r['invoices']}"
        )
        c = r["checks"]
        out.append(
            f"  checks: precision {c['precision'] * 100:.1f}%  recall {c['recall'] * 100:.1f}%  "
            f"(TP {c['true_positives']}, FP {c['false_positives']}, FN {c['false_negatives']}); "
            "clean invoices with a false alarm: "
            f"{c['clean_with_false_alarm']}/{c['clean_invoices']}"
        )
        misses = [row for row in r["rows"] if row["wrong_fields"]]
        for row in misses:
            out.append(f"    miss {row['file']}: {', '.join(row['wrong_fields'])}")
        for row in r["rows"]:
            extra = set(row["raised_issues"]) - set(row["expected_issues"])
            missing = set(row["expected_issues"]) - set(row["raised_issues"])
            if extra or missing:
                out.append(
                    f"    checks {row['file']}: unexpected {sorted(extra)} missed {sorted(missing)}"
                )
        out.append("")
    return "\n".join(out)


def format_markdown(results: list[dict[str, Any]]) -> str:
    heads = " | ".join(f"{r['set']} ({r['invoices']})" for r in results)
    lines = [f"| Field | {heads} |", "| --- |" + " ---: |" * len(results)]
    for f in SCORED_FIELDS:
        cells = " | ".join(
            f"{r['field_accuracy'][f] * 100:.1f}% ({r['field_correct'][f]}/{r['invoices']})"
            for r in results
        )
        lines.append(f"| {f} | {cells} |")
    cells = " | ".join(
        f"**{r['overall_field_accuracy'] * 100:.1f}%** ({r['fields_correct']}/{r['fields_scored']})"
        for r in results
    )
    lines.append(f"| **all fields** | {cells} |")
    return "\n".join(lines)
