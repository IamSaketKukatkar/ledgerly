"""Read text-based PDFs with their layout, and locate values on the page for the preview."""

from __future__ import annotations

import io
from dataclasses import dataclass, field


class PdfError(ValueError):
    """The file could not be read as a text-based PDF."""


@dataclass
class PdfText:
    text: str
    pages: int
    # Per page: list of (text, x0, top, x1, bottom) with coordinates as fractions of the page.
    words: list[list[tuple[str, float, float, float, float]]] = field(default_factory=list)


def read_pdf(data: bytes) -> PdfText:
    """Extract layout-preserving text. Columns stay separated by runs of spaces."""
    import pdfplumber

    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:  # pdfminer raises several unrelated types
        raise PdfError(f"Could not open the PDF: {exc}") from exc
    pages_text: list[str] = []
    words: list[list[tuple[str, float, float, float, float]]] = []
    with pdf:
        for page in pdf.pages:
            w, h = float(page.width), float(page.height)
            pages_text.append(page.extract_text(layout=True) or "")
            words.append(
                [
                    (wd["text"], wd["x0"] / w, wd["top"] / h, wd["x1"] / w, wd["bottom"] / h)
                    for wd in page.extract_words()
                ]
            )
        n = len(pdf.pages)
    text = "\n".join(pages_text)
    if not text.strip():
        raise PdfError(
            "The PDF has no text layer. It is probably a scan or a photo; run OCR first."
        )
    return PdfText(text=text, pages=n, words=words)


def render_page_png(data: bytes, page: int = 0, scale: float = 2.0) -> bytes:
    """Rasterise one page to PNG for the preview pane."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(data)
    try:
        if page >= len(doc):
            raise PdfError(f"Page {page + 1} does not exist.")
        image = doc[page].render(scale=scale).to_pil()
    finally:
        doc.close()
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _norm(s: str) -> str:
    return s.replace(",", "").strip(":;()").upper()


def find_boxes(
    words: list[list[tuple[str, float, float, float, float]]], raw: str, last: bool = False
) -> list[list[float]]:
    """Find where the raw value's words appear in sequence and return that box.

    ``last`` picks the final occurrence, which suits totals printed below a table that
    may repeat the same figure.
    """
    tokens = [_norm(t) for t in raw.split() if _norm(t)]
    if not tokens:
        return []
    hits: list[list[float]] = []
    for p, page_words in enumerate(words):
        normed = [_norm(w[0]) for w in page_words]
        for i in range(len(page_words) - len(tokens) + 1):
            if all(normed[i + j] == tokens[j] for j in range(len(tokens))):
                span = page_words[i : i + len(tokens)]
                hits.append(
                    [
                        float(p),
                        min(s[1] for s in span),
                        min(s[2] for s in span),
                        max(s[3] for s in span),
                        max(s[4] for s in span),
                    ]
                )
                if not last:
                    return hits
    return hits[-1:]
