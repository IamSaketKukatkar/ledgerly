"""Data model: extracted fields with confidence, line items, tax lines and checks."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Source = Literal["rules", "llm", "user", "derived", "none"]
CheckStatus = Literal["pass", "fail", "warn", "skip"]
TaxKind = Literal["CGST", "SGST", "IGST", "CESS"]

# Scalar header and total fields, in display order, with labels.
FIELD_LABELS: dict[str, str] = {
    "vendor_name": "Vendor name",
    "vendor_gstin": "Vendor GSTIN",
    "buyer_name": "Buyer name",
    "buyer_gstin": "Buyer GSTIN",
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "place_of_supply": "Place of supply",
    "taxable_value": "Taxable value",
    "round_off": "Round off",
    "total": "Invoice total",
}
MONEY_FIELDS = {"taxable_value", "round_off", "total"}
REQUIRED_FIELDS = (
    "vendor_name",
    "vendor_gstin",
    "invoice_number",
    "invoice_date",
    "taxable_value",
    "total",
)


class ExtractedField(BaseModel):
    value: Any = None
    confidence: float = 0.0  # how the value was found
    score: float = 0.0  # confidence after validation (failed checks lower it)
    source: Source = "none"
    raw: str = ""


class LineItem(BaseModel):
    description: str = ""
    hsn: str = ""
    quantity: float | None = None
    unit: str = ""
    rate: float | None = None
    amount: float | None = None
    gst_rate: float | None = None
    confidence: float = 0.0
    source: Source = "rules"


class TaxLine(BaseModel):
    kind: TaxKind
    rate: float | None = None
    amount: float = 0.0
    confidence: float = 0.0
    source: Source = "rules"


class Check(BaseModel):
    id: str
    label: str
    status: CheckStatus
    reason: str
    fields: list[str] = Field(default_factory=list)


class Invoice(BaseModel):
    id: str
    filename: str = ""
    kind: Literal["pdf", "text"] = "pdf"
    created_at: str = ""
    method: str = "rules"
    fields: dict[str, ExtractedField] = Field(default_factory=dict)
    line_items: list[LineItem] = Field(default_factory=list)
    tax_lines: list[TaxLine] = Field(default_factory=list)
    checks: list[Check] = Field(default_factory=list)
    status: Literal["ok", "review", "fail"] = "review"
    duplicate_of: str | None = None
    text: str = ""
    pages: int = 0
    notes: list[str] = Field(default_factory=list)
    # field name -> list of [page, x0, top, x1, bottom], coordinates as fractions of the page.
    boxes: dict[str, list[list[float]]] = Field(default_factory=dict)
    edited: bool = False

    def value(self, name: str) -> Any:
        f = self.fields.get(name)
        return f.value if f else None

    def tax_total(self, kind: str) -> float:
        return round(sum(t.amount for t in self.tax_lines if t.kind == kind), 2)

    def tax_rates(self, kind: str) -> list[float]:
        return sorted({t.rate for t in self.tax_lines if t.kind == kind and t.rate is not None})

    @property
    def hsn_codes(self) -> list[str]:
        return sorted({li.hsn for li in self.line_items if li.hsn})

    def summary(self) -> dict[str, Any]:
        """Compact row for the register grid."""
        conf = [f.score for f in self.fields.values() if f.value not in (None, "")]
        return {
            "id": self.id,
            "filename": self.filename,
            "status": self.status,
            "method": self.method,
            "vendor_name": self.value("vendor_name"),
            "vendor_gstin": self.value("vendor_gstin"),
            "invoice_number": self.value("invoice_number"),
            "invoice_date": self.value("invoice_date"),
            "place_of_supply": self.value("place_of_supply"),
            "taxable_value": self.value("taxable_value"),
            "cgst": self.tax_total("CGST"),
            "sgst": self.tax_total("SGST"),
            "igst": self.tax_total("IGST"),
            "total": self.value("total"),
            "confidence": round(min(conf), 2) if conf else 0.0,
            "issues": [
                {"id": c.id, "status": c.status, "label": c.label}
                for c in self.checks
                if c.status in ("fail", "warn")
            ],
            "duplicate_of": self.duplicate_of,
            "edited": self.edited,
        }
