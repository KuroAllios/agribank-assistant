"""Finding forms for a question, and telling which ones the answer recommended.

Code proposes candidates; the chat model decides. Measured on 52 form questions + 6 others over the
44 forms in docs/forms (Gemma 4 26B, model-written descriptions):
- search text = code + title + topic + description: the right form ranks first for 98% of
  questions (titles alone: 77%; adding generated example questions did not help);
- the model sees up to 3 candidates (exact code match, else those within FORM_MARGIN of the best)
  and tags the ones the user needs as [F1]: right form recommended 44/52, unrelated questions
  left alone 5/6. Better admin-written descriptions and "when to use" notes raise both.
"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.config import get_settings
from app.models import Form

_CODE_MENTION = re.compile(r"(?i)\bm[ẫa]u\s*(?:s[ốo]\s*)?([A-Za-zĐđ]*[\s\-/.]*\d+[A-Za-z]?)")
_TAG = re.compile(r"\[F(\d+)\]")


def search_text(form: Form) -> str:
    """What gets embedded: the same facts the chat model is shown."""
    head = f"Mẫu {form.code} " if form.code else ""
    parts = [f"{head}{form.title} — {form.topic}.", form.description, form.when_to_use]
    return " ".join(p.strip() for p in parts if p and p.strip())


async def embed_forms(forms: list[Form]) -> None:
    vectors = await llm.embed([search_text(f) for f in forms])
    for f, v in zip(forms, vectors, strict=True):
        f.embedding = v


def _norm_code(code: str) -> str:
    return re.sub(r"\s+", "", code).upper()


def mentioned_codes(text: str) -> set[str]:
    return {_norm_code(m.group(1)) for m in _CODE_MENTION.finditer(text)}


@dataclass
class Candidate:
    form: Form
    tag: str  # "F1"


async def candidates(
    session: AsyncSession,
    question: str,
    passages: list[str],
    *,
    query: str | None = None,
    min_score: float | None = None,
) -> list[Candidate]:
    """Forms the answer may recommend: named by code in the question or in the passages the
    model reads ("theo mẫu DFS-01"), then the closest by description to `query` (the router's
    standalone rewrite; default the question). `min_score` raises the similarity floor: used when
    the router saw no need for a form, so only a strong match gets through."""
    s = get_settings()
    query = query or question
    picked: list[Form] = []
    codes = (
        mentioned_codes(question)
        | mentioned_codes(query)
        | {c for p in passages for c in mentioned_codes(p)}
    )
    if codes:
        rows = await session.scalars(select(Form).where(Form.enabled, Form.code.in_(codes)))
        picked = list(rows)[: s.form_max_candidates]
    if len(picked) < s.form_max_candidates:
        qvec = (await llm.embed([query], query=True))[0]
        dist = Form.embedding.cosine_distance(qvec)
        rows = await session.execute(
            select(Form, (1 - dist).label("score"))
            .where(Form.enabled, Form.embedding.is_not(None))
            .order_by(dist)
            .limit(s.form_max_candidates)
        )
        scored = [(f, float(score)) for f, score in rows if f not in picked]
        if scored and scored[0][1] >= (min_score or s.form_min_score):
            best = scored[0][1]
            picked += [f for f, sc in scored if sc >= best - s.form_margin]
    picked = picked[: s.form_max_candidates]
    return [Candidate(f, f"F{n}") for n, f in enumerate(picked, 1)]


def prompt_block(cands: list[Candidate]) -> str:
    if not cands:
        return ""
    lines = []
    for c in cands:
        f = c.form
        name = f"Mẫu {f.code}: {f.title}" if f.code else f.title
        note = f" Khi nào dùng: {f.when_to_use}" if f.when_to_use else ""
        lines.append(f"[{c.tag}] {name} — {f.description}{note}")
    return (
        "\n\nFORMS: official forms from the forms library that may match this question:\n"
        + "\n".join(lines)
        + "\n- If the user needs to fill in, submit or request one of them, recommend it by name"
        " and put its tag, like [F1], right after it; the download link is added automatically."
        "\n- Usually only one form fits: tag only the forms the user actually needs."
        " Never invent forms or links."
    )


def recommended(answer: str, cands: list[Candidate]) -> list[Form]:
    """Forms the answer tagged, or named by code ("mẫu QLNB/08") without the tag."""
    tags = {f"F{n}" for n in _TAG.findall(answer)}
    named = mentioned_codes(answer)
    return [c.form for c in cands if c.tag in tags or (c.form.code and c.form.code in named)]


def form_out(f: Form) -> dict:
    return {"id": str(f.id), "code": f.code, "title": f.title, "filename": f.filename}


def tag_map(cands: list[Candidate]) -> dict[str, str]:
    """F1 -> form id, for the client to turn tags in the answer into download links."""
    return {c.tag: str(c.form.id) for c in cands}
