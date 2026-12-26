"""Tenant-scoped RAG document chunking, deduplication, and Gemini embedding ingestion."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import re
from typing import Any, Protocol, Sequence

from sqlalchemy.orm import Session

from app.core.config import (
    get_embedding_dim,
    get_embedding_model,
)
from app.core.database import set_postgres_tenant_context
from app.core.model_gateway.gateway import get_model_gateway
from app.core.model_gateway.types import EmbeddingRequest, ModelGatewayError
from app.models.models import RagChunk, RagDocument
from app.services.ai_service import GeminiServiceError

DEFAULT_CHUNK_TOKENS = 450
DEFAULT_OVERLAP_TOKENS = 60
_WORDS_PER_TOKEN = 0.75  # Conservative heuristic (~4 chars / 0.75 words per token)


class EmbeddingAdapter(Protocol):
    """Injectable embedding interface so tests run completely offline."""

    @property
    def dimension(self) -> int: ...

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]: ...


class GeminiEmbeddingAdapter:
    """Embedding adapter using ``google-genai`` ``models.embed_content``."""

    def __init__(
        self,
        *,
        model: str | None = None,
        dimension: int | None = None,
        client: Any | None = None,
        clinic_id: int | None = None,
        db: Session | None = None,
        feature_name: str = "rag_embedding",
    ) -> None:
        self._model = model or get_embedding_model()
        self._dimension = dimension if dimension is not None else get_embedding_dim()
        self._client = client
        self._clinic_id = clinic_id
        self._db = db
        self._feature_name = feature_name

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        clinic_id: int | None = None,
        db: Session | None = None,
        feature_name: str | None = None,
    ) -> list[list[float]]:
        if not texts:
            return []
        if self._client is None:
            resolved_clinic_id = clinic_id if clinic_id is not None else (self._clinic_id or 0)
            resolved_db = db if db is not None else self._db
            resolved_feature = feature_name or self._feature_name
            try:
                gw_resp = get_model_gateway().embed_sync(
                    EmbeddingRequest(
                        clinic_id=resolved_clinic_id,
                        feature_name=resolved_feature,
                        texts=list(texts),
                        dimension=self._dimension,
                        model_override=self._model,
                    ),
                    db=resolved_db,
                    commit_ledger=False,
                )
            except ModelGatewayError as exc:
                raise GeminiServiceError(str(exc)) from exc
            for values in gw_resp.vectors:
                validate_embedding_vector(values, self._dimension)
            return gw_resp.vectors

        from google.genai import types

        response = self._client.models.embed_content(
            model=self._model,
            contents=list(texts),
            config=types.EmbedContentConfig(output_dimensionality=self._dimension),
        )
        embeddings = getattr(response, "embeddings", None)
        if not embeddings or len(embeddings) != len(texts):
            raise GeminiServiceError("Embedding provider returned unexpected vector count")

        vectors: list[list[float]] = []
        for item in embeddings:
            values = [float(v) for v in item.values]
            validate_embedding_vector(values, self._dimension)
            vectors.append(values)
        return vectors


def compute_content_hash(content: str) -> str:
    """Return a deterministic SHA-256 hex digest over normalized text."""
    normalized = re.sub(r"\r\n?", "\n", content).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def estimate_token_count(text: str) -> int:
    words = len(text.split())
    if words == 0:
        return 0
    return max(1, math.ceil(words / _WORDS_PER_TOKEN))


def validate_embedding_vector(vector: Sequence[float], expected_dim: int) -> None:
    if len(vector) != expected_dim:
        raise ValueError(f"Expected embedding dimension {expected_dim}, got {len(vector)}")
    if any(not math.isfinite(float(x)) for x in vector):
        raise ValueError("Embedding vector contains non-finite values")


@dataclass(frozen=True)
class TextChunk:
    index: int
    content: str
    content_hash: str
    token_count: int


def chunk_text(
    text: str,
    *,
    chunk_size_tokens: int = DEFAULT_CHUNK_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> list[TextChunk]:
    """Split text into overlapping windows targeting ~400-600 tokens per chunk.

    Splits preferentially along markdown paragraph boundaries before falling back
    to word-window slicing for oversized paragraphs.
    """
    if chunk_size_tokens <= 0:
        raise ValueError("chunk_size_tokens must be positive")
    if overlap_tokens < 0 or overlap_tokens >= chunk_size_tokens:
        raise ValueError("overlap_tokens must be >= 0 and < chunk_size_tokens")

    normalized = re.sub(r"\r\n?", "\n", text).strip()
    if not normalized:
        return []

    max_words = max(1, int(chunk_size_tokens * _WORDS_PER_TOKEN))
    overlap_words = max(0, int(overlap_tokens * _WORDS_PER_TOKEN))
    step_words = max(1, max_words - overlap_words)

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", normalized) if p.strip()]
    units: list[str] = []
    for para in paragraphs:
        words = para.split()
        if len(words) <= max_words:
            units.append(para)
        else:
            for start in range(0, len(words), step_words):
                slice_words = words[start : start + max_words]
                if slice_words:
                    units.append(" ".join(slice_words))
                if start + max_words >= len(words):
                    break

    raw_chunks: list[str] = []
    current_words: list[str] = []
    for unit in units:
        unit_words = unit.split()
        if not current_words:
            current_words = list(unit_words)
            continue
        if len(current_words) + len(unit_words) <= max_words:
            current_words.extend(unit_words)
        else:
            raw_chunks.append(" ".join(current_words))
            carry = current_words[-overlap_words:] if overlap_words > 0 else []
            current_words = carry + unit_words
            while len(current_words) > max_words:
                raw_chunks.append(" ".join(current_words[:max_words]))
                current_words = current_words[step_words:]

    if current_words:
        raw_chunks.append(" ".join(current_words))

    return [
        TextChunk(
            index=idx,
            content=chunk_content,
            content_hash=compute_content_hash(chunk_content),
            token_count=estimate_token_count(chunk_content),
        )
        for idx, chunk_content in enumerate(raw_chunks)
    ]


@dataclass(frozen=True)
class IngestResult:
    document: RagDocument
    chunks_created: int
    deduplicated: bool


def ingest_document(
    db: Session,
    *,
    clinic_id: int,
    source: str,
    title: str,
    content: str,
    embedder: EmbeddingAdapter,
    doc_type: str = "sop",
    version: str = "1.0",
    metadata: dict[str, Any] | None = None,
    chunk_size_tokens: int = DEFAULT_CHUNK_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> IngestResult:
    """Ingest a clinic-scoped document idempotently using SHA-256 content-hash dedup."""
    if isinstance(clinic_id, bool) or not isinstance(clinic_id, int) or clinic_id <= 0:
        raise ValueError("clinic_id must be a positive integer")
    if not source.strip() or not title.strip() or not content.strip():
        raise ValueError("source, title, and content must be non-empty")

    set_postgres_tenant_context(db, clinic_id)
    doc_hash = compute_content_hash(content)

    existing = (
        db.query(RagDocument)
        .filter(
            RagDocument.clinic_id == clinic_id,
            RagDocument.content_hash == doc_hash,
        )
        .first()
    )
    if existing is not None:
        return IngestResult(document=existing, chunks_created=0, deduplicated=True)

    chunks = chunk_text(
        content,
        chunk_size_tokens=chunk_size_tokens,
        overlap_tokens=overlap_tokens,
    )
    expected_dim = get_embedding_dim()
    if embedder.dimension != expected_dim:
        raise ValueError(
            f"Embedder dimension {embedder.dimension} does not match configured EMBEDDING_DIM {expected_dim}"
        )

    if isinstance(embedder, GeminiEmbeddingAdapter):
        vectors = embedder.embed_texts(
            [c.content for c in chunks],
            clinic_id=clinic_id,
            db=db,
            feature_name="rag_ingest",
        )
    else:
        vectors = embedder.embed_texts([c.content for c in chunks])
    if len(vectors) != len(chunks):
        raise ValueError("Embedder returned a different number of vectors than chunks")
    for vec in vectors:
        validate_embedding_vector(vec, expected_dim)

    doc = RagDocument(
        clinic_id=clinic_id,
        source=source.strip()[:500],
        doc_type=doc_type.strip()[:80] or "sop",
        version=version.strip()[:40] or "1.0",
        title=title.strip()[:300],
        content_hash=doc_hash,
        metadata_json=dict(metadata or {}),
    )
    db.add(doc)
    db.flush()

    for chunk, vector in zip(chunks, vectors):
        db.add(
            RagChunk(
                clinic_id=clinic_id,
                document_id=doc.id,
                chunk_index=chunk.index,
                content=chunk.content,
                content_hash=chunk.content_hash,
                token_count=chunk.token_count,
                metadata_json={"source": doc.source, "title": doc.title, "doc_type": doc.doc_type},
                embedding=vector,
            )
        )
    db.flush()
    return IngestResult(document=doc, chunks_created=len(chunks), deduplicated=False)
