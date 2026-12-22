"""Screenshots in answers, placed by code instead of by the model.

The model is bad at copying `![Hình](asset:<uuid>)` lines: it drops some and adds unrelated ones.
So screenshots are taken out of the sources it reads, and each one is put back after the answer
line that matches the step it illustrates in the document (its anchor: the text just above it).

Only screenshots on their own line are handled; inline icons inside a sentence stay in the text.
"""

import re
import unicodedata
from collections.abc import AsyncIterator
from dataclasses import dataclass

IMAGE_LINE = re.compile(r"^\s*!\[([^\]]*)\]\(asset:([0-9a-f-]{36})\)\s*$")
_PAGE_MARK = re.compile(r"^<!--.*-->$")
_HEADING = re.compile(r"^#{1,6}\s")
_WORD = re.compile(r"\w+")
_CITE = re.compile(r"\[S(\d+)\]")
# Markdown/list noise and words too common in these manuals to tell steps apart.
_STOP = frozenset(
    "và của các cho có là được trong khi để với thì này đó một những như vào ra tại theo hoặc "
    "từ trên sau đến bạn người dùng thực hiện chọn nhấn click ấn bấm vào mục nút hình ảnh "
    "the a an to of and or in on for with".split()
)


@dataclass(frozen=True)
class Figure:
    asset_id: str
    alt: str
    # The step text the screenshot follows in the document: the nearest text block above it,
    # then the one before (manuals often write "... như hình" a line or two above the image,
    # and a repeated page header can land between a step and its screenshot).
    anchors: tuple[str, ...]
    source: int  # the [S<n>] number of the passage it came from


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(_norm(_CITE.sub(" ", text))) if w not in _STOP]


def extract(content: str, source: int) -> list[Figure]:
    """Screenshots of one passage with their anchors.

    Anchors are the nearest text block above the image (consecutive images share it) and, when
    that block before it has no screenshot of its own, the one before. Headings count too, so a
    section that opens with a screenshot still matches.
    """
    figures: list[Figure] = []
    blocks = [b.strip() for b in re.split(r"\n\s*\n", content) if b.strip()]
    recent: list[list] = []  # [text, has its own screenshot], the last two text blocks
    for block in blocks:
        m = IMAGE_LINE.match(block)
        if m:
            if recent and m.group(1) != "icon":
                anchors = [recent[-1][0]]
                if len(recent) > 1 and not recent[-2][1]:
                    anchors.append(recent[-2][0])
                figures.append(Figure(m.group(2), m.group(1), tuple(anchors), source))
                recent[-1][1] = True
            continue
        if _PAGE_MARK.match(block):
            continue
        text = block.lstrip("#").strip() if _HEADING.match(block) else block
        recent = [*recent[-1:], [text, False]]
    return figures


def collect(contents: list[str]) -> list[Figure]:
    """Screenshots of the passages given to the model, numbered like its sources ([S1] first)."""
    return [f for n, c in enumerate(contents, 1) for f in extract(c, n)]


def strip(content: str) -> str:
    """The passage as the model sees it: no screenshot lines."""
    blocks = re.split(r"(\n\s*\n)", content)
    kept = [b for b in blocks if not IMAGE_LINE.match(b.strip()) or not b.strip()]
    return re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip()


def _bigrams(words: list[str]) -> set[tuple[str, str]]:
    return set(zip(words, words[1:], strict=False))


def score(text: str, anchor: str) -> float:
    """How much of the anchor's wording the answer text covers (0..1).

    Word pairs rather than single words, so two steps that share vocabulary (most steps in a
    manual do) are still told apart; single words cover anchors of one or two words.
    """
    a = tokens(anchor)
    t = tokens(text)
    if not a or not t:
        return 0.0
    pairs = _bigrams(a)
    if len(pairs) < 2:
        return len(set(a) & set(t)) / len(set(a))
    return len(pairs & _bigrams(t)) / len(pairs)


class Placer:
    """Fed the answer line by line while it streams; returns the screenshots to show after each.

    Threshold 0.6, measured on 14 procedure questions over the public manuals (2 answers each,
    Gemma 4 26B): 92% of expected screenshots shown, 92% of shown ones correct. The model
    copying image links itself: 80% and 87%.

    A screenshot is shown once, after the first line whose recent text (the line and the two
    before it) covers enough of its anchor, and only if the answer cites its passage.
    """

    def __init__(self, figures: list[Figure], threshold: float = 0.6) -> None:
        self.figures = figures
        self.threshold = threshold
        self.placed: set[str] = set()
        self.cited: set[int] = set()
        self.window: list[str] = []
        self.in_code = False

    def line(self, text: str) -> list[Figure]:
        stripped = text.strip()
        if stripped.startswith("```"):
            self.in_code = not self.in_code
            return []
        if self.in_code or not stripped:
            return []
        self.cited |= {int(n) for n in _CITE.findall(text)}
        self.window = [*self.window[-2:], stripped]
        if stripped.startswith("|"):
            return []  # inside a table: an image here would break it; the next line can place it
        recent = " ".join(self.window)
        out: list[Figure] = []
        for f in self.figures:
            if f.asset_id in self.placed or (self.cited and f.source not in self.cited):
                continue
            if max(score(recent, a) for a in f.anchors) >= self.threshold:
                self.placed.add(f.asset_id)
                out.append(f)
        return out


def image_line(f: Figure) -> str:
    return f"\n![{f.alt}](asset:{f.asset_id})\n\n"


async def with_figures(tokens: AsyncIterator[str], placer: Placer) -> AsyncIterator[str]:
    """The model's stream with each placed screenshot inserted right after its line."""
    pending = ""  # the line being written
    async for token in tokens:
        parts = token.split("\n")
        out: list[str] = []
        for i, part in enumerate(parts):
            out.append(part)
            if i == len(parts) - 1:
                pending += part
                break
            out.append("\n")
            out.extend(image_line(f) for f in placer.line(pending + part))
            pending = ""
        yield "".join(out)
    if pending.strip():
        tail = "".join(image_line(f) for f in placer.line(pending))
        if tail:
            yield "\n" + tail
