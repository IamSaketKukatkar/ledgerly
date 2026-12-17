import json

from conftest import SAMPLES

from ledgerly.cli import build_parser, main


def sample(prefix):
    return str(next(SAMPLES.glob(f"{prefix}*.pdf")))


def test_extract_text_output(capsys):
    assert main(["extract", sample("09_bluejay"), "--llm", "never"]) == 0
    out = capsys.readouterr().out
    assert "status: FAIL" in out and "Invoice total" in out and "₹14,027.20" in out
    assert "[FAIL] Invoice total" in out


def test_extract_strict_and_json(capsys):
    assert main(["extract", sample("09_bluejay"), "--strict", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["fields"]["invoice_number"]["value"] == "BJ/1104" and "text" not in data


def test_extract_multiple_finds_duplicate(capsys):
    files = [sample("18_godavari"), sample("28_godavari")]
    assert main(["extract", *files, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[1]["duplicate_of"] == data[0]["id"]


def test_extract_text_file_and_errors(tmp_path, capsys):
    t = tmp_path / "inv.txt"
    t.write_text("Acme Traders\nInvoice No: A/1\nTotal Amount 100.00\n")
    assert main(["extract", str(t)]) == 0
    assert main(["extract", str(tmp_path / "missing.pdf")]) == 2
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"nope")
    assert main(["extract", str(bad)]) == 2
    assert "error" in capsys.readouterr().err


def test_evaluate_outputs(capsys):
    assert main(["evaluate", "--set", "samples", "--markdown"]) == 0
    md = capsys.readouterr().out
    assert md.startswith("| Field | samples (30) |") and "**all fields**" in md
    assert main(["evaluate", "--set", "holdout", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["set"] == "holdout" and data[0]["invoices"] == 6
    assert main(["evaluate"]) == 0
    assert "holdout: 6 invoices" in capsys.readouterr().out


def test_export_formats(tmp_path):
    files = [sample("01_"), sample("02_")]
    assert main(["export", *files, "--out", str(tmp_path / "x.xlsx")]) == 0
    assert (tmp_path / "x.xlsx").read_bytes()[:2] == b"PK"
    assert main(["export", *files, "--out", str(tmp_path / "b.csv"), "--month", "2026-10"]) == 0
    # header + Sahyadri at 5% and 18% (two rows) + Deccan at 18%
    assert (tmp_path / "b.csv").read_text().count("\n") == 4
    assert main(["export", *files, "--out", str(tmp_path / "s.csv"), "--summary"]) == 0
    assert (tmp_path / "s.csv").read_text().startswith("Section")


def test_serve_defaults():
    args = build_parser().parse_args(["serve"])
    assert args.port == 8108 and args.host == "127.0.0.1" and args.demo is False
    assert build_parser().parse_args(["serve", "--demo", "--port", "9000"]).demo
