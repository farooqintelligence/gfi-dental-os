"""Runnable CLI entrypoint for the GFI Dental OS transactional outbox worker.

Polls pending ``outbox_events`` in bounded batches, binds PostgreSQL RLS context
safely per cycle, and handles ``SIGINT`` / ``SIGTERM`` for graceful shutdown.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
import logging
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

# Ensure repository root is importable when executed as `python scripts/run_outbox_worker.py`
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from app.core.database import (  # noqa: E402
    SessionLocal,
    bind_enterprise_admin,
    clear_enterprise_admin,
    scoped_tenant_context,
)
from app.services.outbox_worker import process_pending_outbox_events  # noqa: E402

logger = logging.getLogger("gfi.outbox_worker")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw is not None and raw.strip() else default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw is not None and raw.strip() else default


def _env_optional_int(name: str) -> int | None:
    raw = os.getenv(name)
    return int(raw) if raw is not None and raw.strip() else None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the GFI Dental OS outbox worker.")
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=_env_float("OUTBOX_POLL_INTERVAL_SECONDS", 2.0),
        help="Seconds to sleep between idle poll cycles (default: 2.0).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=_env_int("OUTBOX_BATCH_SIZE", 20),
        help="Maximum outbox events claimed per cycle (default: 20).",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=_env_int("OUTBOX_MAX_ATTEMPTS", 3),
        help="Maximum delivery attempts before dead-lettering (default: 3).",
    )
    parser.add_argument(
        "--base-backoff-seconds",
        type=int,
        default=_env_int("OUTBOX_BASE_BACKOFF_SECONDS", 30),
        help="Base exponential retry backoff in seconds (default: 30).",
    )
    parser.add_argument(
        "--clinic-id",
        type=int,
        default=_env_optional_int("OUTBOX_CLINIC_ID"),
        help="Optional clinic_id to restrict polling to a single tenant.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process a single batch and exit.",
    )
    return parser.parse_args(argv)


def run_worker_cycle(
    *,
    session_factory: Callable[[], Session] = SessionLocal,
    clinic_id: int | None = None,
    batch_size: int = 20,
    max_attempts: int = 3,
    base_backoff_seconds: int = 30,
) -> dict[str, int]:
    """Execute one transactional outbox poll cycle with proper RLS context."""
    db = session_factory()
    try:
        if clinic_id is not None:
            with scoped_tenant_context(db, clinic_id):
                return process_pending_outbox_events(
                    db,
                    clinic_id=clinic_id,
                    batch_size=batch_size,
                    max_attempts=max_attempts,
                    base_backoff_seconds=base_backoff_seconds,
                )
        bind_enterprise_admin(db)
        try:
            return process_pending_outbox_events(
                db,
                clinic_id=None,
                batch_size=batch_size,
                max_attempts=max_attempts,
                base_backoff_seconds=base_backoff_seconds,
            )
        finally:
            clear_enterprise_admin(db)
    except Exception:
        if db.in_transaction():
            db.rollback()
        raise
    finally:
        db.close()


def run_worker_loop(
    *,
    poll_interval: float = 2.0,
    batch_size: int = 20,
    max_attempts: int = 3,
    base_backoff_seconds: int = 30,
    clinic_id: int | None = None,
    once: bool = False,
    stop_event: threading.Event | None = None,
    session_factory: Callable[[], Session] = SessionLocal,
) -> dict[str, int]:
    """Poll continuously until ``stop_event`` is set or ``once`` is True."""
    stop = stop_event or threading.Event()
    totals = {"cycles": 0, "claimed": 0, "published": 0, "retried": 0, "dead_lettered": 0}

    while not stop.is_set():
        stats = run_worker_cycle(
            session_factory=session_factory,
            clinic_id=clinic_id,
            batch_size=batch_size,
            max_attempts=max_attempts,
            base_backoff_seconds=base_backoff_seconds,
        )
        totals["cycles"] += 1
        for key in ("claimed", "published", "retried", "dead_lettered"):
            totals[key] += stats.get(key, 0)

        if stats.get("claimed", 0) > 0:
            logger.info(
                "outbox_worker.cycle_completed claimed=%d published=%d retried=%d dead_lettered=%d",
                stats["claimed"],
                stats["published"],
                stats["retried"],
                stats["dead_lettered"],
            )

        if once:
            break
        stop.wait(max(0.1, poll_interval))

    return totals


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    args = parse_args(argv)
    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: Any) -> None:
        logger.info("outbox_worker.shutdown_requested signal=%s", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    logger.info(
        "outbox_worker.started poll_interval=%.2f batch_size=%d max_attempts=%d clinic_id=%s once=%s",
        args.poll_interval,
        args.batch_size,
        args.max_attempts,
        args.clinic_id,
        args.once,
    )
    run_worker_loop(
        poll_interval=args.poll_interval,
        batch_size=args.batch_size,
        max_attempts=args.max_attempts,
        base_backoff_seconds=args.base_backoff_seconds,
        clinic_id=args.clinic_id,
        once=args.once,
        stop_event=stop_event,
    )
    logger.info("outbox_worker.stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
