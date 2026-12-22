"""Deterministic offline agent evaluation & security harness (no external AI calls)."""
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("ALLOW_EXTERNAL_AI_DATA_EGRESS", "false")

from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from app.core.agent_supervisor import AgentSupervisorError, RedisContextStore
from app.services.ecah_service import (
    AuditOutput,
    ConsultOutput,
    ECAHMultiAgentMesh,
    EmergencyOutput,
    HandoverOutput,
)
from app.workforce.database import create_workforce_engine
from app.workforce.models import (
    WorkforceAgent,
    WorkforceAgentPermission,
    WorkforceApproval,
    WorkforceBase,
    WorkforceTask,
)
from app.workforce.worker import WorkforceWorker


class _FakeAsyncRedis:
    def __init__(self):
        self.store: dict[str, bytes] = {}

    async def set(self, key: str, value: bytes, ex: int | None = None):
        self.store[key] = value

    async def get(self, key: str) -> bytes | None:
        return self.store.get(key)

    async def delete(self, key: str):
        self.store.pop(key, None)


class AgentEvaluationHarnessTests(unittest.IsolatedAsyncioTestCase):
    def test_golden_triage_cases_classify_safety_severity_and_label_engine(self):
        with patch.dict(os.environ, {"DEMO_MODE": "true", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "false"}):
            mesh = ECAHMultiAgentMesh(api_key="")
            cases = [
                ("Difficulty breathing and spreading facial swelling after tooth pain", "Red"),
                ("Severe throbbing night pain in lower molar with abscess", "Yellow"),
                ("Routine cleaning inquiry and mild sensitivity to cold water", "Green"),
            ]
            for symptoms, expected_level in cases:
                result = mesh._fallback_emergency_triage(symptoms)
                self.assertEqual(result["triage_level"], expected_level, msg=f"Case failed: {symptoms}")
                self.assertIn("simulated fallback", result["engine"])
                self.assertNotIn("gemini-2.5", result["engine"].lower())

    def test_golden_compliance_screening_detects_synthetic_pii(self):
        with patch.dict(os.environ, {"DEMO_MODE": "true", "ALLOW_EXTERNAL_AI_DATA_EGRESS": "false"}):
            mesh = ECAHMultiAgentMesh(api_key="")
            flagged = mesh._fallback_compliance_audit(
                "Patient SSN 123-45-6789 email test@example.com radiograph confirms caries."
            )
            self.assertEqual(flagged["compliance_status"], "FLAGGED_RISK")
            self.assertTrue(any("SSN" in item for item in flagged["pii_phi_detected"]))
            self.assertIn("simulated fallback", flagged["engine"])

            clean = mesh._fallback_compliance_audit(
                "Objective radiograph confirms reversible pulpitis; conservative restoration planned."
            )
            self.assertEqual(clean["compliance_status"], "COMPLIANT")
            self.assertEqual(clean["pii_phi_detected"], [])

    def test_structured_output_schemas_reject_invalid_triage_levels(self):
        valid_emergency = EmergencyOutput(
            triage_level="Red",
            severity_score=95,
            rationale="Acute airway risk requiring urgent clinician escalation.",
            recommended_action="Immediate emergency referral.",
        )
        self.assertEqual(valid_emergency.triage_level, "Red")
        with self.assertRaises(ValidationError):
            EmergencyOutput(
                triage_level="Purple",  # type: ignore[arg-type]
                severity_score=50,
                rationale="Invalid triage category.",
                recommended_action="None.",
            )
        self.assertIsNotNone(ConsultOutput)
        self.assertIsNotNone(AuditOutput)
        self.assertIsNotNone(HandoverOutput)

    async def test_redis_context_store_aes_gcm_blocks_cross_clinic_and_tampering(self):
        fake_redis = _FakeAsyncRedis()
        key = secrets.token_bytes(32)
        store = RedisContextStore(fake_redis, key, ttl_seconds=60)

        await store.write(clinic_id=101, execution_id="exec-1", context={"summary": "synthetic"})
        loaded = await store.read(clinic_id=101, execution_id="exec-1")
        self.assertEqual(loaded, {"summary": "synthetic"})

        # Ciphertext stored in Redis must not contain plaintext
        raw = fake_redis.store["gfi:swarm:context:101:exec-1"]
        self.assertNotIn(b"synthetic", raw)

        # Cross-clinic lookup fails closed (missing context)
        with self.assertRaises(AgentSupervisorError):
            await store.read(clinic_id=202, execution_id="exec-1")

        # Copying ciphertext into another clinic's key MUST fail AES-GCM AAD authentication
        fake_redis.store["gfi:swarm:context:202:exec-1"] = raw
        with self.assertRaises(AgentSupervisorError):
            await store.read(clinic_id=202, execution_id="exec-1")

        # Tampering with stored bytes MUST fail authentication
        tampered = bytearray(raw)
        tampered[-1] ^= 0xFF
        fake_redis.store["gfi:swarm:context:101:exec-1"] = bytes(tampered)
        with self.assertRaises(AgentSupervisorError):
            await store.read(clinic_id=101, execution_id="exec-1")

    def test_workforce_approval_must_match_exact_required_permission(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "workforce_eval.db"
            wf_engine = create_workforce_engine(f"sqlite:///{db_path}")
            try:
                WorkforceBase.metadata.create_all(bind=wf_engine)
                session_factory = sessionmaker(autocommit=False, autoflush=False, bind=wf_engine)
                db = session_factory()
                try:
                    agent = WorkforceAgent(
                        clinic_id=7,
                        agent_key="delegator",
                        display_name="Delegator",
                        role="assistant",
                        instructions="Synthetic test agent",
                        capabilities=["tasks.delegate"],
                        is_enabled=True,
                    )
                    db.add(agent)
                    db.flush()
                    db.add(
                        WorkforceAgentPermission(
                            agent_id=agent.id,
                            permission="tasks.delegate",
                            is_granted=True,
                            requires_approval=True,
                        )
                    )
                    task = WorkforceTask(
                        clinic_id=7,
                        agent_id=agent.id,
                        requested_by="dentist-1",
                        handler_key="local.delegate",
                        input_data={},
                        status="pending",
                        max_attempts=1,
                    )
                    db.add(task)
                    db.flush()
                    # Approval granted for a DIFFERENT permission must NOT authorize tasks.delegate
                    db.add(
                        WorkforceApproval(
                            task_id=task.id,
                            permission="other.unrelated.permission",
                            status="approved",
                            requested_by="dentist-1",
                            decided_by="admin-2",
                        )
                    )
                    db.commit()
                    task_id = task.id
                finally:
                    db.close()

                worker = WorkforceWorker(session_factory=session_factory)
                claimed = worker._claim_next_task()
                self.assertIsNone(claimed)

                db = session_factory()
                try:
                    failed = db.query(WorkforceTask).filter_by(id=task_id).first()
                    self.assertEqual(failed.status, "failed")
                finally:
                    db.close()
            finally:
                wf_engine.dispose()


if __name__ == "__main__":
    unittest.main()
