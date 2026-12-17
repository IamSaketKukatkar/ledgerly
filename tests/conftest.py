from __future__ import annotations

import json
from pathlib import Path

import pytest

from ledgerly.models import ExtractedField, Invoice, LineItem, TaxLine
from ledgerly.pipeline import process

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "ledgerly" / "data" / "samples"
HOLDOUT = ROOT / "ledgerly" / "data" / "holdout"


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Every test gets its own LEDGERLY_HOME and no optional LLM configuration."""
    monkeypatch.setenv("LEDGERLY_HOME", str(tmp_path / "home"))
    for key in ("LEDGERLY_LLM_BASE_URL", "LEDGERLY_LLM_API_KEY", "LEDGERLY_LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    return tmp_path / "home"


@pytest.fixture(scope="session")
def truth() -> list[dict]:
    return json.loads((SAMPLES / "ground_truth.json").read_text())


@pytest.fixture(scope="session")
def sample_bytes():
    def load(prefix: str) -> tuple[str, bytes]:
        path = next(SAMPLES.glob(f"{prefix}*.pdf"))
        return path.name, path.read_bytes()

    return load


@pytest.fixture
def sample_invoice(sample_bytes):
    def make(prefix: str) -> Invoice:
        name, data = sample_bytes(prefix)
        return process(data=data, filename=name, llm="never")

    return make


VENDOR = "27ZZAFS4821K1Z0"  # Sahyadri Paper & Print Works (fictional)
BUYER = "27ZZTFT9034G1ZI"  # Tamarind Loop Design Studio LLP (fictional)
INTERSTATE_VENDOR = "29ZZBCD7315Q1Z1"


def make_invoice(**over) -> Invoice:
    """A clean intra-state invoice: 2 lines, 18%, CGST+SGST, total matches."""
    fields = {
        "vendor_name": "Sahyadri Paper & Print Works",
        "vendor_gstin": VENDOR,
        "buyer_name": "Tamarind Loop Design Studio LLP",
        "buyer_gstin": BUYER,
        "invoice_number": "SPW/26-27/0001",
        "invoice_date": "2026-11-02",
        "place_of_supply": "27",
        "taxable_value": 1500.0,
        "round_off": 0.0,
        "total": 1770.0,
    }
    fields.update(over.pop("fields", {}))
    items = over.pop(
        "items",
        [
            LineItem(description="Letterheads", hsn="4911", quantity=100, rate=10.0, amount=1000.0),
            LineItem(description="Envelopes", hsn="4817", quantity=50, rate=10.0, amount=500.0),
        ],
    )
    taxes = over.pop(
        "taxes",
        [TaxLine(kind="CGST", rate=9, amount=135.0), TaxLine(kind="SGST", rate=9, amount=135.0)],
    )
    return Invoice(
        id=over.pop("id", "inv1"),
        filename=over.pop("filename", "a.pdf"),
        fields={
            k: ExtractedField(value=v, confidence=0.95, source="rules") for k, v in fields.items()
        },
        line_items=items,
        tax_lines=taxes,
        **over,
    )


@pytest.fixture
def clean_invoice() -> Invoice:
    return make_invoice()
