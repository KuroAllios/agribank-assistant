"""Blocks -> draft Markdown (the format reviewed in the editor and fed to the chunker)."""

import re

from app.parsing.types import Block, TableRef

_MD_LEAD = re.compile(r"^(#{1,6}\s|>|\d+[.)]\s|[-*+]\s)")


def page_marker(n: int) -> str:
    return f"<!--page:{n}-->"


def _escape_lead(text: str) -> str:
    """Body text that would be read as Markdown syntax (a heading, list or quote)."""
    return "\\" + text if _MD_LEAD.match(text) else text


def _alt(text: str) -> str:
    return " ".join(text.replace("[", "(").replace("]", ")").split())[:200]


def render(blocks: list[Block]) -> tuple[str, list[TableRef]]:
    parts: list[str] = []
    tables: list[TableRef] = []
    current_page: int | None = None
    last_kind: str | None = None

    for b in blocks:
        if b.toc:
            continue
        pic = b.picture
        if b.kind == "picture" and pic is not None and pic.inline and last_kind in ("text", "list"):
            parts[-1] += f" ![icon](picture:{pic.key})"
            continue
        if b.page and b.page != current_page:
            parts.append(page_marker(b.page))
            current_page = b.page

        if b.kind == "heading":
            parts.append("#" * max(1, min(b.level or 1, 6)) + " " + " ".join(b.text.split()))
        elif b.kind == "text":
            parts.append(_escape_lead(b.text))
        elif b.kind == "list":
            text = b.text
            marker = b.marker or "-"
            if marker != "-" and text.startswith(marker):
                text = text[len(marker) :].lstrip()
            parts.append(f"{marker} {text}")
        elif b.kind == "caption":
            parts.append(f"*{b.text}*")
        elif b.kind == "picture" and pic is not None:
            alt = "icon" if pic.inline else (_alt(pic.caption) or "Hình")
            parts.append(f"![{alt}](picture:{pic.key})")
        elif b.kind == "table" and b.table is not None:
            key = f"t{len(tables) + 1}"
            tables.append(
                TableRef(key, b.page, b.bbox, b.table.n_rows, b.table.n_cols, b.table.merged)
            )
            parts.append(f"<!--table:{key}-->\n{b.table.to_markdown()}")
        elif b.kind == "code":
            parts.append(f"```\n{b.text.rstrip()}\n```")
        elif b.kind == "formula":
            parts.append(f"$$\n{b.text.strip()}\n$$")
        else:
            continue
        last_kind = b.kind
    return "\n\n".join(p for p in parts if p.strip()) + "\n", tables
