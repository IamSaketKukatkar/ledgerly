"""Optional LLM fallback through any OpenAI-compatible chat completions endpoint.

Only used when LEDGERLY_LLM_BASE_URL and LEDGERLY_LLM_MODEL are set. Whatever it returns is
parsed into the same data model and goes through the same validators as rule output.
Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .extract import parse_date
from .gstin import state_code_from_text
from .models import ExtractedField, LineItem, TaxLine
from .money import parse_money

ENV_BASE, ENV_KEY, ENV_MODEL = "LEDGERLY_LLM_BASE_URL", "LEDGERLY_LLM_API_KEY", "LEDGERLY_LLM_MODEL"
LLM_CONFIDENCE = 0.7
MAX_CHARS = 12_000

SYSTEM = (
    "You extract data from Indian GST tax invoices. Reply with one JSON object only, no prose. "
    "Copy values exactly as printed; use null when a value is not on the invoice. Never guess "
    "or correct numbers, even if they look wrong."
)
SCHEMA = {
    "vendor_name": "string",
    "vendor_gstin": "15-character GSTIN of the seller",
    "buyer_name": "string",
    "buyer_gstin": "GSTIN of the buyer",
    "invoice_number": "string",
    "invoice_date": "YYYY-MM-DD",
    "place_of_supply": "two-digit GST state code, e.g. 27",
    "taxable_value": "number",
    "round_off": "number",
    "total": "number",
    "line_items": [
        {
            "description": "string",
            "hsn": "HSN or SAC code",
            "quantity": "number",
            "rate": "number",
            "amount": "number",
            "gst_rate": "number (full rate, e.g. 18)",
        }
    ],
    "tax_lines": [{"kind": "CGST | SGST | IGST | CESS", "rate": "number", "amount": "number"}],
}


class LLMError(RuntimeError):
    pass


def llm_configured() -> bool:
    return bool(os.environ.get(ENV_BASE) and os.environ.get(ENV_MODEL))


@dataclass
class LLMClient:
    base_url: str
    model: str
    api_key: str = ""
    timeout: float = 60.0

    @classmethod
    def from_env(cls) -> LLMClient:
        base, model = os.environ.get(ENV_BASE, "").rstrip("/"), os.environ.get(ENV_MODEL, "")
        if not base or not model:
            raise LLMError(f"Optional LLM is not configured: set {ENV_BASE} and {ENV_MODEL}.")
        return cls(base, model, os.environ.get(ENV_KEY, ""))

    def chat(self, system: str, user: str, max_tokens: int = 1500) -> str:
        body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", json.dumps(body).encode(), headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read())
            return (data["choices"][0]["message"]["content"] or "").strip()
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"Optional LLM request failed: {exc}") from exc


def parse_json_reply(reply: str) -> dict[str, Any]:
    """Accept a bare object, a fenced code block, or an object surrounded by prose."""
    text = reply.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("Optional LLM reply contained no JSON object.")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"Optional LLM reply was not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise LLMError("Optional LLM reply was not a JSON object.")
    return data


def _num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, int | float):
        return round(float(v), 2)
    return parse_money(str(v))


def to_model(
    data: dict[str, Any],
) -> tuple[dict[str, ExtractedField], list[LineItem], list[TaxLine]]:
    """Normalise an LLM reply into fields, line items and tax lines."""
    fields: dict[str, ExtractedField] = {}

    def put(name: str, value: Any) -> None:
        if value not in (None, ""):
            fields[name] = ExtractedField(
                value=value, confidence=LLM_CONFIDENCE, source="llm", raw=str(value)
            )

    for name in ("vendor_name", "buyer_name", "invoice_number"):
        v = data.get(name)
        put(name, str(v).strip() if v else None)
    for name in ("vendor_gstin", "buyer_gstin"):
        v = data.get(name)
        put(name, re.sub(r"\s", "", str(v)).upper() if v else None)
    d = data.get("invoice_date")
    if d:
        iso, _ = parse_date(str(d))
        put("invoice_date", iso)
    pos = data.get("place_of_supply")
    put("place_of_supply", state_code_from_text(str(pos)) if pos else None)
    for name in ("taxable_value", "round_off", "total"):
        put(name, _num(data.get(name)))
    items = []
    for row in data.get("line_items") or []:
        if not isinstance(row, dict):
            continue
        items.append(
            LineItem(
                description=str(row.get("description") or "").strip(),
                hsn=re.sub(r"\D", "", str(row.get("hsn") or "")),
                quantity=_num(row.get("quantity")),
                rate=_num(row.get("rate")),
                amount=_num(row.get("amount")),
                gst_rate=_num(row.get("gst_rate")),
                confidence=LLM_CONFIDENCE,
                source="llm",
            )
        )
    taxes = []
    for row in data.get("tax_lines") or []:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("kind") or "").upper().strip()
        kind = {"UTGST": "SGST"}.get(kind, kind)
        amount = _num(row.get("amount"))
        if kind in ("CGST", "SGST", "IGST", "CESS") and amount is not None:
            taxes.append(
                TaxLine(
                    kind=kind,  # type: ignore[arg-type]
                    rate=_num(row.get("rate")),
                    amount=amount,
                    confidence=LLM_CONFIDENCE,
                    source="llm",
                )
            )
    return fields, items, taxes


def llm_extract(
    text: str, client: LLMClient | None = None
) -> tuple[dict[str, ExtractedField], list[LineItem], list[TaxLine]]:
    client = client or LLMClient.from_env()
    prompt = (
        "Return JSON with exactly these keys:\n"
        + json.dumps(SCHEMA, indent=1)
        + "\n\nInvoice text (layout preserved):\n<<<\n"
        + text[:MAX_CHARS]
        + "\n>>>"
    )
    return to_model(parse_json_reply(client.chat(SYSTEM, prompt)))
