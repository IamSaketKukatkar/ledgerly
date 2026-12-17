"""FastAPI app: JSON API, exports and the static single-page UI."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from .export import b2b_rows, in_month, summary, summary_csv, to_csv, to_xlsx
from .gstin import STATES
from .llm import ENV_BASE, ENV_KEY, ENV_MODEL, llm_configured
from .models import FIELD_LABELS, Invoice
from .pdftext import PdfError, render_page_png
from .pipeline import process
from .store import EditError, InvoiceStore
from .validate import CHECK_LABELS

STATIC = Path(__file__).parent / "static"
SAMPLES = Path(__file__).parent / "data" / "samples"
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_FILES = 50
_MONTH = re.compile(r"^(?:\d{4}-\d{2}|all|undated)$")


def load_demo(store: InvoiceStore) -> int:
    truth = json.loads((SAMPLES / "ground_truth.json").read_text())
    for row in truth:
        data = (SAMPLES / row["file"]).read_bytes()
        store.add(process(data=data, filename=row["file"], llm="never"), pdf=data)
    return len(truth)


def _inline_script_hashes(html: str) -> list[str]:
    out = []
    for body in re.findall(r"<script>(.*?)</script>", html, re.S):
        digest = hashlib.sha256(body.encode()).digest()
        out.append(f"'sha256-{base64.b64encode(digest).decode()}'")
    return out


class TextIn(BaseModel):
    text: str
    filename: str = ""
    llm: str = "auto"


def _detail(inv: Invoice) -> dict[str, Any]:
    d = inv.model_dump(mode="json")
    d["summary"] = inv.summary()
    d["has_file"] = inv.kind == "pdf"
    return d


def create_app(store: InvoiceStore | None = None, demo: bool = False) -> FastAPI:
    if store is None:
        store = InvoiceStore(persist=not demo)
    if demo and not len(store):
        load_demo(store)

    app = FastAPI(title="Ledgerly", version=__version__, docs_url="/api/docs", redoc_url=None)
    app.state.store = store
    app.state.demo = demo
    index_html = (STATIC / "index.html").read_text()
    csp = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; "
        f"script-src 'self' {' '.join(_inline_script_hashes(index_html))}; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'self'"
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path == "/" or request.url.path.endswith(".html"):
            resp.headers["Content-Security-Policy"] = csp
        return resp

    def get_inv(inv_id: str) -> Invoice:
        inv = store.get(inv_id)
        if inv is None:
            raise HTTPException(404, f"No invoice with id {inv_id}.")
        return inv

    def month_arg(month: str | None) -> str | None:
        if month and not _MONTH.match(month):
            raise HTTPException(400, "month must look like 2026-11, or 'all'.")
        return month

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(index_html)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "version": __version__}

    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        return {
            "version": __version__,
            "demo": demo,
            "llm_configured": llm_configured(),
            "env": {k: bool(os.environ.get(k)) for k in (ENV_BASE, ENV_KEY, ENV_MODEL)},
            "fields": FIELD_LABELS,
            "states": STATES,
            "checks": CHECK_LABELS,
        }

    @app.get("/api/invoices")
    def list_invoices() -> list[dict[str, Any]]:
        return [i.summary() for i in store.list()]

    @app.get("/api/invoices/{inv_id}")
    def get_invoice(inv_id: str) -> dict[str, Any]:
        return _detail(get_inv(inv_id))

    @app.patch("/api/invoices/{inv_id}")
    def patch_invoice(inv_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        get_inv(inv_id)
        try:
            inv = store.update(inv_id, patch)
        except EditError as exc:
            raise HTTPException(422, str(exc)) from exc
        return _detail(inv)

    @app.delete("/api/invoices/{inv_id}")
    def delete_invoice(inv_id: str) -> dict[str, Any]:
        if not store.delete(inv_id):
            raise HTTPException(404, f"No invoice with id {inv_id}.")
        return {"deleted": inv_id}

    @app.post("/api/invoices/upload")
    async def upload(files: list[UploadFile] = File(...), llm: str = "auto") -> dict[str, Any]:
        if llm not in ("auto", "never", "always"):
            raise HTTPException(400, "llm must be auto, never or always.")
        if len(files) > MAX_FILES:
            raise HTTPException(413, f"Upload at most {MAX_FILES} files at a time.")
        added, errors = [], []
        for f in files:
            data = await f.read(MAX_UPLOAD_BYTES + 1)
            name = Path(f.filename or "upload").name
            if len(data) > MAX_UPLOAD_BYTES:
                errors.append({"file": name, "error": "File is larger than 15 MB."})
                continue
            try:
                if data[:5] == b"%PDF-":
                    inv = process(data=data, filename=name, llm=llm)  # type: ignore[arg-type]
                    store.add(inv, pdf=data)
                elif name.lower().endswith((".txt", ".text")):
                    inv = process(text=data.decode("utf-8", "replace"), filename=name, llm=llm)  # type: ignore[arg-type]
                    store.add(inv)
                else:
                    errors.append({"file": name, "error": "Not a PDF or .txt file."})
                    continue
                added.append(inv.id)
            except PdfError as exc:
                errors.append({"file": name, "error": str(exc)})
        return {"added": added, "errors": errors}

    @app.post("/api/invoices/text")
    def from_text(body: TextIn) -> dict[str, Any]:
        if not body.text.strip():
            raise HTTPException(422, "Paste the invoice text first.")
        if body.llm not in ("auto", "never", "always"):
            raise HTTPException(400, "llm must be auto, never or always.")
        inv = process(text=body.text, filename=body.filename or "pasted.txt", llm=body.llm)  # type: ignore[arg-type]
        store.add(inv)
        return _detail(inv)

    @app.post("/api/invoices/{inv_id}/reextract")
    def reextract(inv_id: str, llm: str = "always") -> dict[str, Any]:
        inv = get_inv(inv_id)
        if llm == "always" and not llm_configured():
            raise HTTPException(
                409, f"Optional LLM is not configured: set {ENV_BASE} and {ENV_MODEL}."
            )
        data = store.file(inv_id)
        fresh = process(
            data=data,
            text=None if data else inv.text,
            filename=inv.filename,
            llm=llm,  # type: ignore[arg-type]
            inv_id=inv.id,
        )
        fresh.created_at = inv.created_at
        return _detail(store.replace(fresh))

    @app.post("/api/demo/reload")
    def demo_reload() -> dict[str, Any]:
        if not demo:
            raise HTTPException(409, "Only available in demo mode.")
        store.clear()
        return {"loaded": load_demo(store)}

    @app.get("/api/invoices/{inv_id}/preview.png")
    def preview(inv_id: str, page: int = 0) -> Response:
        get_inv(inv_id)
        data = store.file(inv_id)
        if data is None:
            raise HTTPException(404, "This invoice was pasted as text; there is no PDF to show.")
        try:
            png = render_page_png(data, page)
        except PdfError as exc:
            raise HTTPException(404, str(exc)) from exc
        return Response(png, media_type="image/png", headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/invoices/{inv_id}/file")
    def original(inv_id: str) -> Response:
        inv = get_inv(inv_id)
        data = store.file(inv_id)
        if data is None:
            raise HTTPException(404, "No PDF stored for this invoice.")
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", inv.filename or "invoice.pdf")
        return Response(
            data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{safe}"'},
        )

    @app.get("/api/summary")
    def get_summary(month: str | None = None) -> dict[str, Any]:
        return summary(store.list(), month_arg(month))

    def _download(body: bytes | str, media: str, name: str) -> Response:
        return Response(
            body,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @app.get("/api/export/b2b.csv")
    def export_b2b(month: str | None = None) -> Response:
        rows = b2b_rows(in_month(store.list(), month_arg(month)))
        return _download(to_csv(rows), "text/csv", f"ledgerly-b2b-{month or 'all'}.csv")

    @app.get("/api/export/summary.csv")
    def export_summary(month: str | None = None) -> Response:
        s = summary(store.list(), month_arg(month))
        return _download(summary_csv(s), "text/csv", f"ledgerly-summary-{month or 'all'}.csv")

    @app.get("/api/export/ledgerly.xlsx")
    def export_xlsx(month: str | None = None) -> Response:
        body = to_xlsx(store.list(), month_arg(month))
        return _download(
            body,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"ledgerly-{month or 'all'}.xlsx",
        )

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
