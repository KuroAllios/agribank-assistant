"""The step before answering: what does this question need?

One short model call decides whether to search the documents, the forms library, both or
neither, and rewrites follow-ups into a standalone search query ("còn khi nghỉ việc thì sao?" ->
"thu hồi tài khoản E-Learning khi nghỉ việc"). The answer call then sees only what was found for
the parts it needs. Measured against always searching everything (25 questions: forms, manuals,
both, follow-ups, small talk; Gemma 4 26B): fully right 23/25 vs 20/25, no "the documents don't
cover this" answers to general questions, fewer prompt tokens. A tool-calling agent (13/25) and
separate forms/docs agents plus a merge step (24/25, slower, the docs agent denies forms exist)
were also measured.
"""

import json
import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.config import get_settings
from app.models import Collection, Document, Form

log = logging.getLogger(__name__)

_MAX_TITLES = 12

_PROMPT = """Bạn định tuyến câu hỏi cho trợ lý AI nội bộ. Nguồn có sẵn:
{resources}
Trả về JSON: {{"forms": true/false, "docs": true/false, "query": "..."}}
- forms: người dùng cần biểu mẫu để điền/nộp/xin cấp.
- docs: cần hướng dẫn, quy trình, thao tác trên hệ thống nội bộ.
- Cả hai có thể cùng true. Chào hỏi, cảm ơn, câu hỏi kiến thức chung, viết code: cả hai false.
- query: câu hỏi đầy đủ, tự hiểu được (dùng ngữ cảnh hội thoại cho câu hỏi nối tiếp)."""


SCHEMA = {
    "type": "object",
    "properties": {
        "forms": {"type": "boolean"},
        "docs": {"type": "boolean"},
        "query": {"type": "string"},
    },
    "required": ["forms", "docs", "query"],
    "additionalProperties": False,
}


@dataclass
class Route:
    forms: bool
    docs: bool
    query: str


def fallback(question: str, history: list[dict]) -> Route:
    """Search everything; short follow-ups also search with the previous question."""
    last = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    query = f"{last}\n{question}" if len(question) < 60 and last else question
    return Route(True, True, query)


def parse(content: str, question: str, history: list[dict]) -> Route:
    m = re.search(r"\{.*\}", content or "", re.S)
    try:
        data = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict) or not {"forms", "docs"} <= data.keys():
        return fallback(question, history)
    query = str(data.get("query") or "").strip() or question
    return Route(bool(data["forms"]), bool(data["docs"]), query[:500])


async def resources(session: AsyncSession, collection_ids: list[uuid.UUID]) -> str:
    """What can be searched, in a few lines: form topics, collections and some document titles."""
    topics = (
        await session.scalars(
            select(Form.topic).where(Form.enabled).distinct().order_by(Form.topic)
        )
    ).all()
    lines = []
    if topics:
        lines.append(
            "- forms: thư viện biểu mẫu tải về để điền (" + ", ".join(t for t in topics if t) + ")."
        )
    if collection_ids:
        cols = (
            await session.scalars(select(Collection).where(Collection.id.in_(collection_ids)))
        ).all()
        for c in cols:
            titles = (
                await session.scalars(
                    select(Document.title)
                    .where(Document.collection_id == c.id, Document.status == "ready")
                    .order_by(Document.updated_at.desc())
                    .limit(_MAX_TITLES)
                )
            ).all()
            desc = f" ({c.description})" if c.description else ""
            names = "; ".join(t[:80] for t in titles)
            lines.append(f"- docs: {c.name}{desc}: {names}")
    return "\n".join(lines) or "(không có)"


async def route(
    session: AsyncSession,
    question: str,
    history: list[dict],
    collection_ids: list[uuid.UUID],
    user: str | None = None,
) -> Route:
    s = get_settings()
    msgs = [
        {
            "role": "system",
            "content": _PROMPT.format(resources=await resources(session, collection_ids)),
        },
        *[{"role": m["role"], "content": m["content"][:1500]} for m in history[-4:]],
        {"role": "user", "content": question},
    ]
    try:
        content = await llm.chat_json(
            msgs, schema=SCHEMA, model=s.router_model or None, max_tokens=200
        )
    except Exception:  # noqa: BLE001 - routing is an optimisation: search everything instead
        log.exception("router failed")
        return fallback(question, history)
    r = parse(content, question, history)
    if not collection_ids:
        r.docs = False
    return r
