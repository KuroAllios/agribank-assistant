"""Conversations and streaming chat (Server-Sent Events)."""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import access, llm, local_models
from app.auth import Principal, get_principal
from app.config import get_settings
from app.db import SessionLocal, get_session
from app.forms import search as form_search
from app.models import Collection, Conversation, Message
from app.rag import figures, prompt, retrieval
from app.rag import router as qrouter

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    collection_ids: list[uuid.UUID]
    model: str | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    sources: list
    forms: list = []
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: uuid.UUID | None = None
    collection_ids: list[uuid.UUID] = []
    model: str | None = None


@router.get("/models")
async def models(_: Principal = Depends(get_principal)):
    """Chat models from the chat server or ChatGPT account (app.local_models); loaded first."""
    found = await local_models.detect()
    chat = found.of("chat")
    try:
        default = await local_models.chat_model() if chat or get_settings().chat_model else ""
    except RuntimeError:
        default = ""
    if len(chat) > 30:  # e.g. OpenRouter: only the chosen model, not hundreds
        chat = [m for m in chat if m.id == default]
    s = get_settings()
    embed_base = local_models.embedding_server()[0]
    external = (
        s.chat_provider == "chatgpt"
        or not local_models.is_local(found, s.llm_base_url)
        or not local_models.is_local(await local_models.detect_embedding(), embed_base)
    )
    return {
        "default": default,
        "external": external,
        "models": [m.id for m in chat],
        "descriptions": {
            m.id: "Đang tải sẵn" if m.loaded else ("Chưa tải" if m.loaded is False else "")
            for m in chat
        },
    }


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
):
    rows = await session.scalars(
        select(Conversation)
        .where(Conversation.user_id == principal.sub)
        .order_by(Conversation.updated_at.desc())
        .limit(200)
    )
    return list(rows)


async def _own(session: AsyncSession, cid: uuid.UUID, principal: Principal) -> Conversation:
    conv = await session.get(Conversation, cid)
    if conv is None or conv.user_id != principal.sub:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy cuộc hỏi đáp")
    return conv


@router.get("/conversations/{cid}", response_model=ConversationDetail)
async def get_conversation(
    cid: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    conv = await _own(session, cid, principal)
    msgs = await session.scalars(
        select(Message).where(Message.conversation_id == cid).order_by(Message.created_at)
    )
    return {
        **ConversationOut.model_validate(conv, from_attributes=True).model_dump(),
        "messages": list(msgs),
    }


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=300)


@router.patch("/conversations/{cid}", response_model=ConversationOut)
async def rename_conversation(
    cid: uuid.UUID,
    body: ConversationPatch,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    conv = await _own(session, cid, principal)
    conv.title = body.title
    await session.commit()
    return conv


@router.delete("/conversations/{cid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    cid: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    conv = await _own(session, cid, principal)
    await session.execute(delete(Message).where(Message.conversation_id == conv.id))
    await session.delete(conv)
    await session.commit()


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _source_out(n: int, h: retrieval.Hit) -> dict:
    return {
        "n": n,
        "chunk_id": str(h.chunk_id),
        "document_id": str(h.document_id),
        "collection_id": str(h.collection_id),
        "document_title": h.document_title or h.filename,
        "filename": h.filename,
        "title": h.title,
        "page_start": h.meta.get("page_start"),
        "page_end": h.meta.get("page_end"),
        "content": h.content,
        "asset_ids": h.meta.get("asset_ids", []),
    }


@router.post("/chat")
async def chat(
    body: ChatIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    # Resolve the model up front (a clear error if the model server has none).
    if not body.model:
        try:
            body.model = await local_models.chat_model()
        except RuntimeError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    readable = []
    for cid in dict.fromkeys(body.collection_ids):
        collection = await session.get(Collection, cid)
        if collection is not None and access.can_read(collection, principal):
            readable.append(cid)
    if body.conversation_id:
        conv = await _own(session, body.conversation_id, principal)
        conversation_id = conv.id
    else:
        conv = Conversation(
            id=uuid.uuid4(),
            user_id=principal.sub,
            title=" ".join(body.message.split())[:80],
            collection_ids=readable,
            model=body.model,
        )
        session.add(conv)
        await session.commit()
        conversation_id = conv.id

    return StreamingResponse(
        _stream(conversation_id, body, readable, principal.sub),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _stream(
    conversation_id: uuid.UUID, body: ChatIn, collection_ids: list[uuid.UUID], user_id: str
) -> AsyncIterator[str]:
    answer: list[str] = []
    sources: list[dict] = []
    cands: list[form_search.Candidate] = []
    async with SessionLocal() as session:
        conv = await session.get(Conversation, conversation_id)
        history_rows = await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
        )
        history = [{"role": m.role, "content": m.content} for m in history_rows]
        session.add(Message(conversation_id=conversation_id, role="user", content=body.message))
        conv.collection_ids = collection_ids
        if body.model:
            conv.model = body.model
        await session.commit()

        try:
            # Decide what the question needs (documents, forms, neither) and get a standalone
            # search query; the answer then sees only what was found for those parts.
            r = await qrouter.route(session, body.message, history, collection_ids, user=user_id)
            hits = await retrieval.search(session, r.query, collection_ids) if r.docs else []
            await session.commit()  # ends the SET LOCAL transaction
            # Forms: code proposes candidates, the model tags the ones the user needs ([F1]).
            # Router said no form: a named code or a strong match still gets through.
            cands = await form_search.candidates(
                session,
                body.message,
                [h.content for h in hits],
                query=r.query,
                min_score=None if r.forms else get_settings().form_force_score,
            )
            messages, used = prompt.build_messages(
                body.message, history, hits, form_search.prompt_block(cands)
            )
            sources = [_source_out(i + 1, h) for i, h in enumerate(used)]
            yield _sse(
                "meta",
                {"conversation_id": str(conversation_id), "title": conv.title, "sources": sources},
            )

            # Screenshots are placed by code after the matching step, not written by the model.
            placer = figures.Placer(figures.collect([h.content for h in used]))
            stream = llm.chat_stream(messages, model=body.model, user=user_id)
            async for text in figures.with_figures(stream, placer):
                if text:
                    answer.append(text)
                    yield _sse("delta", {"t": text})
            if not answer:
                yield _sse(
                    "error",
                    {"detail": "Mô hình không trả lời. Thử lại, hoặc chọn mô hình khác."},
                )
        except Exception as exc:  # noqa: BLE001 - reported to the client, partial answer kept
            log.exception("chat failed")
            yield _sse("error", {"detail": f"{type(exc).__name__}: {exc}"})
        finally:
            text = "".join(answer)
            forms = [
                {**form_search.form_out(c.form), "tag": c.tag}
                for c in cands
                if c.form in form_search.recommended(text, cands)
            ]
            if forms:
                yield _sse("forms", {"forms": forms})
            if text:
                msg = Message(
                    id=uuid.uuid4(),
                    conversation_id=conversation_id,
                    role="assistant",
                    content=text,
                    sources=sources,
                    forms=forms,
                )
                session.add(msg)
                conv.updated_at = datetime.now(conv.updated_at.tzinfo)
                await session.commit()
                yield _sse("done", {"message_id": str(msg.id)})
