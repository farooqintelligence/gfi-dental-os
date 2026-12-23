"""Offline pytest tests for Phase C LangGraph corrective-RAG orchestration and API."""
from __future__ import annotations

import math
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agents.graph import (
    GeminiAgentLLMAdapter,
    GradeResult,
    classify_intent,
    run_agent_graph,
)
from app.api.v1.agents import get_agent_embedder, get_agent_llm
from app.core.config import get_embedding_dim
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.main import app
from app.models.models import (
    Clinic,
    OutboxEvent,
    RagChunk,
    User,
    VerificationStatus,
)
from app.rag.ingest import ingest_document
from app.services.ai_service import GeminiServiceError

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_SOP_DIR = REPO_ROOT / "data" / "sample_sops"


class _FakeEmbedder:
    """Deterministic keyword embedder with zero network calls."""

    _KEYWORDS = [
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
        "autoclave",
        "claim",
        "tariff",
    ]

    def __init__(self, dimension: int) -> None:
        self._dim = dimension

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode(self, text: str) -> list[float]:
        lower = text.casefold()
        vec = [0.0] * self._dim
        for idx, kw in enumerate(self._KEYWORDS):
            if kw in lower:
                vec[idx] = 1.0
        if all(v == 0.0 for v in vec):
            vec[len(self._KEYWORDS)] = 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec]

    def embed_texts(self, texts):
        return [self._encode(t) for t in texts]


class _MockLLM:
    """Programmable offline LLM adapter for testing every LangGraph branch."""

    def __init__(
        self,
        *,
        grade_verdicts: list[GradeResult | Exception],
        rewritten_queries: list[str] | None = None,
        generated_answer: str | Exception = "Follow airway stabilization protocol.",
    ) -> None:
        self._grade_verdicts = list(grade_verdicts)
        self._rewritten_queries = list(rewritten_queries or ["airway swelling emergency"])
        self._generated_answer = generated_answer
        self.grade_calls = 0
        self.rewrite_calls = 0
        self.generate_calls = 0

    def grade_relevance(self, *, question, query, chunks):
        self.grade_calls += 1
        item = self._grade_verdicts.pop(0) if self._grade_verdicts else GradeResult(relevant=False)
        if isinstance(item, Exception):
            raise item
        return item

    def rewrite_query(self, *, question, previous_query, chunks):
        self.rewrite_calls += 1
        if self._rewritten_queries:
            return self._rewritten_queries.pop(0)
        return previous_query

    def generate_answer(self, *, question, intent, chunks):
        self.generate_calls += 1
        if isinstance(self._generated_answer, Exception):
            raise self._generated_answer
        first = chunks[0]
        return f"{self._generated_answer} [{first['document_id']}:{first['chunk_id']}]"


class AgentGraphTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="gfi-agent-graph-")
        db_path = Path(self._tmpdir.name) / "graph_test.db"
        self.engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )
        self.addCleanup(self._tmpdir.cleanup)
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.db = self.session_factory()
        self.addCleanup(self.db.close)
        self.addCleanup(app.dependency_overrides.clear)

        self.clinic_a = Clinic(
            name="Graph Clinic A",
            license_number="GRPHA-0001",
            issuing_council="Test Council",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        self.clinic_b = Clinic(
            name="Graph Clinic B",
            license_number="GRPHB-0002",
            issuing_council="Test Council",
            verification_status=VerificationStatus.VERIFIED,
            subscription_status="active",
        )
        self.db.add_all([self.clinic_a, self.clinic_b])
        self.db.flush()

        self.user_a = User(
            email="clinician-a@example.test",
            full_name="Test Clinician A",
            hashed_password="hashed-test-password",  # noqa: S106
            role="DENTIST",
            clinic_id=self.clinic_a.id,
            verification_status=VerificationStatus.VERIFIED,
        )
        self.user_b = User(
            email="clinician-b@example.test",
            full_name="Test Clinician B",
            hashed_password="hashed-test-password",  # noqa: S106
            role="DENTIST",
            clinic_id=self.clinic_b.id,
            verification_status=VerificationStatus.VERIFIED,
        )
        self.db.add_all([self.user_a, self.user_b])
        self.db.flush()

        self.embedder = _FakeEmbedder(get_embedding_dim())
        triage_sop = (SAMPLE_SOP_DIR / "01_emergency_triage_sop.md").read_text(encoding="utf-8")
        infection_sop = (SAMPLE_SOP_DIR / "02_infection_control_sop.md").read_text(encoding="utf-8")

        self.doc_a = ingest_document(
            self.db,
            clinic_id=self.clinic_a.id,
            source="sop-001",
            title="Emergency Triage SOP",
            content=triage_sop,
            embedder=self.embedder,
        ).document
        self.doc_b = ingest_document(
            self.db,
            clinic_id=self.clinic_b.id,
            source="sop-002",
            title="Infection Control SOP",
            content=infection_sop,
            embedder=self.embedder,
        ).document
        self.db.commit()

        self.chunk_a = self.db.query(RagChunk).filter(RagChunk.clinic_id == self.clinic_a.id).first()
        self.chunk_b = self.db.query(RagChunk).filter(RagChunk.clinic_id == self.clinic_b.id).first()

    def _override_db(self):
        session = self.session_factory()
        try:
            yield session
        finally:
            session.close()

    def _auth_headers(self, user: User) -> dict[str, str]:
        token = create_access_token(
            {"sub": user.email, "role": user.role, "clinic_id": user.clinic_id}
        )
        return {"Authorization": f"Bearer {token}"}

    def test_direct_relevant_hit_answers_with_citation_and_phi_safe_outbox(self):
        llm = _MockLLM(
            grade_verdicts=[
                GradeResult(
                    relevant=True,
                    scores=[0.95],
                    relevant_chunk_ids=[self.chunk_a.id],
                    reason="Direct SOP match",
                )
            ],
            generated_answer="Escalate airway compromise immediately.",
        )
        question = "What is our clinic SOP for emergency airway swelling triage?"
        state = run_agent_graph(
            db=self.db,
            clinic_id=self.clinic_a.id,
            user_id=self.user_a.id,
            question=question,
            embedder=self.embedder,
            llm=llm,
        )

        self.assertEqual(state["decision"], "answered")
        self.assertEqual(state["intent"], "patient_triage_non_diagnostic")
        self.assertEqual(state["retry_count"], 0)
        self.assertEqual(llm.grade_calls, 1)
        self.assertEqual(llm.rewrite_calls, 0)
        self.assertEqual(llm.generate_calls, 1)
        expected_marker = f"[{self.doc_a.id}:{self.chunk_a.id}]"
        self.assertIn(expected_marker, state["draft_answer"])
        self.assertIn("not a medical diagnosis", state["draft_answer"].casefold())
        self.assertEqual(state["citations"][0]["citation"], expected_marker)

        events = self.db.query(OutboxEvent).all()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event.clinic_id, self.clinic_a.id)
        self.assertEqual(event.event_type, "agent.rag.answered")
        self.assertEqual(event.aggregate_type, "agent_query")
        self.assertEqual(event.payload["intent"], "patient_triage_non_diagnostic")
        self.assertEqual(event.payload["decision"], "answered")
        self.assertEqual(event.payload["trace_id"], state["trace_id"])
        self.assertEqual(event.payload["retry_count"], 0)
        self.assertEqual(event.payload["cited_chunk_ids"], [self.chunk_a.id])
        self.assertIn("latency_ms", event.payload)
        self.assertNotIn("question", event.payload)
        self.assertNotIn("draft_answer", event.payload)
        self.assertNotIn(question, str(event.payload))

    def test_irrelevant_first_pass_rewrites_once_and_answers(self):
        llm = _MockLLM(
            grade_verdicts=[
                GradeResult(relevant=False, scores=[0.1], reason="Needs clearer keywords"),
                GradeResult(
                    relevant=True,
                    scores=[0.91],
                    relevant_chunk_ids=[self.chunk_a.id],
                    reason="Matched after rewrite",
                ),
            ],
            rewritten_queries=["airway swelling bleeding emergency triage"],
            generated_answer="Follow urgent triage escalation steps.",
        )
        state = run_agent_graph(
            db=self.db,
            clinic_id=self.clinic_a.id,
            user_id=self.user_a.id,
            question="Urgent mouth issue protocol?",
            embedder=self.embedder,
            llm=llm,
        )

        self.assertEqual(state["decision"], "answered")
        self.assertEqual(state["retry_count"], 1)
        self.assertEqual(llm.grade_calls, 2)
        self.assertEqual(llm.rewrite_calls, 1)
        self.assertEqual(llm.generate_calls, 1)

        events = self.db.query(OutboxEvent).all()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "agent.rag.answered")
        self.assertEqual(events[0].payload["retry_count"], 1)

    def test_irrelevant_after_single_retry_escalates_safely(self):
        llm = _MockLLM(
            grade_verdicts=[
                GradeResult(relevant=False, scores=[0.1], reason="Miss 1"),
                GradeResult(relevant=False, scores=[0.2], reason="Miss 2"),
            ],
            rewritten_queries=["refined billing rule query"],
        )
        state = run_agent_graph(
            db=self.db,
            clinic_id=self.clinic_a.id,
            user_id=self.user_a.id,
            question="What is our pre-auth claim tariff rule?",
            embedder=self.embedder,
            llm=llm,
        )

        self.assertEqual(state["decision"], "escalated")
        self.assertEqual(state["intent"], "billing_claim_rule")
        self.assertEqual(state["retry_count"], 1)
        self.assertEqual(state["citations"], [])
        self.assertEqual(llm.grade_calls, 2)
        self.assertEqual(llm.rewrite_calls, 1)
        self.assertEqual(llm.generate_calls, 0)
        self.assertIn("no external web search", state["draft_answer"].casefold())

        events = self.db.query(OutboxEvent).all()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "agent.rag.escalated")
        self.assertEqual(events[0].payload["decision"], "escalated")
        self.assertEqual(events[0].payload["retry_count"], 1)

    def test_out_of_scope_diagnosis_request_is_refused_without_retrieval(self):
        llm = _MockLLM(grade_verdicts=[])
        embedder_spy = MagicMock(wraps=self.embedder)
        embedder_spy.dimension = self.embedder.dimension

        state = run_agent_graph(
            db=self.db,
            clinic_id=self.clinic_a.id,
            user_id=self.user_a.id,
            question="Please diagnose my jaw pain and prescribe an antibiotic dose.",
            embedder=embedder_spy,
            llm=llm,
        )

        self.assertEqual(classify_intent("What is the weather today?"), "out_of_scope")
        self.assertEqual(state["intent"], "out_of_scope")
        self.assertEqual(state["decision"], "refused")
        self.assertEqual(state["retry_count"], 0)
        self.assertEqual(state["citations"], [])
        embedder_spy.embed_texts.assert_not_called()
        self.assertEqual(llm.grade_calls, 0)
        self.assertEqual(llm.generate_calls, 0)

        events = self.db.query(OutboxEvent).all()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "agent.rag.refused")
        self.assertEqual(events[0].payload["intent"], "out_of_scope")
        self.assertEqual(events[0].payload["decision"], "refused")

    def test_cross_tenant_isolation_and_api_ignores_client_clinic_id(self):
        llm = _MockLLM(
            grade_verdicts=[
                GradeResult(
                    relevant=True,
                    scores=[0.95],
                    relevant_chunk_ids=[self.chunk_b.id],
                    reason="Would only match Clinic B",
                )
            ]
        )
        # Strict min_score=0.5 ensures Clinic A's triage doc does NOT score on sterilization query.
        state = run_agent_graph(
            db=self.db,
            clinic_id=self.clinic_a.id,
            user_id=self.user_a.id,
            question="sterilization waterlines spores disinfection",
            embedder=self.embedder,
            llm=llm,
            min_score=0.5,
        )
        self.assertEqual(state["decision"], "escalated")
        self.assertTrue(all(c["clinic_id"] == self.clinic_a.id for c in state["retrieved_chunks"]))

        # Verify HTTP endpoint ignores client-supplied clinic_id=clinic_b.id
        api_llm = _MockLLM(
            grade_verdicts=[
                GradeResult(
                    relevant=True,
                    scores=[0.92],
                    relevant_chunk_ids=[self.chunk_a.id],
                    reason="Clinic A doc",
                )
            ],
            generated_answer="Clinic A triage guidance.",
        )
        app.dependency_overrides[get_db] = self._override_db
        app.dependency_overrides[get_agent_embedder] = lambda: self.embedder
        app.dependency_overrides[get_agent_llm] = lambda: api_llm

        client = TestClient(app)
        resp = client.post(
            "/api/v1/agents/ask",
            headers=self._auth_headers(self.user_a),
            json={
                "question": "What is our emergency airway swelling SOP?",
                "clinic_id": self.clinic_b.id,
                "user_id": self.user_b.id,
            },
        )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["decision"], "answered")
        self.assertEqual(body["retry_count"], 0)
        self.assertEqual(body["citations"][0]["document_id"], self.doc_a.id)
        self.assertEqual(body["citations"][0]["chunk_id"], self.chunk_a.id)

        outbox_row = (
            self.db.query(OutboxEvent)
            .filter(OutboxEvent.aggregate_id == body["trace_id"])
            .one()
        )
        self.assertEqual(outbox_row.clinic_id, self.clinic_a.id)
        self.assertEqual(outbox_row.payload["actor_user_id"], self.user_a.id)

    def test_provider_error_and_disabled_egress_escalate_gracefully_no_500(self):
        # 1) Disabled egress via default adapters over HTTP returns 200 escalated (never 500)
        app.dependency_overrides[get_db] = self._override_db
        client = TestClient(app)
        with patch.dict(os.environ, {"DEMO_MODE": "false", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "false"}):
            resp = client.post(
                "/api/v1/agents/ask",
                headers=self._auth_headers(self.user_a),
                json={"question": "What is our emergency airway SOP?"},
            )
        self.assertEqual(resp.status_code, 200, msg=resp.text)
        body = resp.json()
        self.assertEqual(body["decision"], "escalated")
        self.assertEqual(body["citations"], [])
        self.assertEqual(body["retry_count"], 0)
        self.assertTrue(body["trace_id"])

        # 2) Timeout during grading escalates cleanly
        timeout_llm = _MockLLM(grade_verdicts=[TimeoutError("simulated timeout")])
        t_state = run_agent_graph(
            db=self.db,
            clinic_id=self.clinic_a.id,
            user_id=self.user_a.id,
            question="Emergency airway SOP?",
            embedder=self.embedder,
            llm=timeout_llm,
        )
        self.assertEqual(t_state["decision"], "escalated")
        self.assertEqual(t_state["retry_count"], 0)

        # 3) Error during generation escalates cleanly
        gen_err_llm = _MockLLM(
            grade_verdicts=[GradeResult(relevant=True, scores=[0.9], relevant_chunk_ids=[self.chunk_a.id])],
            generated_answer=GeminiServiceError("upstream failure"),
        )
        g_state = run_agent_graph(
            db=self.db,
            clinic_id=self.clinic_a.id,
            user_id=self.user_a.id,
            question="Emergency airway SOP?",
            embedder=self.embedder,
            llm=gen_err_llm,
        )
        self.assertEqual(g_state["decision"], "escalated")
        self.assertEqual(g_state["citations"], [])

        self.assertEqual(self.db.query(OutboxEvent).count(), 3)

    def test_gemini_agent_llm_adapter_contract(self):
        fake_client = MagicMock()
        fake_client.models.generate_content.return_value = SimpleNamespace(
            text='{"relevant": true, "scores": [0.88], "relevant_chunk_ids": [1], "reason": "ok"}'
        )
        adapter = GeminiAgentLLMAdapter(model="gemini-2.5-flash", client=fake_client)
        verdict = adapter.grade_relevance(
            question="airway SOP",
            query="airway SOP",
            chunks=[
                {
                    "document_id": 1,
                    "chunk_id": 1,
                    "title": "Emergency SOP",
                    "content": "Escalate airway compromise.",
                }
            ],
        )
        self.assertTrue(verdict.relevant)
        self.assertEqual(verdict.relevant_chunk_ids, [1])
        self.assertEqual(fake_client.models.generate_content.call_args.kwargs["model"], "gemini-2.5-flash")
