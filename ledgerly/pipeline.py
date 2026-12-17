"""Turn a PDF or text into a validated Invoice: rules first, optional LLM for the gaps."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Literal

from .extract import extract_rules
from .llm import LLMClient, LLMError, llm_configured, llm_extract
from .models import FIELD_LABELS, MONEY_FIELDS, REQUIRED_FIELDS, ExtractedField, Invoice
from .pdftext import find_boxes, read_pdf
from .validate import validate

LLMMode = Literal["auto", "never", "always"]
WEAK = 0.6  # rule fields below this confidence are offered to the LLM


def needs_llm(inv: Invoice) -> bool:
    """Rules missed a required field, found no line items, or are unsure of a key value."""
    for name in REQUIRED_FIELDS:
        f = inv.fields.get(name)
        if f is None or f.value in (None, "") or f.confidence < WEAK:
            return True
    return not inv.line_items


def merge_llm(inv: Invoice, fields, items, taxes, override: bool = False) -> list[str]:
    """Fill gaps from the LLM. Confident rule values win unless ``override`` is set."""
    used: list[str] = []
    for name, f in fields.items():
        cur = inv.fields.get(name)
        if cur is None or cur.value in (None, "") or cur.confidence < WEAK:
            inv.fields[name] = f
            used.append(name)
        elif cur.value != f.value:
            if override:
                inv.fields[name] = f
                used.append(name)
            inv.notes.append(f"Optional LLM read {name} as {f.value!r}; rules read {cur.value!r}.")
    if items and (not inv.line_items or override):
        inv.line_items = items
        used.append("line_items")
    if taxes and (not inv.tax_lines or override):
        inv.tax_lines = taxes
        used.append("tax_lines")
    return used


def make_id(filename: str, payload: bytes) -> str:
    return hashlib.sha1(filename.encode() + b"\0" + payload).hexdigest()[:10]


def process(
    *,
    data: bytes | None = None,
    text: str | None = None,
    filename: str = "",
    llm: LLMMode = "auto",
    client: LLMClient | None = None,
    inv_id: str | None = None,
) -> Invoice:
    """Extract and validate one invoice (duplicate detection happens in the store)."""
    words = []
    pages = 1
    kind = "text"
    if data is not None:
        pdf = read_pdf(data)
        text, words, pages, kind = pdf.text, pdf.words, pdf.pages, "pdf"
    text = text or ""
    payload = data if data is not None else text.encode()
    rules = extract_rules(text)
    inv = Invoice(
        id=inv_id or make_id(filename, payload),
        filename=filename,
        kind=kind,  # type: ignore[arg-type]
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        method="rules",
        fields=rules.fields,
        line_items=rules.line_items,
        tax_lines=rules.tax_lines,
        text=text,
        pages=pages,
        notes=list(rules.notes),
    )
    want = llm == "always" or (llm == "auto" and needs_llm(inv))
    if want and (client is not None or llm_configured()):
        try:
            used = merge_llm(inv, *llm_extract(text, client), override=False)
            if used:
                inv.method = "rules+llm"
                inv.notes.append("Optional LLM filled: " + ", ".join(used) + ".")
        except LLMError as exc:
            inv.notes.append(str(exc))
    elif want and llm == "always":
        inv.notes.append("Optional LLM requested but not configured; rules only.")
    if words:
        for name, f in inv.fields.items():
            if f.raw:
                inv.boxes[name] = find_boxes(words, f.raw, last=name in MONEY_FIELDS)
    for name in FIELD_LABELS:
        inv.fields.setdefault(name, ExtractedField())
    inv.fields = {k: inv.fields[k] for k in FIELD_LABELS}
    return validate(inv)
