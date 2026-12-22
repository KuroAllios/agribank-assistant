"""Reader-independent representation of a parsed document.

Readers (Docling, dots.ocr) produce Blocks in reading order. Structure rules fix headings,
checks add warnings, and ``markdown.render`` turns the blocks into the reviewable draft.
"""

import io
from dataclasses import dataclass, field
from typing import Literal

from PIL import Image

from app.parsing.tables import TableData

BlockKind = Literal["heading", "text", "list", "caption", "picture", "table", "code", "formula"]

# [left, top, right, bottom] as fractions of the page, top-left origin.
BBox = list[float]


@dataclass
class Picture:
    key: str  # "p1", "p2", ... referenced from Markdown as picture:<key>
    image: Image.Image
    page: int | None = None
    bbox: BBox | None = None
    caption: str = ""
    inline: bool = False  # small UI icon inside a sentence, not a figure
    origin: str = "docling"  # docling | embedded | vlm | table_fallback


@dataclass
class TableRef:
    key: str  # "t1", ... written as <!--table:t1--> before the table
    page: int | None = None
    bbox: BBox | None = None
    rows: int = 0
    cols: int = 0
    merged: bool = False


@dataclass
class Block:
    kind: BlockKind
    text: str = ""
    page: int | None = None
    bbox: BBox | None = None
    level: int = 0  # heading level (1-6)
    marker: str = ""  # list marker ("1.", "a)", "-")
    bold: bool | None = None  # whole block bold (Word formatting), None if unknown
    label: str = ""  # reader's own label (section_header, document_index, ...)
    picture: Picture | None = None
    table: TableData | None = None
    # Set by structure rules
    toc: bool = False  # part of the table of contents: dropped from the body
    inferred: bool = False  # heading level guessed, reviewer should check


@dataclass
class ParseWarning:
    code: str  # missed_picture | table_damaged | heading_inferred | ocr_failed_page | ...
    message: str
    page: int | None = None
    ref: str | None = None  # picture/table key


@dataclass
class ParseResult:
    markdown: str
    route: str  # docling | vlm
    pages: int
    pictures: list[Picture] = field(default_factory=list)
    tables: list[TableRef] = field(default_factory=list)
    warnings: list[ParseWarning] = field(default_factory=list)
    title: str = ""
    toc_entries: int = 0
    seconds: float = 0.0


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    if img.mode not in ("RGB", "RGBA", "L"):
        img = img.convert("RGBA")
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
