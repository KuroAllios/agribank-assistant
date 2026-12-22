"""Cross-check reader output against the PDF itself (digital PDFs only).

- Missed pictures: raster images embedded in the page that no reader picture covers are
  rendered from the page and inserted at their position, with a warning.
- Damaged tables: when a table's cells hold far less text than the PDF has inside the table's
  box, the table is replaced by an image of the region and flagged for manual entry.
"""

import hashlib
from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from app.parsing.types import Block, ParseWarning, Picture

RENDER_SCALE = 2.0
MIN_W, MIN_H = 60.0, 40.0  # points
COVERED_SHARE = 0.5
DAMAGED_SHARE = 0.5
DAMAGED_MIN_CHARS = 80


def _render(page, w: float, h: float, frac: list[float]):
    left, top, right, bottom = frac
    pad = 2.0
    crop = (
        max(0.0, left * w - pad),
        max(0.0, (1 - bottom) * h - pad),
        max(0.0, w - right * w - pad),
        max(0.0, top * h - pad),
    )
    return page.render(scale=RENDER_SCALE, crop=crop).to_pil()


def _overlap_share(a: list[float], b: list[float]) -> float:
    """Share of box ``a`` covered by box ``b`` (both [l, t, r, b] fractions)."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1])
    return ix * iy / area if area > 0 else 0.0


def _merge(boxes: list[list[float]]) -> list[list[float]]:
    out: list[list[float]] = []
    for box in sorted(boxes, key=lambda b: b[1]):
        for o in out:
            if not (box[2] < o[0] or o[2] < box[0] or box[3] < o[1] or o[3] < box[1]):
                o[:] = [min(o[0], box[0]), min(o[1], box[1]), max(o[2], box[2]), max(o[3], box[3])]
                break
        else:
            out.append(list(box))
    return out


def _insert_at(blocks: list[Block], page: int, top: float, new: Block) -> None:
    after = None
    for i, b in enumerate(blocks):
        if b.page is None:
            continue
        if b.page < page or (b.page == page and b.bbox is not None and b.bbox[1] <= top):
            after = i
    blocks.insert(0 if after is None else after + 1, new)


def check(path: Path, blocks: list[Block], warnings: list[ParseWarning], next_key: int) -> int:
    """Mutates ``blocks``; returns the next free picture number."""
    pdf = pdfium.PdfDocument(str(path))
    try:
        n_pages = len(pdf)
        embedded: list[list[tuple[list[float], str]]] = []
        for i in range(n_pages):
            page = pdf[i]
            w, h = page.get_size()
            found = []
            for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=2):
                left, bottom, right, top = obj.get_bounds()
                if right - left < MIN_W or top - bottom < MIN_H:
                    continue
                try:
                    digest = hashlib.sha1(bytes(obj.get_data(decode_simple=False))).hexdigest()
                except Exception:  # noqa: BLE001 - unreadable stream: fall back to position
                    digest = f"{i}:{left:.0f}:{top:.0f}"
                frac = [left / w, (h - top) / h, right / w, (h - bottom) / h]
                found.append(([round(v, 4) for v in frac], digest))
            embedded.append(found)
        on_pages = Counter(d for found in embedded for d in {dg for _, dg in found})
        logos = {d for d, c in on_pages.items() if c >= 3 and c >= 0.3 * n_pages}

        # 1. Damaged tables
        for b in blocks:
            if b.kind != "table" or b.toc or b.table is None or not b.page or not b.bbox:
                continue
            page = pdf[b.page - 1]
            w, h = page.get_size()
            left, top, right, bottom = b.bbox
            textpage = page.get_textpage()
            region = textpage.get_text_bounded(left * w, (1 - bottom) * h, right * w, (1 - top) * h)
            region_chars = len("".join(region.split()))
            if (
                region_chars >= DAMAGED_MIN_CHARS
                and b.table.text_chars < DAMAGED_SHARE * region_chars
            ):
                key = f"p{next_key}"
                next_key += 1
                img = _render(page, w, h, b.bbox)
                b.kind, b.table = "picture", None
                b.picture = Picture(key, img, b.page, b.bbox, origin="table_fallback")
                warnings.append(
                    ParseWarning(
                        "table_damaged",
                        "Table structure could not be read; kept as an image. "
                        "Re-enter it in the table editor if its content matters for search.",
                        b.page,
                        key,
                    )
                )

        # 2. Missed pictures
        covered: dict[int, list[list[float]]] = {}
        for b in blocks:
            if b.page and b.bbox and b.kind in ("picture", "table"):
                covered.setdefault(b.page, []).append(b.bbox)
        for i, found in enumerate(embedded):
            page_no = i + 1
            missed = [
                frac
                for frac, digest in found
                if digest not in logos
                and not any(
                    _overlap_share(frac, c) >= COVERED_SHARE for c in covered.get(page_no, [])
                )
            ]
            if not missed:
                continue
            page = pdf[i]
            w, h = page.get_size()
            for frac in _merge(missed):
                key = f"p{next_key}"
                next_key += 1
                pic = Picture(key, _render(page, w, h, frac), page_no, frac, origin="embedded")
                _insert_at(
                    blocks, page_no, frac[1], Block("picture", page=page_no, bbox=frac, picture=pic)
                )
                warnings.append(
                    ParseWarning(
                        "missed_picture",
                        "Image found in the PDF but not by the layout model; inserted by position. "
                        "Check it sits next to the right step.",
                        page_no,
                        key,
                    )
                )
        return next_key
    finally:
        pdf.close()
