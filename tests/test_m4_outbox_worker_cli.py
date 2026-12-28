"""Tests for scripts/run_outbox_worker.py CLI entrypoint and Docker Compose worker config."""
from __future__ import annotations

from pathlib import Path
import threading
import unittest
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.models import Clinic, OutboxEvent, User, VerificationStatus
from app.services.governance import start_workflow_run
from scripts.run_outbox_worker import parse_args, run_worker_cycle, run_worker_loop


class TestM4OutboxWorkerCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)
        db = self.SessionLocal()
        try:
            c1 = Clinic(
                name="CLI Worker Clinic",
                license_number="CLI-001",
                issuing_council="Test Council",
                verification_status=VerificationStatus.VERIFIED,
                subscription_status="active",
            )
            db.add(c1)
            db.flush()
            actor = User(
                clinic_id=c1.id,
                email="cli-admin@clinic1.test",
                full_name="CLI Worker Admin",
                hashed_password=uuid.uuid4().hex,
                role="clinic_admin",
            )
            db.add(actor)
            db.commit()
            self.clinic_id = c1.id
            self.actor_id = actor.id
        finally:
            db.close()

    def tearDown(self) -> None:
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_parse_args_flags(self) -> None:
        args = parse_args(
            [
                "--poll-interval",
                "0.5",
                "--batch-size",
                "10",
                "--max-attempts",
                "5",
                "--base-backoff-seconds",
                "15",
                "--clinic-id",
                "7",
                "--once",
            ]
        )
        self.assertEqual(args.poll_interval, 0.5)
        self.assertEqual(args.batch_size, 10)
        self.assertEqual(args.max_attempts, 5)
        self.assertEqual(args.base_backoff_seconds, 15)
        self.assertEqual(args.clinic_id, 7)
        self.assertTrue(args.once)

    def test_run_worker_cycle_processes_queued_workflow_multi_and_single_tenant(self) -> None:
        db = self.SessionLocal()
        try:
            run, _ = start_workflow_run(
                db,
                clinic_id=self.clinic_id,
                actor_id=self.actor_id,
                workflow_key="exception.triage",
                idempotency_key="cli-async-1",
                autonomy_tier="L2",
                async_execution=True,
            )
            self.assertEqual(run.status, "queued")
        finally:
            db.close()

        stats = run_worker_cycle(
            session_factory=self.SessionLocal,
            clinic_id=self.clinic_id,
            batch_size=10,
        )
        self.assertEqual(stats["claimed"], 1)
        self.assertEqual(stats["published"], 1)

        db = self.SessionLocal()
        try:
            event = db.query(OutboxEvent).filter(OutboxEvent.clinic_id == self.clinic_id).one()
            self.assertEqual(event.status, "published")
        finally:
            db.close()

    def test_run_worker_loop_once_and_graceful_stop(self) -> None:
        totals = run_worker_loop(
            session_factory=self.SessionLocal,
            once=True,
            poll_interval=0.1,
        )
        self.assertEqual(totals["cycles"], 1)

        stop_event = threading.Event()
        stop_event.set()
        stopped_totals = run_worker_loop(
            session_factory=self.SessionLocal,
            stop_event=stop_event,
            poll_interval=0.1,
        )
        self.assertEqual(stopped_totals["cycles"], 0)

    def test_docker_compose_defines_worker_service(self) -> None:
        compose = Path("docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("  worker:", compose)
        self.assertIn("scripts/run_outbox_worker.py", compose)


if __name__ == "__main__":
    unittest.main()
