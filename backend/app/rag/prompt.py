"""Prompt assembly for grounded answers with citations and screenshots."""

import re

from app.config import get_settings
from app.rag import figures
from app.rag.retrieval import Hit

SYSTEM_BASE = """Bạn là trợ lý AI nội bộ dành cho lập trình viên và quản trị hệ thống. \
You are an internal AI assistant for developers and system administrators.

- Answer in the user's language (Vietnamese or English). Be precise and practical.
- Format with Markdown. Put commands, code and config in fenced code blocks with a language.
- Never use LaTeX ($...$). Write menu paths with the → character: Menu → Item → Button.
- Never invent internal system names, commands, menu paths, IPs or parameters."""

SYSTEM_RAG = """
You are given numbered sources from internal documents below.
- Base the answer on the sources. Cite every fact with its source number, like [S1] or [S2][S3].
- For procedures, give the steps in order and keep each step's wording close to the source.
  Screenshots from the sources are added to the answer automatically after the matching step:
  do not write image lines or links, and do not mention that images are missing.
- If the sources do not contain the answer, say so clearly and suggest who or what to check;
  do not fill gaps from general knowledge without saying that you are doing so.

SOURCES
"""

# Repeated after the sources: with long contexts, smaller models (Gemma 4 26B) otherwise slip
# into LaTeX (4/4 → 0/8 answers on a procedure question).
SYSTEM_RAG_REMINDER = """
REMINDER: cite sources like [S1]; keep step wording close to the source; no LaTeX, write arrows
as →."""

FORMS_REMINDER = """
The FORMS list is real and downloadable even when the sources do not mention it: if the user needs
one of those forms, recommend it with its tag, like [F1]."""


def _pages(meta: dict) -> str:
    start, end = meta.get("page_start"), meta.get("page_end")
    if not start:
        return ""
    return f", trang {start}" if start == end or not end else f", trang {start}–{end}"


def format_sources(hits: list[Hit], budget: int) -> tuple[str, list[Hit]]:
    parts, used, size = [], [], 0
    for h in hits:
        n = len(used) + 1
        header = (
            f"[S{n}] {h.document_title or h.filename} — {h.title or '(no heading)'}{_pages(h.meta)}"
        )
        block = f"{header}\n{figures.strip(h.content)}\n"
        if used and size + len(block) > budget:
            break
        parts.append(block)
        used.append(h)
        size += len(block)
    return "\n".join(parts), used


def build_messages(
    question: str, history: list[dict], hits: list[Hit], forms: str = ""
) -> tuple[list[dict], list[Hit]]:
    """`forms`: the candidate forms block (app.forms.search.prompt_block). It goes with the
    material and is named in the closing reminder: placed after the reminder, the model judged
    forms by the sources ("the documents contain no such form") and ignored the list."""
    s = get_settings()
    system = SYSTEM_BASE
    used: list[Hit] = []
    if hits:
        context, used = format_sources(hits, int(s.context_char_budget * 0.75))
        system += "\n" + SYSTEM_RAG + context
    system += forms
    if hits or forms:
        system += "\n" + SYSTEM_RAG_REMINDER
        if forms:
            system += FORMS_REMINDER
    # Keep the most recent history that fits in what is left of the budget.
    remaining = max(s.context_char_budget - len(system) - len(question), 2000)
    kept: list[dict] = []
    for m in reversed(history[-s.history_messages :]):
        # Earlier answers carry their placed screenshots; the model must not copy those links.
        # ...and form tags ([F1]) numbered for that turn's candidates, not this one's.
        content = m["content"]
        if m["role"] == "assistant":
            content = re.sub(r" ?\[F\d+\]", "", figures.strip(content))
        if len(content) > remaining:
            break
        kept.insert(0, {"role": m["role"], "content": content})
        remaining -= len(content)
    return [
        {"role": "system", "content": system},
        *kept,
        {"role": "user", "content": question},
    ], used
