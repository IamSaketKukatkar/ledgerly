# Ledgerly

**Turn GST invoice PDFs into checked, GSTR-ready rows, without retyping them.**

[![CI](https://github.com/IamSaketKukatkar/ledgerly/actions/workflows/ci.yml/badge.svg)](https://github.com/IamSaketKukatkar/ledgerly/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3d4759)
![License: MIT](https://img.shields.io/badge/license-MIT-3d4759)

Ledgerly reads Indian GST tax invoices (text-based PDFs or pasted text), extracts the fields an accountant needs, and then checks them: the GSTIN check character, the place of supply against the buyer's state, CGST+SGST versus IGST, line items against the taxable value, tax against rate × value, the grand total, and duplicates. Every field carries a confidence score and every failed check says, in plain language, what is wrong. You correct anything in a spreadsheet-style review screen and export a GSTR-friendly CSV or Excel workbook with a monthly summary of input tax credit.

The rule-based extractor runs offline. An optional LLM fallback for messy invoices plugs into any OpenAI-compatible endpoint, and its output goes through exactly the same validators.

| Light | Dark |
| --- | --- |
| ![Invoice register, light theme](docs/register-light.png) | ![Invoice register, dark theme](docs/register-dark.png) |
| ![Review screen with the invoice total highlighted on the PDF, light theme](docs/review-light.png) | ![Review screen, dark theme](docs/review-dark.png) |
| ![Monthly summary, light theme](docs/summary-light.png) | ![Monthly summary, dark theme](docs/summary-dark.png) |

## The problem

Small businesses and freelancers in India receive purchase invoices from dozens of vendors, each with its own layout. To claim input tax credit (ITC) someone retypes vendor GSTIN, invoice number, date, place of supply, taxable value and the CGST/SGST/IGST split into a spreadsheet, and then reconciles it against GSTR-2B.

Typing is only half the cost. The other half is the errors nobody notices until a notice arrives:

- A GSTIN with a typo, so the credit never shows up against the supplier.
- An out-of-state vendor charging CGST + SGST instead of IGST.
- A total that does not equal taxable value plus tax.
- The same invoice recorded twice because the vendor re-sent it.

Generic OCR and "AI invoice reader" tools extract text but do not know these rules. Ledgerly is built around them: extraction is the first step, validation is the product.

## What it does

- **Extracts** vendor name, vendor GSTIN, buyer name and GSTIN, invoice number and date, place of supply, HSN/SAC codes, line items (description, quantity, rate, amount, GST rate), taxable value, CGST/SGST/IGST rates and amounts, round off and total.
- **Validates** with 13 checks, each returning pass, warn, fail or skip with a reason a non-accountant can act on:

  | Check | Rule |
  | --- | --- |
  | Vendor / buyer GSTIN | 15 characters, state code, PAN shape, `Z`, and the mod-36 check character. |
  | Place of supply | A valid state code that matches the buyer's GSTIN state (warns otherwise, e.g. hotel stays). |
  | CGST+SGST vs IGST | Vendor state = place of supply → CGST + SGST; otherwise IGST only. |
  | Qty × rate | Each line's quantity × rate equals its amount. |
  | Lines = taxable value | Line amounts add up to the printed taxable value (±₹1). |
  | Tax = rate × value | Each tax line equals its rate × taxable value for that slab (±₹1), and CGST equals SGST. Mixed-rate invoices without per-line rates are solved by assigning lines to slabs. |
  | GST rate slab | Rates are standard GST slabs. |
  | HSN/SAC codes | 4, 6 or 8 digits; SAC (starting 99) has 6. |
  | Invoice total | Taxable + tax + round off = total. |
  | Duplicate | Same vendor GSTIN and invoice number as an earlier invoice (fail), or same vendor, date and total (warn). |
  | Required fields, invoice date | Nothing essential missing; date is valid and not in the future. |

- **Scores confidence** per field: how it was found (labelled match 0.95, column heuristic 0.85 to 0.9, positional guess 0.4 to 0.65, derived 0.55 to 0.8), discounted by any failing (× 0.5) or warning (× 0.85) check that involves the field.
- **Shows the evidence**: the review screen renders the PDF page and highlights where each value was read when you hover or focus its row.
- **Lets you correct** any field, line item or tax line; edits are marked as yours, at full confidence, and every check re-runs (duplicates included).
- **Exports** a GSTR-2 style B2B CSV (one row per invoice per tax rate), an Excel workbook (B2B, by vendor, by rate, ITC, failed checks) with Indian number formatting, and a monthly summary CSV.
- **Summarises each month**: totals by vendor and by GST rate, ITC eligible, and ITC held back with the reason (failed checks, duplicates, tax of another state).

## Accuracy

`python -m ledgerly evaluate` runs the extractor over two synthetic sets with ground truth and scores 14 fields per invoice. Numbers below are copied from that command's output, rules only (no LLM).

| Field | Samples (30 invoices, 5 layouts) | Held-out (6 invoices, unseen layout) |
| --- | ---: | ---: |
| vendor_name | 100.0% (30/30) | 100.0% (6/6) |
| vendor_gstin | 100.0% (30/30) | 100.0% (6/6) |
| buyer_name | 100.0% (30/30) | 0.0% (0/6) |
| buyer_gstin | 100.0% (30/30) | 100.0% (6/6) |
| invoice_number | 100.0% (30/30) | 100.0% (6/6) |
| invoice_date | 100.0% (30/30) | 100.0% (6/6) |
| place_of_supply | 100.0% (30/30) | 100.0% (6/6) |
| hsn_codes | 100.0% (30/30) | 100.0% (6/6) |
| line_items (every row exact) | 100.0% (30/30) | 0.0% (0/6) |
| taxable_value | 100.0% (30/30) | 100.0% (6/6) |
| cgst (amount and rates) | 100.0% (30/30) | 100.0% (6/6) |
| sgst (amount and rates) | 100.0% (30/30) | 100.0% (6/6) |
| igst (amount and rates) | 100.0% (30/30) | 100.0% (6/6) |
| total | 100.0% (30/30) | 100.0% (6/6) |
| **all fields** | **100.0%** (420/420) | **85.7%** (72/84) |

Check detection, counting a raised `fail` or `warn` against the issues deliberately planted in each invoice:

| | Samples | Held-out |
| --- | ---: | ---: |
| Planted issues caught | 8 of 8 | 1 of 1 |
| False alarms | 0 (0 of 22 clean invoices) | 1 (1 of 5 clean invoices) |

**How to read this honestly.** The 30 sample invoices are the development set: I wrote the rules while looking at them, so 100% there shows the rules are consistent, not that they generalise. The held-out set uses a sixth layout written after the rules were frozen and was scored once, without tuning. It exposed three real gaps, left unfixed so the number stays meaningful:

- The buyer is introduced as "Purchaser", a label the rules do not know, so the buyer name is missed (its GSTIN is still found and assigned correctly).
- Lines carry a discount column, so quantity × rate no longer equals the amount; rows are read, but quantity and rate are left empty on discounted lines, which fails the strict "every row exact" comparison.
- On one invoice the "Disc %" column was read as the line's GST rate, which led to a false `Tax = rate × value` failure.
- Place of supply scored 6/6, but only because the fallback (buyer GSTIN state) happened to be right: the "State of Supply" label was not recognised.

These are the cases the optional LLM fallback is meant for. Its accuracy has **not** been measured here; run `python -m ledgerly evaluate --llm auto` with an endpoint configured to measure your own.

Extraction speed on this machine: about 0.3 s for the 30 sample PDFs, including validation.

## Sample data

`ledgerly/data/samples/` holds 30 fictional invoices from 13 invented vendors (a Pune print shop, a Bengaluru hosting company, a Kochi spice pantry and so on) billed to one invented design studio in Pune, across October to December 2026, plus `ground_truth.json`. They use five layouts: a classic tax invoice, a two-column "Billed By / Billed To" invoice, a services invoice with SAC codes, a Tally-style invoice with an HSN-wise tax summary, and a compact bill with abbreviated labels ("Inv No", "Dt", "GST No", "R/Off").

Eight invoices contain one deliberate problem each: a bad vendor GSTIN check character, a buyer GSTIN with a missing character, a wrong grand total, a taxable value that does not match the lines, a wrong CGST amount, an inter-state vendor charging CGST + SGST, a hotel invoice with place of supply in another state, and a re-sent duplicate.

All company names are invented. Every GSTIN is built from a made-up PAN starting with `ZZ` and carries a correct check character, so it passes validation without pointing at a real registration. `python -m ledgerly samples` regenerates the PDFs deterministically (byte-identical) with `fpdf2`.

## Architecture

```mermaid
flowchart LR
    PDF[Invoice PDF] --> T[pdfplumber<br/>layout text + word boxes]
    TXT[Pasted text] --> R
    T --> R[Rule extractor<br/>labels, column positions,<br/>qty x rate = amount]
    R -->|missing or weak fields| L[Optional LLM<br/>OpenAI-compatible]
    L --> M[Merge<br/>confident rules win]
    R --> M
    M --> V[13 validators<br/>+ confidence scoring]
    V --> S[(Invoice store<br/>ordered, re-validated)]
    S --> API[FastAPI]
    API --> UI[Web UI<br/>register, review, summary]
    API --> X[CSV / XLSX export]
    S --> CLI[CLI: extract, evaluate, export]
```

| Module | Responsibility |
| --- | --- |
| `ledgerly/gstin.py` | GSTIN structure, mod-36 check character, state codes and names. |
| `ledgerly/pdftext.py` | Layout-preserving text, word boxes for highlighting, page rendering for the preview. |
| `ledgerly/extract.py` | Rule-based extraction: parties and GSTIN roles by section and column, header fields, line items, tax lines (labelled, HSN summary, or inferred). |
| `ledgerly/llm.py` | Optional OpenAI-compatible client (standard library only) and reply normalisation. |
| `ledgerly/pipeline.py` | Rules, optional LLM merge, highlight boxes, validation. |
| `ledgerly/validate.py` | The checks, per-slab taxable values and field scores. |
| `ledgerly/store.py` | Ordered store with optional JSON persistence; re-validates on every change so duplicates stay correct. |
| `ledgerly/export.py` | GSTR-style B2B rows, monthly summary, ITC eligibility, CSV and XLSX. |
| `ledgerly/evaluate.py` | Field-level accuracy and check precision/recall against ground truth. |
| `ledgerly/samples.py` | Synthetic invoice generator. |
| `ledgerly/server.py`, `ledgerly/static/` | JSON API and the dependency-free UI. |

## Design decisions

- **Validation is the product.** Extraction errors and invoice errors look the same from the outside: a total that does not add up is either misread or wrong on paper. Either way a person should look, so both lower the field's score and surface as a reason.
- **Arithmetic disambiguates columns.** Numbers in a row are matched by `quantity × rate = amount`, which is why a 4-digit quantity next to a 4-digit HSN code is read correctly.
- **The LLM is a fallback, not a judge.** It is called only when the rules miss a required field, are unsure of one, or find no line items. Confident rule values are never overwritten, disagreements are recorded as notes, and LLM output passes through the same validators.
- **Duplicates depend on order.** The store re-runs every check in insertion order after each change, so deleting the original clears the copy's duplicate flag.
- **No frontend build step.** Plain HTML, CSS and JavaScript; system fonts; a strict Content Security Policy with the inline theme script allowed by hash; light and dark themes from one set of custom properties with a Light / Dark / System toggle; WCAG AA contrast; keyboard shortcuts for every main action.

## Quick start

```bash
git clone https://github.com/IamSaketKukatkar/ledgerly.git
cd ledgerly
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m ledgerly serve --port 8108 --demo     # http://127.0.0.1:8108
```

Full instructions, including Windows, the optional LLM and troubleshooting, are in **[SETUP.md](SETUP.md)**.

### CLI

```bash
python -m ledgerly extract invoice.pdf               # fields, line items, tax, checks
python -m ledgerly extract *.pdf --json --strict     # JSON; exit 1 if any invoice fails
python -m ledgerly evaluate                          # accuracy on samples and held-out sets
python -m ledgerly export *.pdf --out nov.xlsx --month 2026-11
python -m ledgerly samples                           # regenerate the synthetic invoices
```

## Limitations

- **Text-based PDFs only.** Scanned or photographed invoices have no text layer and are rejected with a message; run OCR first.
- **Layouts outside the samples will miss fields.** The held-out results above show the kind of misses to expect (unknown labels, discount columns). Corrections in the UI and the optional LLM are the intended remedies.
- **The rules are tuned on synthetic data** produced by the same author. Real invoices are messier (multi-page tables, wrapped descriptions, stamps over text); there is no real-invoice benchmark here.
- **One invoice per file**, first page preview only; multi-page tables are read as text but not highlighted beyond page one.
- **Descriptions that wrap onto a second line** are read as one row with the first line's text.
- **ITC eligibility is a simplified estimate** (checks pass, not a duplicate, buyer GSTIN present, tax charged for your state). It ignores blocked credits under section 17(5), reverse charge, time limits and GSTR-2B matching. It is not tax advice.
- **Tolerances are ±₹1** per tax line and for line sums, which can hide small genuine errors.
- **GSTINs are checked for structure and check character only**, never against the GST portal.
- The store is a JSON file, fine for a few thousand invoices on one machine, not for concurrent users.

## Project layout

```
ledgerly/           package (extraction, validation, API, static UI, sample data)
  data/samples/     30 synthetic invoices + ground_truth.json
  data/holdout/     6 held-out invoices + ground_truth.json
tests/              pytest suite, runs offline (HTTP is mocked)
docs/               screenshots
```

## License

[MIT](LICENSE)
