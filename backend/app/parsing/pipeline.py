"""File -> ParseResult (draft Markdown + pictures + tables + warnings)."""

import asyncio
import logging
import shutil
import tempfile
import time
from pathlib import Path

from docling_core.types.doc import DoclingDocument

from app import overrides
from app.config import get_settings
from app.local_models import is_local
from app.parsing import (
    docling_client,
    markdown,
    office,
    pdf_checks,
    routing,
    structure,
)
from app.parsing.from_docling import to_blocks
from app.parsing.types import Block, ParseResult, ParseWarning

log = logging.getLogger(__name__)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
DOCLING_EXTS = {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm"}
SUPPORTED_EXTS = DOCLING_EXTS | IMAGE_EXTS | set(office.LEGACY)
THIN_CHARS_PER_PAGE = 50


def _renumber(blocks: list[Block], warnings: list[ParseWarning]) -> None:
    """Picture keys p1..pn in reading order."""
    mapping: dict[str, str] = {}
    n = 0
    for b in blocks:
        if b.picture is not None and not b.toc:
            n += 1
            mapping[b.picture.key] = f"p{n}"
            b.picture.key = f"p{n}"
    for w in warnings:
        if w.ref in mapping:
            w.ref = mapping[w.ref]


def finish(
    blocks: list[Block],
    pages: int,
    route: str,
    pdf_path: Path | None = None,
    warnings: list[ParseWarning] | None = None,
) -> ParseResult:
    warnings = list(warnings or [])
    entries = structure.apply(blocks)
    if len(entries) >= structure.MIN_TOC_ENTRIES:
        for e in entries:
            if not e.used:
                warnings.append(
                    ParseWarning(
                        "toc_entry_unmatched",
                        f"The table of contents lists '{e.title[:80]}' but no matching heading "
                        "was found in order. Check whether the heading exists and its level.",
                    )
                )
    for i, b in enumerate(blocks):  # unique keys before the checks add more
        if b.picture is not None:
            b.picture.key = f"p{i + 1}"
    next_key = len(blocks) + 1
    if pdf_path is not None:
        pdf_checks.check(pdf_path, blocks, warnings, next_key)
    _renumber(blocks, warnings)
    for b in blocks:
        if b.kind == "heading" and b.inferred and not b.toc:
            warnings.append(
                ParseWarning(
                    "heading_inferred",
                    f"Heading level {b.level} was guessed: {b.text[:80]}",
                    b.page,
                )
            )
    md, table_refs = markdown.render(blocks)
    return ParseResult(
        markdown=md,
        route=route,
        pages=pages,
        pictures=[b.picture for b in blocks if b.picture is not None and not b.toc],
        tables=table_refs,
        warnings=warnings,
        title=structure.document_title(blocks),
        toc_entries=sum(e.used for e in entries),
    )


def from_docling_json(doc_json: dict, pdf_path: Path | None = None) -> ParseResult:
    doc = DoclingDocument.model_validate(doc_json)
    return finish(to_blocks(doc), len(doc.pages), "docling", pdf_path)


async def _standard(src: Path, filename: str, ext: str) -> ParseResult:
    """Docling; scans (images, PDFs without a usable text layer) with Docling's OCR."""
    if ext in IMAGE_EXTS:
        route = "ocr"
    elif ext == ".pdf":
        route = await asyncio.to_thread(routing.pdf_route, src)
    else:
        route = "docling"

    if route == "docling":
        doc_json = await docling_client.convert(src, Path(filename).with_suffix(ext).name)
        result = await asyncio.to_thread(
            from_docling_json, doc_json, src if ext == ".pdf" else None
        )
        if ext != ".pdf" or len(result.markdown) >= THIN_CHARS_PER_PAGE * max(result.pages, 1):
            return result
        log.info("%s: Docling text too thin, using OCR", filename)

    doc_json = await docling_client.convert(src, filename, do_ocr=True)
    result = await asyncio.to_thread(from_docling_json, doc_json, src if ext == ".pdf" else None)
    result.route = "docling-ocr"
    return result


def vlm_options() -> dict:
    """Docling VLM pipeline settings for scans: the OCR model on the OCR server, or on the
    chat server when that runs on this PC (scans are not sent to an external chat server)."""
    s = get_settings()
    if not s.ocr_model:
        raise ValueError("Chưa chọn mô hình OCR (dots.ocr) trong Cài đặt.")
    base = overrides.api_base(s.ocr_base_url)
    if not base:
        base = overrides.api_base(s.llm_base_url)
        if s.chat_provider == "chatgpt" or not is_local(None, base):
            raise ValueError("Nhập địa chỉ máy chủ OCR trong Cài đặt.")
    return {
        "url": f"{base}/chat/completions",
        "params": {"model": s.ocr_model, "max_tokens": 24000},
        "timeout": 600,
    }


async def parse_file(path: Path, filename: str, *, scan: bool = False) -> ParseResult:
    """`scan`: read PDFs and images with Docling's VLM pipeline (dots.ocr)."""
    started = time.monotonic()
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"Unsupported document type: {ext or '(none)'}")

    with tempfile.TemporaryDirectory(prefix="parse-") as tmp:
        src = path
        if ext in office.LEGACY:
            src = await office.convert(path, office.LEGACY[ext], Path(tmp))
            ext = src.suffix.lower()
        elif path.suffix.lower() != ext:  # stored under another name: give readers the real type
            src = Path(tmp) / f"document{ext}"
            shutil.copyfile(path, src)  # not a symlink: Windows needs extra rights for those

        if scan and (ext == ".pdf" or ext in IMAGE_EXTS):
            doc_json = await docling_client.convert(src, filename, vlm=vlm_options())
            result = await asyncio.to_thread(
                from_docling_json, doc_json, src if ext == ".pdf" else None
            )
            result.route = "docling-vlm"
        else:
            result = await _standard(src, filename, ext)

    result.seconds = round(time.monotonic() - started, 1)
    return result
