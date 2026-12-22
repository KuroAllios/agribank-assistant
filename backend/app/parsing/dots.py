"""Scanned PDFs and images through dots.ocr (any OpenAI-compatible server hosting it).

Each page is rendered and sent with dots.ocr's layout prompt; the model returns layout cells
(category, bbox, text; tables as HTML). Pictures are cropped from the page image so scanned
manuals keep their screenshots. Pages whose output cannot be read are retried with the
plain-text prompt and otherwise reported as failed.
"""

import base64
import io
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pypdfium2 as pdfium
from openai import OpenAI
from PIL import Image

from app.config import get_settings
from app.parsing import tables
from app.parsing.types import Block, ParseWarning, Picture

log = logging.getLogger(__name__)

# dots.ocr's own layout prompt.
LAYOUT_PROMPT = """Please output the layout information from the PDF image, including each layout element's bbox, its category, and the corresponding text content within the bbox.

1. Bbox format: [x1, y1, x2, y2]

2. Layout Categories: The possible categories are ['Caption', 'Footnote', 'Formula', 'List-item', 'Page-footer', 'Page-header', 'Picture', 'Section-header', 'Table', 'Text', 'Title'].

3. Text Extraction & Formatting Rules:
    - Picture: For the 'Picture' category, the text field should be omitted.
    - Formula: Format its text as LaTeX.
    - Table: Format its text as HTML.
    - All Others: Format their text as Markdown.

4. Constraints:
    - The output text must be the original text from the image, with no translation.
    - All layout elements must be sorted according to human reading order.

5. Final Output: The entire output must be a single JSON object.
"""  # noqa: E501
TEXT_PROMPT = "Extract the text content from this image."
MAX_PIXELS = 11_289_600
_LIST_MARKER = re.compile(r"^\s*([-*•]|\d{1,3}[.)]|[a-zđ][.)])\s+")
_MD_HEADING = re.compile(r"^#{1,6}\s*")


def _client() -> OpenAI:
    s = get_settings()
    return OpenAI(
        base_url=(s.ocr_base_url or s.llm_base_url).rstrip("/"),
        api_key=s.llm_api_key or "local",
        timeout=300,
    )


def page_images(path: Path) -> list[Image.Image]:
    if path.suffix.lower() == ".pdf":
        pdf = pdfium.PdfDocument(str(path))
        try:
            scale = get_settings().ocr_dpi / 72
            return [pdf[i].render(scale=scale).to_pil().convert("RGB") for i in range(len(pdf))]
        finally:
            pdf.close()
    with Image.open(path) as img:
        img.load()
        return [img.convert("RGB")]


def _data_url(img: Image.Image) -> tuple[str, tuple[int, int]]:
    w, h = img.size
    if w * h > MAX_PIXELS:
        scale = (MAX_PIXELS / (w * h)) ** 0.5
        img = img.resize((int(w * scale), int(h * scale)))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), img.size


def _ask(url: str, prompt: str) -> str:
    resp = _client().chat.completions.create(
        model=get_settings().ocr_model,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": url}},
                    {"type": "text", "text": prompt},
                ],
            }
        ],
        max_tokens=16384,
        temperature=0.0,
    )
    return resp.choices[0].message.content or ""


def parse_layout(raw: str) -> list[dict] | None:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip())
    candidates = [text]
    if "}" in text:  # truncated output: keep the complete cells
        candidates.append(text[: text.rfind("}") + 1] + "]")
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            data = data.get("layout") or data.get("elements") or [data]
        if isinstance(data, list) and all(isinstance(c, dict) for c in data):
            return data
    return None


def page_blocks(
    layout: list[dict], page_no: int, image: Image.Image, sent: tuple[int, int]
) -> list[Block]:
    sw, sh = sent
    blocks: list[Block] = []
    for cell in layout:
        cat = cell.get("category", "")
        text = (cell.get("text") or "").strip()
        bbox = None
        try:
            x1, y1, x2, y2 = (float(v) for v in cell.get("bbox", []))
            bbox = [round(x1 / sw, 4), round(y1 / sh, 4), round(x2 / sw, 4), round(y2 / sh, 4)]
        except (TypeError, ValueError):
            pass
        if cat in ("Page-header", "Page-footer", "Footnote"):
            continue
        if cat == "Picture":
            if bbox is None:
                continue
            w, h = image.size
            crop = image.crop(
                (int(bbox[0] * w), int(bbox[1] * h), int(bbox[2] * w), int(bbox[3] * h))
            )
            if crop.width < 16 or crop.height < 16:
                continue
            pic = Picture("p0", crop, page_no, bbox, origin="vlm", inline=max(crop.size) <= 120)
            blocks.append(Block("picture", page=page_no, bbox=bbox, picture=pic))
        elif not text:
            continue
        elif cat == "Table" and "<table" in text.lower():
            data = tables.from_html(text)
            if data:
                blocks.append(Block("table", page=page_no, bbox=bbox, table=data, label="table"))
        elif cat == "Title":
            blocks.append(Block("heading", _MD_HEADING.sub("", text), page_no, bbox, level=1))
        elif cat == "Section-header":
            # level 0: the structure rules decide from numbering / TOC
            blocks.append(Block("heading", _MD_HEADING.sub("", text), page_no, bbox, level=0))
        elif cat == "List-item":
            m = _LIST_MARKER.match(text)
            marker = m.group(1) if m else "-"
            body = text[m.end() :] if m else text
            blocks.append(
                Block("list", body, page_no, bbox, marker="-" if marker in "-*•" else marker)
            )
        elif cat == "Caption":
            blocks.append(Block("caption", text, page_no, bbox))
        elif cat == "Formula":
            blocks.append(Block("formula", text, page_no, bbox))
        else:
            blocks.append(Block("text", text, page_no, bbox))
    return blocks


def _read_page(args: tuple[Image.Image, int]) -> tuple[int, list[Block] | None]:
    image, page_no = args
    url, sent = _data_url(image)
    try:
        layout = parse_layout(_ask(url, LAYOUT_PROMPT))
        if layout is not None:
            return page_no, page_blocks(layout, page_no, image, sent)
        log.warning("page %d: unreadable layout output, retrying as plain text", page_no)
        text = _ask(url, TEXT_PROMPT).strip()
        return page_no, [Block("text", text, page_no)] if text else None
    except Exception as exc:  # noqa: BLE001 - one bad page must not fail the document
        log.warning("page %d failed: %s", page_no, exc)
        return page_no, None


def read(path: Path) -> tuple[list[Block], int, list[ParseWarning]]:
    images = page_images(path)
    workers = max(1, min(get_settings().ocr_max_workers, len(images)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = sorted(pool.map(_read_page, zip(images, range(1, len(images) + 1), strict=True)))
    blocks: list[Block] = []
    warnings: list[ParseWarning] = []
    for page_no, page in results:
        if page is None:
            warnings.append(
                ParseWarning(
                    "ocr_failed_page", "OCR could not read this page; type it in by hand.", page_no
                )
            )
        else:
            blocks.extend(page)
    return blocks, len(images), warnings
