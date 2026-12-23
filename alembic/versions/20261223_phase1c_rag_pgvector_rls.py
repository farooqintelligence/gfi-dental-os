"""Add tenant-scoped RAG tables (rag_documents, rag_chunks) with pgvector and RLS.

Revision ID: 20261223_phase1c_rag_pgvector_rls
Revises: 20261222_phase1b_outbox_and_rls
Create Date: 2026-12-23

Notes:
- Embedding dimension is read dynamically from ``EMBEDDING_DIM`` (default 768 for
  ``gemini-embedding-001`` with ``output_dimensionality``).
- On the target PostgreSQL/Supabase deployment, pgvector extension ``vector``
  is installed in schema ``public`` (not ``extensions``). Use standard
  ``CREATE EXTENSION IF NOT EXISTS vector`` and ``vector(N)`` / ``public.vector`` syntax;
  do not emit ``WITH SCHEMA extensions``.
- RLS uses the exact Phase 1B GUC ``app.current_clinic_id`` (``INTEGER`` column type)
  with fail-closed ``USING`` and ``WITH CHECK`` policies.
- Live enforcement requires connecting FastAPI as a non-owner, ``NOBYPASSRLS`` role.
"""

from typing import Sequence, Union

from alembic import op
from pgvector.sqlalchemy import Vector as PgVector
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.core.config import get_embedding_dim


revision: str = "20261223_phase1c_rag_pgvector_rls"
down_revision: Union[str, None] = "20261222_phase1b_outbox_and_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RLS_EXPRESSION = "NULLIF(current_setting('app.current_clinic_id', true), '')::integer"
RAG_TABLES: tuple[str, ...] = ("rag_documents", "rag_chunks")


def upgrade() -> None:
    embedding_dim = get_embedding_dim()
    is_postgres = op.get_bind().dialect.name == "postgresql"

    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "rag_documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=500), nullable=False),
        sa.Column("doc_type", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "metadata_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "content_hash", name="uq_rag_documents_clinic_content_hash"),
        sa.UniqueConstraint("id", "clinic_id", name="uq_rag_documents_id_clinic"),
    )
    op.create_index("ix_rag_documents_id", "rag_documents", ["id"], unique=False)
    op.create_index("ix_rag_documents_clinic_id", "rag_documents", ["clinic_id"], unique=False)
    op.create_index("ix_rag_documents_doc_type", "rag_documents", ["doc_type"], unique=False)
    op.create_index("ix_rag_documents_content_hash", "rag_documents", ["content_hash"], unique=False)
    op.create_index("ix_rag_documents_created_at", "rag_documents", ["created_at"], unique=False)

    embedding_col_type = sa.JSON().with_variant(PgVector(embedding_dim), "postgresql")
    op.create_table(
        "rag_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column(
            "metadata_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("embedding", embedding_col_type, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["document_id"], ["rag_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "document_id", "chunk_index", name="uq_rag_chunks_clinic_doc_idx"),
    )
    op.create_index("ix_rag_chunks_id", "rag_chunks", ["id"], unique=False)
    op.create_index("ix_rag_chunks_clinic_id", "rag_chunks", ["clinic_id"], unique=False)
    op.create_index("ix_rag_chunks_document_id", "rag_chunks", ["document_id"], unique=False)
    op.create_index("ix_rag_chunks_content_hash", "rag_chunks", ["content_hash"], unique=False)
    op.create_index("ix_rag_chunks_created_at", "rag_chunks", ["created_at"], unique=False)
    op.create_index(
        "ix_rag_chunks_clinic_id_document_id",
        "rag_chunks",
        ["clinic_id", "document_id"],
        unique=False,
    )

    if is_postgres:
        for table_name in RAG_TABLES:
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
            op.execute(
                f"CREATE POLICY {policy_name} ON {table_name} "
                f"USING (clinic_id = {RLS_EXPRESSION}) "
                f"WITH CHECK (clinic_id = {RLS_EXPRESSION})"
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table_name in reversed(RAG_TABLES):
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
            op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")

    op.drop_index("ix_rag_chunks_clinic_id_document_id", table_name="rag_chunks")
    op.drop_index("ix_rag_chunks_created_at", table_name="rag_chunks")
    op.drop_index("ix_rag_chunks_content_hash", table_name="rag_chunks")
    op.drop_index("ix_rag_chunks_document_id", table_name="rag_chunks")
    op.drop_index("ix_rag_chunks_clinic_id", table_name="rag_chunks")
    op.drop_index("ix_rag_chunks_id", table_name="rag_chunks")
    op.drop_table("rag_chunks")

    op.drop_index("ix_rag_documents_created_at", table_name="rag_documents")
    op.drop_index("ix_rag_documents_content_hash", table_name="rag_documents")
    op.drop_index("ix_rag_documents_doc_type", table_name="rag_documents")
    op.drop_index("ix_rag_documents_clinic_id", table_name="rag_documents")
    op.drop_index("ix_rag_documents_id", table_name="rag_documents")
    op.drop_table("rag_documents")
