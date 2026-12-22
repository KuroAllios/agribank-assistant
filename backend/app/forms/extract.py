"""Text of a .docx form file, split into the forms it holds.

Most files hold one form. Bundles hold several, found either by a line that is only the form's
code ("Mẫu CSUS/01", "Mẫu AD- 0 1", "Mẫu số 1A") or, when the file opens with a table of contents
("1 | Mẫu số 1A | Giấy đề nghị ..."), by each listed title in order.
"""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import docx

_CODE = r"([A-Za-zĐđ]*[\s\-/.]*\d[\d\s]*[A-Za-z]?)"
_START = re.compile(r"^M[ẫẪ]U\s*(?:s\s*ố\s*)?" + _CODE + r"(?=$|M[ẫẪ]U|\s)", re.I)
_INLINE = re.compile(r"\(M[ẫẪ]U\s*" + _CODE + r"\)", re.I)
_TOC = re.compile(r"^\d+\s*\|\s*M[ẫẪ]u\s*(?:s\s*ố\s*)?" + _CODE + r"\s*\|\s*([^|]+)", re.I)
_TITLE = re.compile(
    r"^(PHIẾU|ĐƠN|TỜ TRÌNH|BIÊN BẢN|BẢN XÁC NHẬN|GIẤY|DANH SÁCH|NHẬT KÝ|BẢNG|ĐĂNG KÝ)", re.I
)
_TITLE_CONT = ("về ", "v/v", "tiế", "đề ", "tài", "của", "cấp", "thu", "tha", "nhó", "mã ", "tại")


@dataclass
class FormText:
    code: str
    title: str
    text: str


def clean_code(code: str) -> str:
    return re.sub(r"\s+", "", code).upper()


def _norm(s: str) -> str:
    return "".join(unicodedata.normalize("NFC", s).lower().split())


def lines_of(path: Path) -> list[str]:
    """Paragraphs and table rows in document order (a row as 'cell | cell')."""
    body = docx.Document(str(path)).element.body
    out: list[str] = []
    for block in body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            t = "".join(n.text or "" for n in block.iter() if n.tag.endswith("}t")).strip()
            if t:
                out.append(t)
        elif tag == "tbl":
            for row in block.iter():
                if not row.tag.endswith("}tr"):
                    continue
                cells = [
                    " ".join((n.text or "") for n in tc.iter() if n.tag.endswith("}t")).strip()
                    for tc in row.iter()
                    if tc.tag.endswith("}tc")
                ]
                line = " | ".join(c for c in dict.fromkeys(cells) if c)
                if line:
                    out.append(line)
    return out


def _title(lines: list[str]) -> str:
    i = next((k for k, line in enumerate(lines) if _TITLE.match(line)), 0)
    if not lines:
        return ""
    title = lines[i]
    if i + 1 < len(lines) and lines[i + 1][:3].lower() in _TITLE_CONT:
        title += " " + lines[i + 1]
    return " ".join(title.split())[:300]


def split(lines: list[str]) -> list[FormText]:
    groups: list[tuple[str, list[str]]] = []
    toc = [(clean_code(m.group(1)), m.group(2).strip()) for ln in lines if (m := _TOC.match(ln))]
    if toc:
        want = list(toc)
        for k, line in enumerate(lines):
            if _TOC.match(line):
                continue
            joined = _norm(line + " " + (lines[k + 1] if k + 1 < len(lines) else ""))
            if want and joined.startswith(_norm(want[0][1])[:40]):
                groups.append((want.pop(0)[0], []))
            if groups:
                groups[-1][1].append(line)
    else:
        for line in lines:
            m = _START.match(line.strip()) if "|" not in line and len(line) < 160 else None
            code = clean_code(m.group(1)) if m else None
            if code and (not groups or code != groups[-1][0]):
                groups.append((code, []))
                continue
            if not groups:
                groups.append(("", []))
            if not groups[-1][0] and (m2 := _INLINE.search(line)):
                groups[-1] = (clean_code(m2.group(1)), groups[-1][1])
            groups[-1][1].append(line)
        # A bundle's cover page ("PHỤ LỤC ... MẪU BIỂU") is not a form.
        if len(groups) > 1 and not groups[0][0]:
            groups = groups[1:]
    forms = [
        FormText(code, _title(body), "\n".join(body))
        for code, body in groups
        if sum(map(len, body)) > 150
    ]
    return forms or [FormText("", _title(lines), "\n".join(lines))]


def extract(path: Path) -> list[FormText]:
    """Forms in a file. Non-.docx files (PDF, Excel, old .doc) become one form with no text."""
    if path.suffix.lower() != ".docx":
        return [FormText("", path.stem, "")]
    return split(lines_of(path))
