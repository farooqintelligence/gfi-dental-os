"""Offline unit tests for Phase B tenant-scoped RAG foundation."""
from __future__ import annotations

import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.core.config import get_embedding_dim
from app.core.database import Base
from app.models.models import Clinic, RagChunk, RagDocument, VerificationStatus
from app.rag.ingest import (
    GeminiEmbeddingAdapter,
    chunk_text,
    compute_content_hash,
    ingest_document,
)
from app.rag.retriever import cosine_similarity, retrieve_similar_chunks
from app.services.ai_service import GeminiServiceError

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_SOP_DIR = REPO_ROOT / "data" / "sample_sops"


class _FakeEmbedder:
    """Deterministic bag-of-keywords fake embedder (zero network calls)."""

    def __init__(self, dimension: int) -> None:
        self._dim = dimension
        self._keywords = [
            "airway",
            "swelling",
            "bleeding",
            "emergency",
            "toothache",
            "sterilization",
            "disinfect",
            "waterlines",
            "spores",
            "barriers",
        ]

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode(self, text: str) -> list[float]:
        lower = text.lower()
        vec = [0.0] * self._dim
        for idx, word in enumerate(self._keywords):
            if word in lower:
                vec[idx] = 1.0
        # Add stable small baseline so zero-keyword texts still have unit norm.
        if all(v == 0.0 for v in vec):
            vec[len(self._keywords)] = 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec]

    def embed_texts(self, texts):
        return [self._encode(t) for t in texts]


class RagFoundationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="gfi-rag-tests-")
        db_path = Path(self._tmpdir.name) / "rag_test.db"
        self.engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        self.db = self.session_factory()

        self.clinic_a = Clinic(
            name="RAG Clinic A",
            license_number="RAGA-0001",
            issuing_council="Test Council",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        self.clinic_b = Clinic(
            name="RAG Clinic B",
            license_number="RAGB-0002",
            issuing_council="Test Council",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        self.db.add_all([self.clinic_a, self.clinic_b])
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self._tmpdir.cleanup()

    def test_chunking_respects_window_overlap_and_dedup_hash(self):
        long_text = "\n\n".join(
            f"Paragraph {i}: " + " ".join(f"word{i}_{j}" for j in range(120))
            for i in range(6)
        )
        chunks = chunk_text(long_text, chunk_size_tokens=450, overlap_tokens=60)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertTrue(all(c.content.strip() for c in chunks))
        self.assertEqual([c.index for c in chunks], list(range(len(chunks))))
        self.assertEqual(
            compute_content_hash("Hello\r\nWorld  "),
            compute_content_hash("Hello\nWorld"),
        )
        with self.assertRaises(ValueError):
            chunk_text("test", chunk_size_tokens=100, overlap_tokens=100)

    def test_gemini_embedding_adapter_uses_verified_signature_and_respects_egress(self):
        dim = get_embedding_dim()
        fake_client = MagicMock()
        fake_client.models.embed_content.return_value = SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.1] * dim)]
        )
        adapter = GeminiEmbeddingAdapter(model="gemini-embedding-001", dimension=dim, client=fake_client)
        vectors = adapter.embed_texts(["synthetic test text"])
        self.assertEqual(len(vectors), 1)
        self.assertEqual(len(vectors[0]), dim)

        call_kwargs = fake_client.models.embed_content.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "gemini-embedding-001")
        self.assertEqual(call_kwargs["contents"], ["synthetic test text"])
        self.assertEqual(call_kwargs["config"].output_dimensionality, dim)

        # Without injected client, egress gate MUST block external calls.
        live_adapter = GeminiEmbeddingAdapter(model="gemini-embedding-001", dimension=dim)
        with patch.dict(os.environ, {"DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "false"}):
            with self.assertRaisesRegex(GeminiServiceError, "data egress is disabled"):
                live_adapter.embed_texts(["blocked"])

    def test_ingest_deduplicates_per_clinic_and_allows_cross_clinic_copy(self):
        embedder = _FakeEmbedder(get_embedding_dim())
        sop_text = (SAMPLE_SOP_DIR / "01_emergency_triage_sop.md").read_text(encoding="utf-8")

        first = ingest_document(
            self.db,
            clinic_id=self.clinic_a.id,
            source="data/sample_sops/01_emergency_triage_sop.md",
            title="Emergency Triage SOP",
            content=sop_text,
            embedder=embedder,
        )
        self.assertFalse(first.deduplicated)
        self.assertGreaterEqual(first.chunks_created, 1)

        duplicate = ingest_document(
            self.db,
            clinic_id=self.clinic_a.id,
            source="data/sample_sops/01_emergency_triage_sop.md",
            title="Emergency Triage SOP",
            content=sop_text,
            embedder=embedder,
        )
        self.assertTrue(duplicate.deduplicated)
        self.assertEqual(duplicate.chunks_created, 0)
        self.assertEqual(duplicate.document.id, first.document.id)

        other_clinic = ingest_document(
            self.db,
            clinic_id=self.clinic_b.id,
            source="data/sample_sops/01_emergency_triage_sop.md",
            title="Emergency Triage SOP",
            content=sop_text,
            embedder=embedder,
        )
        self.assertFalse(other_clinic.deduplicated)
        self.assertNotEqual(other_clinic.document.id, first.document.id)
        self.assertEqual(self.db.query(RagDocument).count(), 2)
        self.assertGreaterEqual(self.db.query(RagChunk).count(), 2)

    def test_retriever_enforces_strict_tenant_isolation_and_ranking(self):
        embedder = _FakeEmbedder(get_embedding_dim())
        triage_sop = (SAMPLE_SOP_DIR / "01_emergency_triage_sop.md").read_text(encoding="utf-8")
        infection_sop = (SAMPLE_SOP_DIR / "02_infection_control_sop.md").read_text(encoding="utf-8")

        ingest_document(
            self.db,
            clinic_id=self.clinic_a.id,
            source="sop-001",
            title="Emergency Triage SOP",
            content=triage_sop,
            embedder=embedder,
        )
        ingest_document(
            self.db,
            clinic_id=self.clinic_b.id,
            source="sop-002",
            title="Infection Control SOP",
            content=infection_sop,
            embedder=embedder,
        )
        self.db.commit()

        # Clinic A querying sterilization/waterlines must NEVER receive Clinic B's doc.
        clinic_a_hits = retrieve_similar_chunks(
            self.db,
            clinic_id=self.clinic_a.id,
            query="sterilization waterlines disinfect spores",
            embedder=embedder,
            top_k=5,
            min_score=0.5,
        )
        self.assertEqual(clinic_a_hits, [])

        # Clinic A querying airway/swelling gets its own SOP.
        triage_hits = retrieve_similar_chunks(
            self.db,
            clinic_id=self.clinic_a.id,
            query="airway swelling bleeding emergency",
            embedder=embedder,
            top_k=3,
        )
        self.assertGreaterEqual(len(triage_hits), 1)
        self.assertTrue(all(h.clinic_id == self.clinic_a.id for h in triage_hits))
        self.assertEqual(triage_hits[0].source, "sop-001")

        # Clinic B gets its own infection control SOP.
        clinic_b_hits = retrieve_similar_chunks(
            self.db,
            clinic_id=self.clinic_b.id,
            query="sterilization waterlines disinfect barriers",
            embedder=embedder,
            top_k=3,
        )
        self.assertGreaterEqual(len(clinic_b_hits), 1)
        self.assertTrue(all(h.clinic_id == self.clinic_b.id for h in clinic_b_hits))
        self.assertEqual(clinic_b_hits[0].source, "sop-002")

        # Pure-Python cosine helper sanity
        self.assertAlmostEqual(cosine_similarity([1.0, 0.0], [1.0, 0.0]), 1.0)
        self.assertAlmostEqual(cosine_similarity([1.0, 0.0], [0.0, 1.0]), 0.0)

        # Invalid dimension rejected
        bad_embedder = _FakeEmbedder(get_embedding_dim() - 1)
        with self.assertRaises(ValueError):
            retrieve_similar_chunks(
                self.db,
                clinic_id=self.clinic_a.id,
                query="airway",
                embedder=bad_embedder,
            )

    def test_alembic_rag_migration_sqlite_and_offline_postgres_rls(self):
        with tempfile.TemporaryDirectory(prefix="gfi-rag-alembic-") as tmpdir:
            db_path = Path(tmpdir) / "rag_mig.db"
            sqlite_url = f"sqlite:///{db_path}"
            env = os.environ.copy()
            env["APP_ENV"] = "test"
            env["DATABASE_URL"] = sqlite_url
            env["GFI_INIT_DATABASE"] = "false"

            up = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(up.returncode, 0, msg=up.stderr + up.stdout)

            eng = create_engine(sqlite_url)
            try:
                tables = set(inspect(eng).get_table_names())
                self.assertIn("rag_documents", tables)
                self.assertIn("rag_chunks", tables)
            finally:
                eng.dispose()

            pg_env = os.environ.copy()
            pg_env["APP_ENV"] = "test"
            pg_env["DATABASE_URL"] = "postgresql+psycopg://offline_user:offline_pass@localhost:5432/gfi_offline"
            pg_env["GFI_INIT_DATABASE"] = "false"
            pg_env["EMBEDDING_DIM"] = "768"

            sql_proc = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
                cwd=REPO_ROOT,
                env=pg_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(sql_proc.returncode, 0, msg=sql_proc.stderr + sql_proc.stdout)
            sql = sql_proc.stdout
            self.assertIn("CREATE EXTENSION IF NOT EXISTS vector", sql)
            self.assertNotIn("with schema extensions", sql.lower())
            self.assertNotIn("pg_namespace", sql.lower())
            self.assertIn("CREATE TABLE rag_documents", sql)
            self.assertIn("CREATE TABLE rag_chunks", sql)
            self.assertIn("VECTOR(768)", sql.upper())
            self.assertIn("JSONB", sql)
            self.assertIn("ALTER TABLE rag_documents ENABLE ROW LEVEL SECURITY", sql)
            self.assertIn("ALTER TABLE rag_documents FORCE ROW LEVEL SECURITY", sql)
            self.assertIn("CREATE POLICY clinic_isolation_rag_documents ON rag_documents", sql)
            self.assertIn("ALTER TABLE rag_chunks ENABLE ROW LEVEL SECURITY", sql)
            self.assertIn("ALTER TABLE rag_chunks FORCE ROW LEVEL SECURITY", sql)
            self.assertIn("CREATE POLICY clinic_isolation_rag_chunks ON rag_chunks", sql)
            self.assertIn("NULLIF(current_setting('app.current_clinic_id', true), '')::integer", sql)
            self.assertNotIn(";;", sql)
