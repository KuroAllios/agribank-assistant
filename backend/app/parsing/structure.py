"""Rebuild the heading hierarchy and drop the table of contents.

Readers are unreliable on structure: Docling marks every PDF heading as level 1, and Word files
written without heading styles have no headings at all (just bold paragraphs). Corporate
documents usually carry the truth twice: in their section numbering and in their table of
contents (MỤC LỤC). So:

1. Find the TOC (a Docling ``document_index`` table, or lines "Title<dots|tab>page" after a
   "MỤC LỤC" line), parse its entries, and mark those blocks ``toc`` (dropped from the body).
2. With a TOC: body blocks that match an entry, in order, become headings; levels come from
   the numbering ("2.6.1" -> 3, "I."/"A." -> 1 with numbers one deeper). Reader headings that
   match nothing are kept but flagged.
3. Without a TOC: reader headings plus short, fully bold standalone paragraphs become headings,
   levels from numbering where present, otherwise guessed and flagged for review.
"""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.parsing.types import Block

TOC_TITLES = {"mục lục", "muc luc", "table of contents", "contents", "nội dung"}
_LEADER_ENTRY = re.compile(r"(.+?)\s*(?:[.…·_]{3,}\s*(\d{1,4})?|\t+\s*(\d{1,4}))(?=\s|$)")
_TOC_LINE = re.compile(r"^(.+?)(?:\s*[.…·_]{3,}\s*|\t+\s*)(\d{1,4})\s*$")
# Inside a TOC run, Word sometimes loses the tab: "Title 7".
_TOC_LINE_LOOSE = re.compile(r"^(.+?\S)\s+(\d{1,4})\s*$")
_NUM = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})*)\.?\)?\s+(?=\S)")
_ROMAN = re.compile(r"^\s*([IVXLC]{1,5})[.)]\s+(?=\S)")
_ALPHA = re.compile(r"^\s*([A-Z])[.)]\s+(?=\S)")
_NOTE_PREFIX = ("lưu ý", "chú ý", "ghi chú", "note", "warning", "cảnh báo", "ví dụ", "bước")
HEADING_MAX_CHARS = 150
# A TOC this short is a fragment (readers sometimes keep only part of it): use numbering instead.
MIN_TOC_ENTRIES = 5


@dataclass
class Numbering:
    kind: str  # num | roman | alpha
    label: str
    depth: int


def numbering(text: str) -> Numbering | None:
    if m := _NUM.match(text):
        return Numbering("num", m.group(1), m.group(1).count(".") + 1)
    if m := _ROMAN.match(text):
        return Numbering("roman", m.group(1), 1)
    if m := _ALPHA.match(text):
        return Numbering("alpha", m.group(1), 1)
    return None


def strip_numbering(text: str) -> str:
    for rx in (_NUM, _ROMAN, _ALPHA):
        text = rx.sub("", text, count=1)
    return text


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", strip_numbering(text)).lower()
    text = re.sub(r"[\s ]+", " ", text)
    return text.strip(" :.-–\t")


def _is_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 4 and all(c.isupper() for c in letters)


@dataclass
class TocEntry:
    title: str
    key: str
    numbering: Numbering | None
    used: bool = False
    level: int = 0


def _entries_from_text(text: str) -> list[TocEntry]:
    titles = [m.group(1).strip() for m in _LEADER_ENTRY.finditer(text)]
    return [
        TocEntry(t, norm(t), numbering(t)) for t in titles if norm(t) and norm(t) not in TOC_TITLES
    ]


def extract_toc(blocks: list[Block]) -> list[TocEntry]:
    """Parse TOC entries and mark TOC blocks so they are left out of the body."""
    entries: list[TocEntry] = []
    for i, b in enumerate(blocks):
        if b.kind == "table" and b.label == "document_index" and b.table is not None:
            b.toc = True
            for row in b.table.grid():
                cells = [c for c in dict.fromkeys(row) if c]  # merged cells repeat
                entries += _entries_from_text(" ".join(cells))
            # A "MỤC LỤC" line right before the TOC table
            if i > 0 and norm(blocks[i - 1].text) in TOC_TITLES:
                blocks[i - 1].toc = True
        elif b.kind in ("heading", "text") and norm(b.text) in TOC_TITLES:
            run = []
            for nxt in blocks[i + 1 :]:
                line = _TOC_LINE if not run else _TOC_LINE_LOOSE
                if nxt.kind in ("text", "list", "heading") and line.match(nxt.text):
                    run.append(nxt)
                elif nxt.kind == "picture" and nxt.picture and nxt.picture.inline:
                    continue
                else:
                    break
            if len(run) >= 2:
                b.toc = True
                for r in run:
                    r.toc = True
                    m = _TOC_LINE.match(r.text) or _TOC_LINE_LOOSE.match(r.text)
                    title = m.group(1).strip() if m else r.text
                    entries.append(TocEntry(title, norm(title), numbering(title)))
    return entries


class _Levels:
    """Maps numbering to heading levels: Roman/letter sections sit above numbered ones."""

    def __init__(self, numberings: list[Numbering]) -> None:
        kinds = {n.kind for n in numberings}
        self.offset = 1 if ("roman" in kinds or "alpha" in kinds) and "num" in kinds else 0

    def level(self, n: Numbering) -> int:
        if n.kind == "num":
            return min(n.depth + self.offset, 6)
        return 1


def _matches(key: str, entry_key: str) -> bool:
    if not key or not entry_key:
        return False
    if key == entry_key:
        return True
    shorter, longer = sorted((key, entry_key), key=len)
    # TOC titles can be cut or wrapped differently from the body text.
    if len(shorter) >= 15 and longer.startswith(shorter):
        return True
    return len(shorter) >= 8 and SequenceMatcher(None, key, entry_key).ratio() >= 0.85


def _candidate(b: Block) -> bool:
    return (
        b.kind in ("heading", "text", "list") and not b.toc and 0 < len(b.text) <= HEADING_MAX_CHARS
    )


def _numbered(b: Block) -> bool:
    """Numbered in its text, or a Word list item with a non-bullet number."""
    return numbering(b.text) is not None or (b.kind == "list" and b.marker not in ("", "-"))


def _looks_like_heading(b: Block) -> bool:
    """Word paragraph written as a heading with direct formatting."""
    text = b.text.strip()
    return (
        b.bold is True
        and _candidate(b)
        and not text.endswith((":", ";", ","))
        and not text.lower().startswith(_NOTE_PREFIX)
        and len(text.split()) <= 20
    )


def apply(blocks: list[Block]) -> list[TocEntry]:
    """Fix headings in place. Returns the TOC entries (``used`` tells which were found)."""
    entries = extract_toc(blocks)
    toc_end = max((i for i, b in enumerate(blocks) if b.toc), default=-1)

    if len(entries) >= MIN_TOC_ENTRIES:
        levels = _Levels([e.numbering for e in entries if e.numbering])
        toc_depth = max((levels.level(e.numbering) for e in entries if e.numbering), default=1)
        # Unnumbered entries sit one level below the numbered entry before them.
        last_numbered = 1
        for e in entries:
            if e.numbering:
                e.level = last_numbered = levels.level(e.numbering)
            else:
                e.level = 1 if _is_upper(e.title) else min(last_numbered + 1, 6)
        pending = 0  # entries are matched in document order
        for i, b in enumerate(blocks):
            if i <= toc_end or not _candidate(b):
                continue
            key = norm(b.text)
            hit = None
            for j in range(pending, min(pending + 4, len(entries))):
                if _matches(key, entries[j].key):
                    hit = j
                    break
            if hit is not None:
                entry = entries[hit]
                entry.used = True
                pending = hit + 1
                n = numbering(b.text) or entry.numbering
                if numbering(b.text) is None and entry.numbering is not None:
                    # Word keeps list numbers outside the text: put the section number back.
                    b.text = f"{entry.numbering.label}. {strip_numbering(b.text)}"
                b.kind, b.marker = "heading", ""
                if n:
                    b.level = levels.level(n)
                else:
                    b.level, b.inferred = entry.level, True
            elif b.kind == "heading" or (_looks_like_heading(b) and _numbered(b)):
                # Not in the TOC (TOCs often list only the top levels): keep it as a heading
                # below the deepest TOC level, flagged for review.
                b.kind, b.marker = "heading", ""
                n = numbering(b.text)
                if n and n.kind != "num":
                    b.level = 1
                else:
                    b.level = min(toc_depth + 1, 6)
                b.inferred = True
        _cover_headings(blocks, toc_end)
        return entries

    headings = [b for b in blocks if b.kind == "heading" or _looks_like_heading(b)]
    levels = _Levels([n for b in headings if (n := numbering(b.text))])
    any_reader_levels = any(b.kind == "heading" and b.level > 1 for b in blocks)
    for i, b in enumerate(blocks):
        if not (b.kind == "heading" or _looks_like_heading(b)):
            continue
        promoted = b.kind != "heading"
        b.kind, b.marker = "heading", ""
        n = numbering(b.text)
        if n:
            b.level = levels.level(n)
        elif not any_reader_levels or promoted:
            b.level = 1 if _is_upper(b.text) else _previous_level(blocks, i)
        b.inferred = b.inferred or promoted or not n
    return entries


def _previous_level(blocks: list[Block], i: int) -> int:
    for b in reversed(blocks[:i]):
        if b.kind == "heading" and b.level:
            return min(b.level + (0 if b.inferred else 1), 6)
    return 1


def _cover_headings(blocks: list[Block], toc_end: int) -> None:
    """Headings before the TOC are cover-page titles: level 1, not flagged."""
    for b in blocks[: max(toc_end, 0)]:
        if b.kind == "heading" and not b.toc:
            b.level, b.inferred = 1, False


def document_title(blocks: list[Block]) -> str:
    """The cover title: the first unnumbered heading before any numbered section."""
    for b in blocks:
        if b.kind != "heading" or b.toc:
            continue
        if numbering(b.text) is not None:
            return ""  # sections started without a cover title: caller uses the filename
        if len(b.text) > 3:
            return b.text
    return ""
