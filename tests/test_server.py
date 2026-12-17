import io
import json

import pytest
from conftest import SAMPLES
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from ledgerly import server as server_mod
from ledgerly.server import create_app
from ledgerly.store import InvoiceStore


@pytest.fixture(scope="module")
def demo_client():
    return TestClient(create_app(InvoiceStore(), demo=True))


@pytest.fixture
def client():
    return TestClient(create_app(InvoiceStore()))


def by_file(client, prefix):
    return next(i for i in client.get("/api/invoices").json() if i["filename"].startswith(prefix))


def test_index_has_csp_with_inline_script_hash(demo_client):
    r = demo_client.get("/")
    assert r.status_code == 200 and "Ledgerly" in r.text
    csp = r.headers["content-security-policy"]
    assert "'sha256-" in csp and "'unsafe-inline'" not in csp
    assert r.headers["x-content-type-options"] == "nosniff"
    for asset in ("/static/app.js", "/static/app.css", "/static/favicon.svg"):
        assert demo_client.get(asset).status_code == 200


def test_no_external_fonts_or_scripts(demo_client):
    html = demo_client.get("/").text + demo_client.get("/static/app.css").text
    assert "http://" not in html and "https://" not in html


def test_meta(demo_client):
    m = demo_client.get("/api/meta").json()
    assert m["demo"] is True and m["llm_configured"] is False
    assert m["fields"]["vendor_gstin"] == "Vendor GSTIN"
    assert m["states"]["27"] == "Maharashtra"


def test_demo_loads_thirty_with_expected_statuses(demo_client):
    rows = demo_client.get("/api/invoices").json()
    assert len(rows) == 30
    counts = {s: sum(r["status"] == s for r in rows) for s in ("ok", "review", "fail")}
    assert counts == {"ok": 22, "review": 1, "fail": 7}
    dup = next(r for r in rows if r["filename"].endswith("_resent.pdf"))
    assert dup["duplicate_of"] and dup["issues"][0]["id"] == "duplicate"


def test_invoice_detail_preview_and_file(demo_client):
    row = by_file(demo_client, "09_bluejay")
    d = demo_client.get(f"/api/invoices/{row['id']}").json()
    assert d["has_file"] and d["summary"]["id"] == row["id"]
    assert any(c["id"] == "total" and c["status"] == "fail" for c in d["checks"])
    png = demo_client.get(f"/api/invoices/{row['id']}/preview.png")
    assert png.headers["content-type"] == "image/png" and png.content[:4] == b"\x89PNG"
    pdf = demo_client.get(f"/api/invoices/{row['id']}/file")
    assert pdf.content[:5] == b"%PDF-" and "inline" in pdf.headers["content-disposition"]
    assert demo_client.get("/api/invoices/nope").status_code == 404


def test_summary_and_exports(demo_client):
    s = demo_client.get("/api/summary?month=2026-11").json()
    assert s["invoices"] == 14 and s["months"] == ["2026-12", "2026-11", "2026-10"]
    assert demo_client.get("/api/summary?month=../etc").status_code == 400
    csv_r = demo_client.get("/api/export/b2b.csv?month=2026-10")
    assert csv_r.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv_r.headers["content-disposition"]
    assert csv_r.text.startswith("GSTIN of Supplier")
    assert demo_client.get("/api/export/summary.csv").text.startswith("Section")
    x = demo_client.get("/api/export/ledgerly.xlsx?month=all")
    assert load_workbook(io.BytesIO(x.content)).sheetnames[0] == "B2B"


def test_patch_fixes_a_failed_invoice(client):
    data = (SAMPLES / next(p.name for p in SAMPLES.glob("09_bluejay*.pdf"))).read_bytes()
    r = client.post("/api/invoices/upload", files=[("files", ("bj.pdf", data, "application/pdf"))])
    [inv_id] = r.json()["added"]
    assert client.get(f"/api/invoices/{inv_id}").json()["status"] == "fail"
    fixed = client.patch(f"/api/invoices/{inv_id}", json={"fields": {"total": "13,027.20"}}).json()
    assert fixed["status"] == "ok" and fixed["fields"]["total"]["source"] == "user"
    bad = client.patch(f"/api/invoices/{inv_id}", json={"fields": {"total": "lots"}})
    assert bad.status_code == 422 and "not an amount" in bad.json()["detail"]
    assert client.patch("/api/invoices/missing", json={}).status_code == 404


def test_upload_mixed_files(client):
    pdf = (SAMPLES / next(p.name for p in SAMPLES.glob("01_*.pdf"))).read_bytes()
    files = [
        ("files", ("a.pdf", pdf, "application/pdf")),
        ("files", ("notes.docx", b"PK\x03\x04", "application/octet-stream")),
        ("files", ("broken.pdf", b"%PDF-1.4 garbage", "application/pdf")),
        (
            "files",
            ("inv.txt", b"Acme Traders\nInvoice No: A/1\nTotal Amount 100.00\n", "text/plain"),
        ),
    ]
    r = client.post("/api/invoices/upload", files=files).json()
    assert len(r["added"]) == 2
    assert {e["file"] for e in r["errors"]} == {"notes.docx", "broken.pdf"}
    assert client.post("/api/invoices/upload?llm=maybe", files=files[:1]).status_code == 400


def test_upload_size_limit(client, monkeypatch):
    monkeypatch.setattr(server_mod, "MAX_UPLOAD_BYTES", 10)
    r = client.post(
        "/api/invoices/upload",
        files=[("files", ("a.pdf", b"%PDF-" + b"x" * 50, "application/pdf"))],
    )
    assert "larger than" in r.json()["errors"][0]["error"]


def test_text_endpoint_and_text_preview(client):
    r = client.post("/api/invoices/text", json={"text": "Acme Traders\nInvoice No: A/1\n"})
    d = r.json()
    assert d["kind"] == "text" and d["has_file"] is False and d["filename"] == "pasted.txt"
    assert client.get(f"/api/invoices/{d['id']}/preview.png").status_code == 404
    assert client.post("/api/invoices/text", json={"text": "  "}).status_code == 422


def test_delete(client):
    d = client.post("/api/invoices/text", json={"text": "Acme\nInvoice No: Z/9\n"}).json()
    assert client.delete(f"/api/invoices/{d['id']}").json() == {"deleted": d["id"]}
    assert client.delete(f"/api/invoices/{d['id']}").status_code == 404


def test_reextract_requires_llm_config(client):
    d = client.post("/api/invoices/text", json={"text": "Acme\nInvoice No: Z/9\n"}).json()
    r = client.post(f"/api/invoices/{d['id']}/reextract")
    assert r.status_code == 409 and "not configured" in r.json()["detail"]
    r = client.post(f"/api/invoices/{d['id']}/reextract?llm=never")
    assert r.status_code == 200 and r.json()["id"] == d["id"]


def test_reextract_with_mocked_llm(client, monkeypatch):
    reply = {"vendor_name": "Acme Traders", "invoice_number": "Z/9", "total": 118}
    monkeypatch.setenv("LEDGERLY_LLM_BASE_URL", "http://llm.test/v1")
    monkeypatch.setenv("LEDGERLY_LLM_MODEL", "m")
    monkeypatch.setattr(
        "ledgerly.llm.LLMClient.chat", lambda self, s, u, max_tokens=1500: json.dumps(reply)
    )
    d = client.post(
        "/api/invoices/text", json={"text": "Acme\nInvoice No: Z/9\n", "llm": "never"}
    ).json()
    r = client.post(f"/api/invoices/{d['id']}/reextract").json()
    assert r["method"] == "rules+llm" and r["fields"]["total"]["value"] == 118


def test_demo_reload_only_in_demo(client):
    assert client.post("/api/demo/reload").status_code == 409
    demo = TestClient(create_app(InvoiceStore(), demo=True))
    assert demo.post("/api/demo/reload").json() == {"loaded": 30}


def test_persistent_store_by_default(isolated_env):
    c = TestClient(create_app())
    c.post("/api/invoices/text", json={"text": "Acme\nInvoice No: Q/1\n"})
    assert (isolated_env / "invoices.json").exists()
    assert len(TestClient(create_app()).get("/api/invoices").json()) == 1
