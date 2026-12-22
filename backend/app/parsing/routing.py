"""Pick the reader for a PDF: Docling when it has a usable text layer, dots.ocr otherwise."""

import re
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

TEXT_PAGE_MIN_CHARS = 100
TEXT_PAGE_SHARE = 0.6
FULL_PAGE_IMAGE = 0.7
SAMPLE_PAGES = 12
# Old Vietnamese fonts (TCVN3/VNI) extract as Latin-1 symbols: "§iÒu" for "Điều".
_LEGACY = re.compile(r"[\u00a1-\u00bf]")
_LETTER = re.compile(r"[^\W\d_]")


def legacy_encoding(text: str) -> bool:
    letters = len(_LETTER.findall(text))
    return letters >= 50 and len(_LEGACY.findall(text)) / letters > 0.005


def pdf_route(path: Path) -> str:
    pdf = pdfium.PdfDocument(str(path))
    try:
        n = len(pdf)
        if n == 0:
            raise ValueError("The PDF has no pages")
        step = max(1, n // SAMPLE_PAGES)
        sample = list(range(0, n, step))[:SAMPLE_PAGES]
        texts, scanned = [], 0
        for i in sample:
            page = pdf[i]
            w, h = page.get_size()
            for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=2):
                left, bottom, right, top = obj.get_bounds()
                if (right - left) * (top - bottom) >= FULL_PAGE_IMAGE * w * h:
                    scanned += 1
                    break
            texts.append(page.get_textpage().get_text_range())
    finally:
        pdf.close()
    with_text = [t for t in texts if len("".join(t.split())) >= TEXT_PAGE_MIN_CHARS]
    if scanned / len(sample) >= 0.5 or len(with_text) / len(sample) < TEXT_PAGE_SHARE:
        return "vlm"
    return "vlm" if legacy_encoding(" ".join(with_text)) else "docling"
