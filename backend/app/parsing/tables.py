"""Tables with merged cells.

Rectangular tables are written as GitHub pipe tables (compact, easy to edit). Tables with
merged cells are written as HTML, the only common text format that keeps rowspan/colspan.
"""

import html
from dataclasses import dataclass, field
from html.parser import HTMLParser


@dataclass
class Cell:
    text: str
    row: int
    col: int
    rowspan: int = 1
    colspan: int = 1
    header: bool = False


@dataclass
class TableData:
    n_rows: int
    n_cols: int
    cells: list[Cell] = field(default_factory=list)

    @property
    def merged(self) -> bool:
        return any(c.rowspan > 1 or c.colspan > 1 for c in self.cells)

    @property
    def text_chars(self) -> int:
        return sum(len("".join(c.text.split())) for c in self.cells)

    def grid(self) -> list[list[str]]:
        """Expanded grid: a merged cell's text repeated in every position it covers."""
        out = [["" for _ in range(self.n_cols)] for _ in range(self.n_rows)]
        for c in self.cells:
            for r in range(c.row, min(c.row + c.rowspan, self.n_rows)):
                for k in range(c.col, min(c.col + c.colspan, self.n_cols)):
                    out[r][k] = c.text
        return out

    def header_rows(self) -> int:
        n = 0
        for r in range(self.n_rows):
            row = [c for c in self.cells if c.row == r]
            if row and all(c.header for c in row):
                n += 1
            else:
                break
        return n

    def to_markdown(self) -> str:
        return self.to_html() if self.merged else self.to_pipe()

    def to_pipe(self) -> str:
        grid = self.grid()
        if not grid:
            return ""

        def fmt(row: list[str]) -> str:
            cells = [t.replace("|", "\\|").replace("\n", "<br>").strip() for t in row]
            return "| " + " | ".join(cells) + " |"

        lines = [fmt(grid[0]), "|" + "|".join(" --- " for _ in grid[0]) + "|"]
        lines += [fmt(r) for r in grid[1:]]
        return "\n".join(lines)

    def to_html(self) -> str:
        by_row: dict[int, list[Cell]] = {}
        for c in self.cells:
            by_row.setdefault(c.row, []).append(c)
        lines = ["<table>"]
        for r in range(self.n_rows):
            parts = []
            for c in sorted(by_row.get(r, []), key=lambda c: c.col):
                tag = "th" if c.header else "td"
                attrs = (f' rowspan="{c.rowspan}"' if c.rowspan > 1 else "") + (
                    f' colspan="{c.colspan}"' if c.colspan > 1 else ""
                )
                text = "<br>".join(html.escape(p, quote=False) for p in c.text.split("\n"))
                parts.append(f"<{tag}{attrs}>{text}</{tag}>")
            lines.append("<tr>" + "".join(parts) + "</tr>")
        lines.append("</table>")
        return "\n".join(lines)


def from_docling(data) -> TableData:
    """Build from docling-core ``TableData`` (unique cells by their start position)."""
    seen: set[tuple[int, int]] = set()
    cells: list[Cell] = []
    for c in data.table_cells:
        pos = (c.start_row_offset_idx, c.start_col_offset_idx)
        if pos in seen:
            continue
        seen.add(pos)
        cells.append(
            Cell(
                text=(c.text or "").strip(),
                row=c.start_row_offset_idx,
                col=c.start_col_offset_idx,
                rowspan=max(1, c.end_row_offset_idx - c.start_row_offset_idx),
                colspan=max(1, c.end_col_offset_idx - c.start_col_offset_idx),
                header=bool(c.column_header),
            )
        )
    return TableData(data.num_rows, data.num_cols, cells)


class _HTMLTable(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, int, int, bool]]] = []
        self._cell: list[str] | None = None
        self._attrs: tuple[int, int, bool] = (1, 1, False)
        self._in_head = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "thead":
            self._in_head = True
        elif tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            if not self.rows:
                self.rows.append([])

            def span(name: str) -> int:
                try:
                    return max(1, int(str(a.get(name) or 1)))
                except ValueError:
                    return 1

            self._cell = []
            self._attrs = (span("rowspan"), span("colspan"), tag == "th" or self._in_head)
        elif tag == "br" and self._cell is not None:
            self._cell.append("\n")

    def handle_endtag(self, tag):
        if tag == "thead":
            self._in_head = False
        elif tag in ("td", "th") and self._cell is not None:
            text = "\n".join(" ".join(p.split()) for p in "".join(self._cell).split("\n"))
            self.rows[-1].append((text.strip(), *self._attrs))
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def from_html(markup: str) -> TableData | None:
    parser = _HTMLTable()
    parser.feed(markup)
    occupied: set[tuple[int, int]] = set()
    cells: list[Cell] = []
    n_cols = 0
    for r, row in enumerate(parser.rows):
        c = 0
        for text, rowspan, colspan, header in row:
            while (r, c) in occupied:
                c += 1
            cells.append(Cell(text, r, c, rowspan, colspan, header))
            for dr in range(rowspan):
                for dc in range(colspan):
                    occupied.add((r + dr, c + dc))
            c += colspan
            n_cols = max(n_cols, c)
    n_rows = max((r for r, _ in occupied), default=-1) + 1
    if not cells:
        return None
    for cell in cells:  # clamp spans that run past the table
        cell.rowspan = min(cell.rowspan, n_rows - cell.row)
        cell.colspan = min(cell.colspan, n_cols - cell.col)
    return TableData(n_rows, n_cols, cells)
