"""Command line interface: serve, extract, evaluate, export, samples."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .models import FIELD_LABELS, Invoice
from .money import fmt_inr

MARK = {"pass": "ok  ", "fail": "FAIL", "warn": "warn", "skip": "skip"}


def _load(path: Path, llm: str) -> Invoice:
    from .pipeline import process

    if path.suffix.lower() == ".pdf":
        return process(data=path.read_bytes(), filename=path.name, llm=llm)  # type: ignore[arg-type]
    return process(text=path.read_text(encoding="utf-8"), filename=path.name, llm=llm)  # type: ignore[arg-type]


def _print_invoice(inv: Invoice) -> None:
    print(f"{inv.filename}  status: {inv.status.upper()}  method: {inv.method}")
    for name, label in FIELD_LABELS.items():
        f = inv.fields.get(name)
        v = f.value if f else None
        if isinstance(v, float):
            v = fmt_inr(v)
        conf = f"{f.score:.2f}" if f and f.value not in (None, "") else "  - "
        print(f"  {label:<16} {conf}  {v if v not in (None, '') else '-'}")
    print("  line items:")
    for li in inv.line_items:
        q = f"{li.quantity:g} x {fmt_inr(li.rate)}" if li.quantity is not None and li.rate else ""
        print(f"    {li.hsn:<8} {li.description[:38]:<38} {q:>20} {fmt_inr(li.amount):>14}")
    print("  tax:")
    for t in inv.tax_lines:
        rate = f"{t.rate:g}%" if t.rate is not None else "?"
        print(f"    {t.kind:<5} {rate:>6} {fmt_inr(t.amount):>14}")
    print("  checks:")
    for c in inv.checks:
        print(f"    [{MARK[c.status]}] {c.label}: {c.reason}")
    for n in inv.notes:
        print(f"  note: {n}")


def cmd_extract(args: argparse.Namespace) -> int:
    from .pdftext import PdfError
    from .store import InvoiceStore

    store = InvoiceStore()
    for name in args.files:
        path = Path(name)
        if not path.exists():
            print(f"error: {name} not found", file=sys.stderr)
            return 2
        try:
            store.add(_load(path, args.llm))
        except PdfError as exc:
            print(f"error: {name}: {exc}", file=sys.stderr)
            return 2
    invoices = store.list()
    if args.json:
        payload = [i.model_dump(mode="json", exclude={"text", "boxes"}) for i in invoices]
        json.dump(payload[0] if len(payload) == 1 else payload, sys.stdout, indent=2)
        print()
    else:
        for i, inv in enumerate(invoices):
            if i:
                print()
            _print_invoice(inv)
    return 1 if args.strict and any(i.status == "fail" for i in invoices) else 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    from .evaluate import evaluate, format_markdown, format_report

    sets = None if args.set == "all" else [args.set]
    results = evaluate(sets, llm=args.llm)
    if args.json:
        json.dump(results, sys.stdout, indent=2)
        print()
    elif args.markdown:
        print(format_markdown(results))
    else:
        print(format_report(results))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from .export import b2b_rows, summary, summary_csv, to_csv, to_xlsx
    from .store import InvoiceStore

    store = InvoiceStore()
    for name in args.files:
        store.add(_load(Path(name), args.llm))
    out = Path(args.out)
    invoices = store.list()
    if out.suffix.lower() == ".xlsx":
        out.write_bytes(to_xlsx(invoices, args.month))
    elif args.summary:
        out.write_text(summary_csv(summary(invoices, args.month)))
    else:
        from .export import in_month

        out.write_text(to_csv(b2b_rows(in_month(invoices, args.month))))
    print(f"wrote {out} ({len(invoices)} invoices)")
    return 0


def cmd_samples(args: argparse.Namespace) -> int:
    from .samples import main as samples_main

    return samples_main(args.out)


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .server import create_app

    app = create_app(demo=args.demo)
    print(f"Ledgerly on http://{args.host}:{args.port}" + ("  (demo data)" if args.demo else ""))
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ledgerly", description="Extract and validate GST invoices.")
    p.add_argument("--version", action="version", version=f"ledgerly {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    llm_help = "optional LLM fallback: auto (only when rules fall short), never, always"

    s = sub.add_parser("serve", help="start the web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8108)
    s.add_argument("--demo", action="store_true", help="load the 30 sample invoices (in memory)")
    s.set_defaults(func=cmd_serve)

    e = sub.add_parser("extract", help="extract and validate invoice PDFs or text files")
    e.add_argument("files", nargs="+")
    e.add_argument("--json", action="store_true")
    e.add_argument("--llm", choices=["auto", "never", "always"], default="auto", help=llm_help)
    e.add_argument("--strict", action="store_true", help="exit 1 if any invoice fails a check")
    e.set_defaults(func=cmd_extract)

    v = sub.add_parser("evaluate", help="field-level accuracy against the ground truth")
    v.add_argument("--set", choices=["samples", "holdout", "all"], default="all")
    v.add_argument("--llm", choices=["auto", "never", "always"], default="never", help=llm_help)
    v.add_argument("--json", action="store_true")
    v.add_argument("--markdown", action="store_true")
    v.set_defaults(func=cmd_evaluate)

    x = sub.add_parser("export", help="extract files and write a GSTR-style CSV or XLSX")
    x.add_argument("files", nargs="+")
    x.add_argument("--out", required=True, help="path ending in .csv or .xlsx")
    x.add_argument("--month", help="YYYY-MM; default all months")
    x.add_argument("--summary", action="store_true", help="CSV of the monthly summary instead")
    x.add_argument("--llm", choices=["auto", "never", "always"], default="auto", help=llm_help)
    x.set_defaults(func=cmd_export)

    g = sub.add_parser("samples", help="regenerate the synthetic invoices (needs fpdf2)")
    g.add_argument("--out", help="folder; default is the package data folder")
    g.set_defaults(func=cmd_samples)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
