import io
import json

import pytest

from ledgerly import llm as llm_mod
from ledgerly.llm import LLMClient, LLMError, llm_extract, parse_json_reply, to_model
from ledgerly.pdftext import PdfError, find_boxes, read_pdf, render_page_png
from ledgerly.pipeline import needs_llm, process

LLM_REPLY = {
    "vendor_name": "Acme Traders",
    "vendor_gstin": "27zzafs4821k1z0",
    "buyer_name": "Tamarind Loop Design Studio LLP",
    "buyer_gstin": "27ZZTFT9034G1ZI",
    "invoice_number": "AT/77",
    "invoice_date": "14/11/2026",
    "place_of_supply": "27-Maharashtra",
    "taxable_value": "1,000.00",
    "round_off": 0,
    "total": 1180,
    "line_items": [
        {
            "description": "Widget",
            "hsn": "8471",
            "quantity": 2,
            "rate": 500,
            "amount": 1000,
            "gst_rate": 18,
        }
    ],
    "tax_lines": [
        {"kind": "CGST", "rate": 9, "amount": 90},
        {"kind": "UTGST", "rate": 9, "amount": 90},
        {"kind": "VAT", "amount": 5},
    ],
}


class FakeClient:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def chat(self, system, user, max_tokens=1500):
        self.calls.append(user)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_process_sample_pdf(sample_invoice):
    inv = sample_invoice("01_sahyadri")
    assert inv.kind == "pdf" and inv.pages == 1 and inv.method == "rules"
    assert inv.value("vendor_name") == "Sahyadri Paper & Print Works"
    assert inv.status == "ok"
    assert inv.boxes["vendor_gstin"], "GSTIN should be located on the page"
    box = inv.boxes["total"][0]
    assert box[0] == 0 and 0 < box[1] < box[3] <= 1 and 0 < box[2] < box[4] <= 1


def test_all_display_fields_present_in_order(sample_invoice):
    inv = sample_invoice("02_deccan")
    assert list(inv.fields)[:3] == ["vendor_name", "vendor_gstin", "buyer_name"]
    assert len(inv.fields) == 10


def test_read_pdf_rejects_garbage():
    with pytest.raises(PdfError):
        read_pdf(b"not a pdf at all")


def test_pdf_without_text_layer_is_reported():
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.rect(10, 10, 50, 50)
    with pytest.raises(PdfError, match="no text layer"):
        read_pdf(bytes(pdf.output()))


def test_render_page_png(sample_bytes):
    _, data = sample_bytes("03_konkan")
    png = render_page_png(data, scale=0.5)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    with pytest.raises(PdfError):
        render_page_png(data, page=3)


def test_find_boxes_first_and_last():
    words = [[("Total", 0.1, 0.1, 0.2, 0.12), ("1,000.00", 0.3, 0.1, 0.4, 0.12),
              ("Grand", 0.1, 0.5, 0.2, 0.52), ("1,000.00", 0.5, 0.5, 0.6, 0.52)]]  # fmt: skip
    assert find_boxes(words, "1000.00")[0][2] == 0.1
    assert find_boxes(words, "1,000.00", last=True)[0][2] == 0.5
    assert find_boxes(words, "missing") == []


def test_parse_json_reply_variants():
    assert parse_json_reply('{"a": 1}') == {"a": 1}
    assert parse_json_reply('Here you go:\n```json\n{"a": 2}\n```') == {"a": 2}
    assert parse_json_reply('Sure! {"a": 3} hope that helps') == {"a": 3}
    with pytest.raises(LLMError):
        parse_json_reply("no json here")
    with pytest.raises(LLMError):
        parse_json_reply("{not: valid}")


def test_to_model_normalises_values():
    fields, items, taxes = to_model(LLM_REPLY)
    assert fields["vendor_gstin"].value == "27ZZAFS4821K1Z0"
    assert fields["invoice_date"].value == "2026-11-14"
    assert fields["place_of_supply"].value == "27"
    assert fields["taxable_value"].value == 1000.0
    assert all(f.source == "llm" for f in fields.values())
    assert items[0].hsn == "8471" and items[0].amount == 1000.0
    assert [t.kind for t in taxes] == ["CGST", "SGST"]  # UTGST mapped, VAT dropped


def test_llm_fills_gaps_and_output_is_validated():
    client = FakeClient(json.dumps(LLM_REPLY))
    inv = process(text="scribbled invoice with nothing readable", filename="x.txt", client=client)
    assert client.calls and "scribbled invoice" in client.calls[0]
    assert inv.method == "rules+llm"
    assert inv.value("invoice_number") == "AT/77" and inv.fields["invoice_number"].source == "llm"
    assert inv.status == "ok"
    assert {c.id for c in inv.checks if c.status == "pass"} >= {"vendor_gstin", "total", "tax_type"}


def test_llm_output_with_errors_still_fails_checks():
    bad = dict(LLM_REPLY, total=9999, vendor_gstin="27ZZAFS4821K1Z9")
    inv = process(text="?", filename="x.txt", client=FakeClient(json.dumps(bad)))
    failed = {c.id for c in inv.checks if c.status == "fail"}
    assert {"vendor_gstin", "total"} <= failed


def test_confident_rule_values_are_not_overwritten(sample_bytes):
    name, data = sample_bytes("01_sahyadri")
    reply = dict(LLM_REPLY, invoice_number="WRONG/1")
    inv = process(data=data, filename=name, llm="always", client=FakeClient(json.dumps(reply)))
    assert inv.value("invoice_number") == "SPW/26-27/0388"
    assert any("Optional LLM read invoice_number" in n for n in inv.notes)


def test_llm_not_called_when_rules_are_enough(sample_bytes):
    name, data = sample_bytes("01_sahyadri")
    client = FakeClient("{}")
    inv = process(data=data, filename=name, llm="auto", client=client)
    assert not client.calls and inv.method == "rules"


def test_llm_errors_become_notes():
    inv = process(text="?", filename="x.txt", client=FakeClient(LLMError("boom")))
    assert inv.method == "rules" and any("boom" in n for n in inv.notes)


def test_llm_always_without_config_adds_note():
    inv = process(text="?", filename="x.txt", llm="always")
    assert any("not configured" in n for n in inv.notes)


def test_needs_llm(clean_invoice):
    assert not needs_llm(clean_invoice)
    clean_invoice.fields["total"].confidence = 0.4
    assert needs_llm(clean_invoice)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_llm_client_http_is_mocked(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"] = req.full_url
        seen["auth"] = req.get_header("Authorization")
        seen["body"] = json.loads(req.data)
        body = {"choices": [{"message": {"content": json.dumps(LLM_REPLY)}}]}
        return _Resp(json.dumps(body).encode())

    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("LEDGERLY_LLM_BASE_URL", "http://llm.test/v1/")
    monkeypatch.setenv("LEDGERLY_LLM_MODEL", "some-model")
    monkeypatch.setenv("LEDGERLY_LLM_API_KEY", "sk-test")
    assert llm_mod.llm_configured()
    fields, items, taxes = llm_extract("invoice text")
    assert seen["url"] == "http://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"]["model"] == "some-model" and seen["body"]["temperature"] == 0
    assert fields["invoice_number"].value == "AT/77" and len(items) == 1 and len(taxes) == 2


def test_llm_client_network_error(monkeypatch):
    def boom(req, timeout):
        raise llm_mod.urllib.error.URLError("refused")

    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", boom)
    with pytest.raises(LLMError, match="refused"):
        LLMClient("http://x", "m").chat("s", "u")


def test_llm_client_from_env_requires_config():
    with pytest.raises(LLMError, match="not configured"):
        LLMClient.from_env()
