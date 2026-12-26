"""Tenant-scoped cosine similarity retriever (pgvector ``<=>`` on Postgres, Python fallback on SQLite)."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

from sqlalchemy.orm import Session

from app.core.config import get_embedding_dim
from app.core.database import set_postgres_tenant_context
from app.models.models import RagChunk, RagDocument
from app.rag.ingest import EmbeddingAdapter, validate_embedding_vector


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    document_id: int
    clinic_id: int
    source: str
    title: str
    doc_type: str
    version: str
    content: str
    score: float
    metadata: dict[str, Any]


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute cosine similarity in pure Python for SQLite offline tests."""
    if len(a) != len(b):
        raise ValueError(f"Vector dimension mismatch: {len(a)} vs {len(b)}")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def retrieve_similar_chunks(
    db: Session,
    *,
    clinic_id: int,
    query: str,
    embedder: EmbeddingAdapter,
    top_k: int = 5,
    min_score: float = 0.0,
) -> list[RetrievedChunk]:
    """Retrieve top-k chunks strictly scoped to the verified ``clinic_id``."""
    if isinstance(clinic_id, bool) or not isinstance(clinic_id, int) or clinic_id <= 0:
        raise ValueError("clinic_id must be a positive integer")
    if top_k <= 0 or top_k > 50:
        raise ValueError("top_k must be between 1 and 50")
    cleaned_query = query.strip()
    if not cleaned_query:
        return []

    expected_dim = get_embedding_dim()
    if embedder.dimension != expected_dim:
        raise ValueError(
            f"Embedder dimension {embedder.dimension} does not match configured EMBEDDING_DIM {expected_dim}"
        )

    set_postgres_tenant_context(db, clinic_id)
    from app.rag.ingest import GeminiEmbeddingAdapter

    if isinstance(embedder, GeminiEmbeddingAdapter):
        query_vectors = embedder.embed_texts(
            [cleaned_query],
            clinic_id=clinic_id,
            db=db,
            feature_name="rag_retrieve",
        )
    else:
        query_vectors = embedder.embed_texts([cleaned_query])
    if len(query_vectors) != 1:
        raise ValueError("Embedder must return exactly one vector for query")
    query_vec = query_vectors[0]
    validate_embedding_vector(query_vec, expected_dim)

    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else "sqlite"

    if dialect_name == "postgresql":
        # Native pgvector cosine distance (`<=>`): similarity = 1 - distance
        distance_expr = RagChunk.embedding.cosine_distance(query_vec)
        rows = (
            db.query(RagChunk, RagDocument, distance_expr.label("distance"))
            .join(RagDocument, RagDocument.id == RagChunk.document_id)
            .filter(
                RagChunk.clinic_id == clinic_id,
                RagDocument.clinic_id == clinic_id,
            )
            .order_by(distance_expr.asc())
            .limit(top_k)
            .all()
        )
        results: list[RetrievedChunk] = []
        for chunk, doc, distance in rows:
            score = 1.0 - float(distance)
            if score < min_score:
                continue
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    clinic_id=chunk.clinic_id,
                    source=doc.source,
                    title=doc.title,
                    doc_type=doc.doc_type,
                    version=doc.version,
                    content=chunk.content,
                    score=score,
                    metadata=dict(chunk.metadata_json or {}),
                )
            )
        return results

    # SQLite offline fallback: tenant-filtered SQL fetch + pure-Python cosine ranking.
    rows = (
        db.query(RagChunk, RagDocument)
        .join(RagDocument, RagDocument.id == RagChunk.document_id)
        .filter(
            RagChunk.clinic_id == clinic_id,
            RagDocument.clinic_id == clinic_id,
        )
        .all()
    )
    scored: list[RetrievedChunk] = []
    for chunk, doc in rows:
        score = cosine_similarity(query_vec, chunk.embedding)
        if score < min_score:
            continue
        scored.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=doc.id,
                clinic_id=chunk.clinic_id,
                source=doc.source,
                title=doc.title,
                doc_type=doc.doc_type,
                version=doc.version,
                content=chunk.content,
                score=score,
                metadata=dict(chunk.metadata_json or {}),
            )
        )
    scored.sort(key=lambda item: item.score, reverse=True)
    return scored[:top_k]
