"""Tenant-scoped RAG ingestion and retrieval package for GFI Dental OS."""
from app.rag.ingest import (
    EmbeddingAdapter,
    GeminiEmbeddingAdapter,
    chunk_text,
    compute_content_hash,
    ingest_document,
)
from app.rag.retriever import RetrievedChunk, cosine_similarity, retrieve_similar_chunks

__all__ = [
    "EmbeddingAdapter",
    "GeminiEmbeddingAdapter",
    "RetrievedChunk",
    "chunk_text",
    "compute_content_hash",
    "cosine_similarity",
    "ingest_document",
    "retrieve_similar_chunks",
]
