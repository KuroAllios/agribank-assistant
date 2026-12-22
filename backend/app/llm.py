"""Model calls: chat on the model server or a ChatGPT account, embeddings on a model server."""

import asyncio
import json
from collections.abc import AsyncIterator

import httpx
from openai import AsyncOpenAI, BadRequestError

from app import codex, embeddings, local_models
from app.config import get_settings

_MAX_EMBED_CHARS = 6000


def _settings():
    return get_settings()


def async_client() -> AsyncOpenAI:
    """The chat model server."""
    s = _settings()
    return AsyncOpenAI(base_url=s.llm_base_url.rstrip("/"), api_key=s.llm_api_key or "local")


def embedding_client() -> AsyncOpenAI:
    base, key = local_models.embedding_server()
    return AsyncOpenAI(base_url=base, api_key=key or "local")


def _chatgpt() -> bool:
    return _settings().chat_provider == "chatgpt"


async def _embed_raw(model: str, inputs: list[str]) -> list[list[float]]:
    s = _settings()
    client = embedding_client()
    vectors: list[list[float]] = []
    for i in range(0, len(inputs), s.embedding_batch_size):
        batch = inputs[i : i + s.embedding_batch_size]
        resp = await client.embeddings.create(model=model, input=batch)
        vectors.extend(d.embedding for d in sorted(resp.data, key=lambda d: d.index))
    return vectors


async def embedding_probe() -> tuple[str, int]:
    """The current embedding model and its vector size."""
    model = await local_models.embedding_model()
    return model, len((await _embed_raw(model, ["probe"]))[0])


async def embed(texts: list[str], *, query: bool = False) -> list[list[float]]:
    s = _settings()
    prefix = s.embedding_query_prefix if query else s.embedding_document_prefix
    model = await local_models.embedding_model()
    vectors = await _embed_raw(model, [prefix + t[:_MAX_EMBED_CHARS] for t in texts])
    if vectors:
        from app.db import SessionLocal

        dim = len(vectors[0])
        if embeddings.stored_model() != model or embeddings.stored_dim() != dim:
            async with SessionLocal() as session:
                await embeddings.ensure(session, model, dim)
    return vectors


# Thinking models (Qwen3.5 and the like) reason before answering: slow on a branch PC, and with
# a token limit the reasoning can use it all and leave no answer. reasoning_effort "none" turns it
# off where the server supports it (LM Studio does); servers that reject the parameter get the
# request again without it, and are remembered.
_NO_REASONING = {"reasoning_effort": "none"}
_rejects_reasoning: set[tuple[str, str]] = set()


async def _create(client: AsyncOpenAI, **kw):
    key = (str(client.base_url), kw["model"])
    if key not in _rejects_reasoning:
        try:
            return await client.chat.completions.create(**kw, extra_body=_NO_REASONING)
        except BadRequestError:
            _rejects_reasoning.add(key)
    return await client.chat.completions.create(**kw)


def _choice(resp):
    """The first choice; some servers answer errors with 200 and no choices."""
    if not getattr(resp, "choices", None):
        err = (getattr(resp, "model_extra", None) or {}).get("error")
        raise RuntimeError(f"Máy chủ mô hình không trả lời: {err or 'phản hồi rỗng'}")
    return resp.choices[0]


async def chat_stream(
    messages: list[dict],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    user: str | None = None,  # noqa: ARG001 - kept for call compatibility
) -> AsyncIterator[str]:
    model = model or await local_models.chat_model()
    if _chatgpt():
        async for t in codex.stream(messages, model):
            yield t
        return
    stream = await _create(
        async_client(), model=model, messages=messages, temperature=temperature, stream=True
    )
    async for event in stream:
        if event.choices and event.choices[0].delta and event.choices[0].delta.content:
            yield event.choices[0].delta.content


async def chat_json(
    messages: list[dict],
    *,
    schema: dict,
    model: str | None = None,
    max_tokens: int = 300,
    timeout: float = 60,
    **_: object,
) -> str:
    """One non-streamed call constrained to `schema` (JSON Schema). Servers without structured
    output get the same request unconstrained; callers parse leniently."""
    model = model or await local_models.chat_model()
    if _chatgpt():
        hint = {
            "role": "system",
            "content": "Reply with JSON only, matching: " + json.dumps(schema),
        }
        return await asyncio.wait_for(codex.complete([*messages, hint], model), timeout)
    client = async_client()
    kw = dict(model=model, messages=messages, temperature=0, max_tokens=max_tokens, timeout=timeout)
    try:
        resp = await _create(
            client,
            **kw,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "result", "strict": True, "schema": schema},
            },
        )
    except BadRequestError:
        resp = await _create(client, **kw)
    return _choice(resp).message.content or ""


async def rerank(query: str, documents: list[str]) -> list[float] | None:
    """Scores from an optional Jina/Cohere-compatible /rerank endpoint, or None."""
    s = _settings()
    if not s.rerank_url:
        return None
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            s.rerank_url,
            headers={"Authorization": f"Bearer {s.llm_api_key}"},
            json={"model": s.rerank_model, "query": query, "documents": documents},
        )
        resp.raise_for_status()
        scores = [0.0] * len(documents)
        for r in resp.json()["results"]:
            scores[r["index"]] = r.get("relevance_score", r.get("score", 0.0))
        return scores
