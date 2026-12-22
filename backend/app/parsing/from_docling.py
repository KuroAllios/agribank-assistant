"""DoclingDocument -> Blocks in reading order."""

import re

from docling_core.types.doc import (
    CodeItem,
    DoclingDocument,
    FormulaItem,
    GroupItem,
    ListItem,
    PictureItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)
from docling_core.types.doc.labels import DocItemLabel, GroupLabel

from app.parsing import tables
from app.parsing.types import Block, Picture

# Pictures this small are UI icons inside a sentence ("click [icon]"), not figures.
ICON_MAX_SIDE = 120
ICON_MIN_SIDE = 64
# Thin strips (Word horizontal rules, underline bars in form templates) carry no content.
RULE_MAX_THICKNESS = 12
RULE_MIN_ASPECT = 15


_BULLET = re.compile(r"^[-*•]\s+")


def is_decorative_rule(size: tuple[int, int]) -> bool:
    w, h = size
    thin, long = min(w, h), max(w, h)
    return thin <= RULE_MAX_THICKNESS and long >= RULE_MIN_ASPECT * max(thin, 1)


_BULLETS = {"", "-", "•", "*", "·", "o", "▪", "■", "–"}


def _prov(item, doc: DoclingDocument) -> tuple[int | None, list[float] | None]:
    prov = (getattr(item, "prov", None) or [None])[0]
    if prov is None:
        return None, None
    page = doc.pages.get(prov.page_no)
    if page is None or not page.size.width or not page.size.height:
        return prov.page_no, None
    w, h = page.size.width, page.size.height
    b = prov.bbox.to_top_left_origin(page_height=h)
    return prov.page_no, [
        round(b.l / w, 4),
        round(b.t / h, 4),
        round(b.r / w, 4),
        round(b.b / h, 4),
    ]


def _clean(text: str | None) -> str:
    """Collapse spaces but keep tabs: Word TOC lines are "Title<TAB>page"."""
    return re.sub(r"[ \u00a0\r\n]+", " ", text or "").strip()


def _bold(item) -> bool | None:
    fmt = getattr(item, "formatting", None)
    return None if fmt is None else bool(fmt.bold)


def _list_marker(item: ListItem) -> str:
    marker = (item.marker or "").strip()
    return "-" if marker in _BULLETS else marker


def to_blocks(doc: DoclingDocument) -> list[Block]:
    blocks: list[Block] = []
    inline_groups: set[str] = set()
    pic_n = 0

    def emit_text(item, text: str, bold: bool | None) -> None:
        page, bbox = _prov(item, doc)
        blocks.append(Block("text", text, page, bbox, bold=bold, label=item.label.value))

    for item, _level in doc.iterate_items(with_groups=True):
        parent = item.parent.cref if getattr(item, "parent", None) else None
        if parent in inline_groups:
            continue

        if isinstance(item, GroupItem):
            if item.label != GroupLabel.INLINE:
                continue
            # A Word paragraph with mixed formatting: one block, bold only if all parts are.
            inline_groups.add(item.self_ref)
            parts = [ref.resolve(doc) for ref in item.children]
            texts = [p for p in parts if isinstance(p, TextItem) and (p.text or "").strip()]
            text = " ".join(_clean(p.text) for p in texts)
            if not text:
                continue
            bolds = [_bold(p) for p in texts]
            bold = None if None in bolds else all(bolds)
            last = blocks[-1] if blocks else None
            if last is not None and last.kind == "list" and not last.text and parent:
                last.text, last.bold = text, bold  # list item whose text is an inline group
            else:
                emit_text(texts[0], text, bold)
            continue

        page, bbox = _prov(item, doc)
        if isinstance(item, PictureItem):
            image = item.get_image(doc)
            if image is None or is_decorative_rule(image.size):
                continue
            pic_n += 1
            inline = max(image.size) <= ICON_MAX_SIDE or min(image.size) <= ICON_MIN_SIDE
            pic = Picture(
                key=f"p{pic_n}",
                image=image,
                page=page,
                bbox=bbox,
                caption=item.caption_text(doc).strip(),
                inline=inline,
            )
            blocks.append(Block("picture", page=page, bbox=bbox, picture=pic, label="picture"))
        elif isinstance(item, TableItem):
            data = tables.from_docling(item.data)
            if data.n_rows == 0:
                continue
            blocks.append(Block("table", page=page, bbox=bbox, table=data, label=item.label.value))
        elif isinstance(item, CodeItem):
            blocks.append(Block("code", item.text, page, bbox, label="code"))
        elif isinstance(item, FormulaItem):
            blocks.append(Block("formula", item.text, page, bbox, label="formula"))
        elif isinstance(item, TitleItem):
            blocks.append(Block("heading", item.text.strip(), page, bbox, level=1, label="title"))
        elif isinstance(item, SectionHeaderItem):
            blocks.append(
                Block(
                    "heading",
                    item.text.strip(),
                    page,
                    bbox,
                    level=item.level,
                    label="section_header",
                )
            )
        elif isinstance(item, ListItem):
            blocks.append(
                Block(
                    "list",
                    _clean(item.text),
                    page,
                    bbox,
                    marker=_list_marker(item),
                    bold=_bold(item),
                    label="list_item",
                )
            )
        elif isinstance(item, TextItem):
            text = _clean(item.text)
            if not text:
                continue
            kind = "caption" if item.label == DocItemLabel.CAPTION else "text"
            # VLM readers (dots.ocr) return bullet lines as text starting with "- ".
            if kind == "text" and (m := _BULLET.match(text)):
                blocks.append(
                    Block("list", text[m.end() :], page, bbox, marker="-", label="list_item")
                )
                continue
            blocks.append(Block(kind, text, page, bbox, bold=_bold(item), label=item.label.value))
    return blocks
