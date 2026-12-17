"""Ordered invoice store. Re-validates everything on change so duplicates stay correct."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from .gstin import STATES
from .models import FIELD_LABELS, MONEY_FIELDS, ExtractedField, Invoice, LineItem, TaxLine
from .money import parse_money
from .validate import validate


def home() -> Path:
    return Path(os.environ.get("LEDGERLY_HOME", ".ledgerly")).expanduser()


class EditError(ValueError):
    pass


def coerce_field(name: str, value: Any) -> Any:
    """Turn a user-typed value into the stored type, or raise EditError with a reason."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if name in MONEY_FIELDS:
        v = value if isinstance(value, int | float) else parse_money(str(value))
        if v is None:
            raise EditError(f"{FIELD_LABELS[name]}: '{value}' is not an amount.")
        return round(float(v), 2)
    s = str(value).strip()
    if name in ("vendor_gstin", "buyer_gstin"):
        return s.replace(" ", "").upper()
    if name == "invoice_date":
        from .extract import parse_date

        iso, _ = parse_date(s)
        if not iso:
            raise EditError(f"Invoice date: '{s}' is not a date (use DD/MM/YYYY).")
        return iso
    if name == "place_of_supply":
        from .gstin import state_code_from_text

        code = state_code_from_text(s)
        if code not in STATES:
            raise EditError(f"Place of supply: '{s}' is not a state or state code.")
        return code
    return s


class InvoiceStore:
    """Invoices in insertion order. With ``persist`` they are saved under LEDGERLY_HOME."""

    def __init__(self, persist: bool = False, root: Path | None = None):
        self._items: dict[str, Invoice] = {}
        self._files: dict[str, bytes] = {}
        self._lock = threading.RLock()
        self.persist = persist
        self.root = root or home()
        if persist:
            self._load()

    # ------------------------------------------------------------------ persistence
    @property
    def _db(self) -> Path:
        return self.root / "invoices.json"

    def _load(self) -> None:
        if not self._db.exists():
            return
        for row in json.loads(self._db.read_text()):
            inv = Invoice.model_validate(row)
            self._items[inv.id] = inv
            pdf = self.root / "files" / f"{inv.id}.pdf"
            if pdf.exists():
                self._files[inv.id] = pdf.read_bytes()

    def _save(self) -> None:
        if not self.persist:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self._db.with_suffix(".tmp")
        tmp.write_text(json.dumps([i.model_dump(mode="json") for i in self._items.values()]))
        tmp.replace(self._db)

    # ------------------------------------------------------------------ access
    def list(self) -> list[Invoice]:
        with self._lock:
            return list(self._items.values())

    def get(self, inv_id: str) -> Invoice | None:
        return self._items.get(inv_id)

    def file(self, inv_id: str) -> bytes | None:
        return self._files.get(inv_id)

    def __len__(self) -> int:
        return len(self._items)

    # ------------------------------------------------------------------ changes
    def revalidate(self) -> None:
        """Re-run checks in order; an invoice is a duplicate only of earlier ones."""
        with self._lock:
            earlier: list[Invoice] = []
            for inv in self._items.values():
                validate(inv, earlier)
                earlier.append(inv)

    def add(self, inv: Invoice, pdf: bytes | None = None) -> Invoice:
        with self._lock:
            base, n = inv.id, 1
            while inv.id in self._items:
                n += 1
                inv.id = f"{base}-{n}"
            self._items[inv.id] = inv
            if pdf is not None:
                self._files[inv.id] = pdf
                if self.persist:
                    (self.root / "files").mkdir(parents=True, exist_ok=True)
                    (self.root / "files" / f"{inv.id}.pdf").write_bytes(pdf)
            self.revalidate()
            self._save()
            return inv

    def replace(self, inv: Invoice) -> Invoice:
        """Swap in a re-extracted invoice at the same position (keeps duplicate order)."""
        with self._lock:
            if inv.id not in self._items:
                raise KeyError(inv.id)
            self._items[inv.id] = inv
            self.revalidate()
            self._save()
            return inv

    def delete(self, inv_id: str) -> bool:
        with self._lock:
            if self._items.pop(inv_id, None) is None:
                return False
            self._files.pop(inv_id, None)
            if self.persist:
                (self.root / "files" / f"{inv_id}.pdf").unlink(missing_ok=True)
            self.revalidate()
            self._save()
            return True

    def clear(self) -> None:
        with self._lock:
            for inv_id in list(self._items):
                self.delete(inv_id)

    def update(self, inv_id: str, patch: dict[str, Any]) -> Invoice:
        """Apply user corrections. Edited values get source 'user' and full confidence."""
        with self._lock:
            inv = self._items.get(inv_id)
            if inv is None:
                raise KeyError(inv_id)
            new_fields = {}
            for name, value in (patch.get("fields") or {}).items():
                if name not in FIELD_LABELS:
                    raise EditError(f"Unknown field '{name}'.")
                new_fields[name] = coerce_field(name, value)
            items = None
            if "line_items" in patch:
                try:
                    items = [
                        LineItem.model_validate({**row, "confidence": 1.0, "source": "user"})
                        for row in patch["line_items"]
                    ]
                except Exception as exc:
                    raise EditError(f"Line items: {exc}") from exc
            taxes = None
            if "tax_lines" in patch:
                try:
                    taxes = [
                        TaxLine.model_validate({**row, "confidence": 1.0, "source": "user"})
                        for row in patch["tax_lines"]
                    ]
                except Exception as exc:
                    raise EditError(f"Tax lines: {exc}") from exc
            for name, value in new_fields.items():
                old = inv.fields.get(name) or ExtractedField()
                if value == old.value:
                    continue
                inv.fields[name] = ExtractedField(
                    value=value, confidence=1.0, source="user", raw=old.raw
                )
                inv.edited = True
            if items is not None:
                inv.line_items, inv.edited = items, True
            if taxes is not None:
                inv.tax_lines, inv.edited = taxes, True
            self.revalidate()
            self._save()
            return inv
