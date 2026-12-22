"""Approved draft Markdown -> chunks for retrieval.

Rules (docs and manuals):
- A heading starts a new chunk once the current one has real content; the heading path is the
  chunk title ("2. Xử lý văn bản > 2.6 Lãnh đạo").
- A numbered step owns everything after it (screenshots, notes, sub-bullets) until the next
  step or heading, and is never split from it.
- A table is never split inside a row; a large table is split by rows and every part repeats
  the header.
- Page markers give each chunk its page range for citations.
"""

import re
from dataclasses import dataclass, field

PAGE_RE = re.compile(r"^<!--page:(\d+)-->$")
TABLE_MARK_RE = re.compile(r"^<!--table:(\w+)-->$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
FENCE_RE = re.compile(r"^(```|~~~)")
IMAGE_LINE_RE = re.compile(r"^\s*!\[[^\]]*\]\(asset:[0-9a-f-]{36}\)\s*$")
STEP_RE = re.compile(r"^\s{0,3}(?:\d{1,3}[.)]|[a-zđ][.)]|(?:bước|step)\s*\d+\s*[:.)-]?)\s+", re.I)
ASSET_RE = re.compile(r"!\[([^\]]*)\]\(asset:([0-9a-f-]{36})\)")
HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class ChunkDraft:
    title: str
    content: str
    meta: dict = field(default_factory=dict)


@dataclass
class _Block:
    kind: str  # heading | step | image | table | fence | para
    text: str
    page: int | None
    level: int = 0


@dataclass
class _Unit:
    text: str
    page_start: int | None
    page_end: int | None
    heading: bool = False
    step: bool = False
    table: bool = False


def _blocks(md: str) -> list[_Block]:
    out: list[_Block] = []
    lines = md.splitlines()
    page: int | None = None
    para: list[str] = []
    para_kind = "para"

    def flush() -> None:
        nonlocal para, para_kind
        if para:
            out.append(_Block(para_kind, "\n".join(para).strip(), page))
        para, para_kind = [], "para"

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if m := PAGE_RE.match(stripped):
            flush()
            page = int(m.group(1))
        elif TABLE_MARK_RE.match(stripped):
            flush()
            table: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i < len(lines) and lines[i].lstrip().startswith("<table"):
                while i < len(lines):
                    table.append(lines[i])
                    if "</table>" in lines[i]:
                        break
                    i += 1
            else:
                while i < len(lines) and lines[i].lstrip().startswith("|"):
                    table.append(lines[i])
                    i += 1
                i -= 1
            out.append(_Block("table", "\n".join(table), page))
        elif FENCE_RE.match(stripped):
            flush()
            fence = [line]
            opener = stripped[:3]
            i += 1
            while i < len(lines):
                fence.append(lines[i])
                if lines[i].strip().startswith(opener):
                    break
                i += 1
            out.append(_Block("fence", "\n".join(fence), page))
        elif m := HEADING_RE.match(line):
            flush()
            out.append(_Block("heading", line.strip(), page, level=len(m.group(1))))
        elif IMAGE_LINE_RE.match(line):
            flush()
            out.append(_Block("image", stripped, page))
        elif not stripped:
            flush()
        elif STEP_RE.match(line) and not line.startswith((" ", "\t")):
            flush()
            para, para_kind = [line], "step"
        else:
            para.append(line)
        i += 1
    flush()
    return out


def _units(blocks: list[_Block]) -> list[_Unit]:
    units: list[_Unit] = []
    for b in blocks:
        last = units[-1] if units else None
        if b.kind == "heading":
            units.append(_Unit(b.text, b.page, b.page, heading=True))
        elif b.kind == "step":
            units.append(_Unit(b.text, b.page, b.page, step=True))
        elif b.kind == "table":
            units.append(_Unit(b.text, b.page, b.page, table=True))
        elif last is not None and not last.heading and (last.step or b.kind == "image"):
            # Figures and sub-content belong to the step (or paragraph) before them.
            last.text += "\n\n" + b.text
            last.page_end = b.page or last.page_end
        else:
            units.append(_Unit(b.text, b.page, b.page))
    return units


def _split_table(text: str, max_chars: int) -> list[str]:
    lines = text.splitlines()
    if lines and lines[0].lstrip().startswith("<table"):
        rows = [ln for ln in lines if ln.startswith("<tr>")]
        head = [r for r in rows[:3] if "<th" in r][:1] or rows[:1]
        body = rows[len(head) :]
        wrap = ("<table>", "</table>")
    else:
        head, body = lines[:2], lines[2:]
        wrap = ("", "")
    parts, cur = [], []
    budget = max_chars - sum(len(h) + 1 for h in head) - 20
    for row in body:
        if cur and sum(len(r) + 1 for r in cur) + len(row) > budget:
            parts.append(cur)
            cur = []
        cur.append(row)
    if cur:
        parts.append(cur)

    def build(rows: list[str]) -> str:
        inner = "\n".join(head + rows)
        return f"{wrap[0]}\n{inner}\n{wrap[1]}".strip() if wrap[0] else inner

    return [build(p) for p in parts] or [text]


def _split_long(text: str, max_chars: int) -> list[str]:
    """Split an oversized step/paragraph by lines; a figure line stays with the line before it."""
    parts, cur = [], []
    for line in text.split("\n"):
        size = sum(len(x) + 1 for x in cur)
        if cur and size + len(line) > max_chars and not IMAGE_LINE_RE.match(line):
            parts.append("\n".join(cur).strip())
            cur = []
        cur.append(line)
    if cur:
        parts.append("\n".join(cur).strip())
    return [p for p in parts if p]


def chunk_markdown(md: str, max_chars: int = 2400, min_chars: int = 400) -> list[ChunkDraft]:
    units = _units(_blocks(md))
    chunks: list[ChunkDraft] = []
    path: list[tuple[int, str]] = []
    cur: list[_Unit] = []
    cur_title = ""

    def size(us: list[_Unit]) -> int:
        return sum(len(u.text) + 2 for u in us)

    def has_body(us: list[_Unit]) -> bool:
        return any(not u.heading for u in us)

    def flush() -> None:
        nonlocal cur
        if has_body(cur):
            pages = [p for u in cur for p in (u.page_start, u.page_end) if p]
            content = "\n\n".join(u.text for u in cur).strip()
            chunks.append(
                ChunkDraft(
                    title=cur_title,
                    content=content,
                    meta={
                        "page_start": min(pages) if pages else None,
                        "page_end": max(pages) if pages else None,
                        "asset_ids": [m.group(2) for m in ASSET_RE.finditer(content)],
                    },
                )
            )
        cur = []

    for u in units:
        if u.heading:
            level = len(u.text) - len(u.text.lstrip("#"))
            heading_text = u.text.lstrip("#").strip()
            if has_body(cur) and size(cur) >= min_chars:
                flush()
            path = [(lvl, t) for lvl, t in path if lvl < level] + [(level, heading_text)]
            if not has_body(cur):
                cur_title = " > ".join(t for _, t in path)
            cur.append(u)
            continue

        pieces = (
            _split_table(u.text, max_chars)
            if u.table and len(u.text) > max_chars
            else _split_long(u.text, max_chars)
            if len(u.text) > max_chars
            else [u.text]
        )
        for piece in pieces:
            piece_unit = _Unit(piece, u.page_start, u.page_end, step=u.step, table=u.table)
            if has_body(cur) and size(cur) + len(piece) > max_chars:
                flush()
            if not cur:
                cur_title = " > ".join(t for _, t in path)
            cur.append(piece_unit)
    flush()
    return chunks


def embedding_text(chunk: ChunkDraft) -> str:
    """What the embedding model sees: title + content, figures as their captions, no tags."""
    content = ASSET_RE.sub(
        lambda m: f"[Hình: {m.group(1)}]" if m.group(1) else "[Hình]", chunk.content
    )
    content = PAGE_RE.sub("", HTML_TAG_RE.sub(" ", content))
    return f"{chunk.title}\n\n{content}".strip() if chunk.title else content.strip()


_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def search_text(chunk: ChunkDraft) -> str:
    """Full-text body (the title is indexed separately with a higher weight), plus code
    identifiers split (getUserId -> get User Id)."""
    base = embedding_text(ChunkDraft("", chunk.content, chunk.meta))
    idents = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*[A-Z_][A-Za-z0-9_]*\b", base))
    extra = " ".join(_CAMEL_RE.sub(" ", i).replace("_", " ") for i in idents)
    return f"{base}\n{extra}" if extra else base
