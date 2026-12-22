"""Hybrid retrieval: vector (HNSW on halfvec) + IDF-weighted full text, fused with RRF."""

import math
import re
import uuid
from dataclasses import dataclass

from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.config import get_settings

RRF_K = 60
_TOKEN = re.compile(r"\w+", re.UNICODE)

# Question words and fillers (Vietnamese syllables + English) that carry no topic.
STOPWORDS = frozenset(
    """
    làm thế nào để như sao gì là của và các những cho với trong khi thì này đó được có không
    tôi bạn mình hãy giúp vào ra lên xuống ở tại về theo từ một hay hoặc nếu cần muốn phải nên
    cách bao nhiêu đâu ai nhé ạ vậy thế
    how to the a an what is are in of and do does i you can for on with which where when why
    """.split()
)


@dataclass
class Hit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    collection_id: uuid.UUID
    ord: int
    title: str
    content: str
    meta: dict
    document_title: str
    filename: str
    score: float


def query_terms(q: str) -> list[str]:
    """tsquery terms: adjacent pairs as phrases (Vietnamese words are two or three syllables,
    "đăng <-> nhập"), then single words/syllables; stopwords and duplicates removed."""
    tokens = [t.lower() for t in _TOKEN.findall(q) if len(t) > 1]
    words = [t for t in tokens if t not in STOPWORDS] or tokens
    pairs = [
        f"{a} <-> {b}"
        for a, b in zip(tokens, tokens[1:], strict=False)
        if a != b and a not in STOPWORDS and b not in STOPWORDS
    ]
    return list(dict.fromkeys([*pairs, *words]))[:48]


def idf_weights(df: dict[str, int], total: int) -> dict[str, float]:
    """BM25 idf per term. ts_rank has none: without it the product name, present in every
    chunk of its own manual, outweighs the one word that matters."""
    return {t: math.log(1 + (total - n + 0.5) / (n + 0.5)) for t, n in df.items() if n > 0}


_DF_SQL = text(
    """
    SELECT t, (SELECT count(*) FROM chunks c
               WHERE c.collection_id = ANY(:cids) AND c.tsv @@ to_tsquery('simple', unaccent(t)))
    FROM unnest(CAST(:terms AS text[])) t
    UNION ALL
    SELECT '', count(*) FROM chunks c WHERE c.collection_id = ANY(:cids)
    """
).bindparams(bindparam("cids", type_=ARRAY(UUID(as_uuid=True))))


async def term_weights(
    session: AsyncSession, q: str, collection_ids: list[uuid.UUID]
) -> dict[str, float]:
    terms = query_terms(q)
    if not terms:
        return {}
    rows = (await session.execute(_DF_SQL, {"terms": terms, "cids": collection_ids})).all()
    total = next(n for t, n in rows if t == "")
    return idf_weights({t: n for t, n in rows if t}, total)


_SQL = text(
    """
    WITH vec AS (
        SELECT c.id, row_number() OVER (ORDER BY c.embedding <=> :qvec) AS r
        FROM chunks c
        WHERE c.collection_id = ANY(:cids)
        ORDER BY c.embedding <=> :qvec
        LIMIT :n
    ),
    terms AS (
        SELECT to_tsquery('simple', unaccent(t)) AS q, w
        FROM unnest(CAST(:terms AS text[]), CAST(:weights AS float8[])) AS x(t, w)
    ),
    fts_scored AS (
        SELECT c.id, sum(terms.w * ts_rank_cd(c.tsv, terms.q, 1)) AS s
        FROM chunks c JOIN terms ON c.tsv @@ terms.q
        WHERE c.collection_id = ANY(:cids)
        GROUP BY c.id
        ORDER BY s DESC
        LIMIT :n
    ),
    fts AS (SELECT id, row_number() OVER (ORDER BY s DESC) AS r FROM fts_scored),
    fused AS (
        SELECT id, sum(1.0 / (:rrf + r)) AS score
        FROM (SELECT * FROM vec UNION ALL SELECT * FROM fts) u
        GROUP BY id
    )
    SELECT c.id AS chunk_id, c.document_id, c.collection_id, c.ord, c.title, c.content, c.meta,
           d.title AS document_title, d.filename, f.score
    FROM fused f
    JOIN chunks c ON c.id = f.id
    JOIN documents d ON d.id = c.document_id
    ORDER BY f.score DESC
    LIMIT :n
    """
).bindparams(
    bindparam("qvec", type_=HALFVEC(get_settings().embedding_dim)),
    bindparam("cids", type_=ARRAY(UUID(as_uuid=True))),
)


async def search(
    session: AsyncSession, query: str, collection_ids: list[uuid.UUID], k: int | None = None
) -> list[Hit]:
    s = get_settings()
    k = k or s.retrieval_top_k
    if not collection_ids or not query.strip():
        return []
    qvec = (await llm.embed([query], query=True))[0]
    weights = await term_weights(session, query, collection_ids)
    # Let the HNSW scan keep going when the collection filter removes candidates.
    await session.execute(text("SET LOCAL hnsw.ef_search = 100"))
    await session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    rows = (
        await session.execute(
            _SQL,
            {
                "qvec": qvec,
                "cids": collection_ids,
                "terms": list(weights),
                "weights": list(weights.values()),
                "n": s.retrieval_candidates,
                "rrf": RRF_K,
            },
        )
    ).all()
    hits = [Hit(**row._mapping) for row in rows]

    scores = await llm.rerank(query, [f"{h.title}\n{h.content}" for h in hits]) if hits else None
    if scores is not None:
        for h, sc in zip(hits, scores, strict=True):
            h.score = sc
        hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:k]
