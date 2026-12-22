"""Safe local database backup utility for GFI Dental OS.

Supports:
- SQLite online backup via sqlite3.Connection.backup() (safe while running)
- PostgreSQL logical dump via pg_dump (requires pg_dump on PATH)

Never logs credentials, connection passwords, or table contents.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

from dotenv import load_dotenv
from sqlalchemy.engine import make_url


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def backup_sqlite(db_path: Path, output_dir: Path, label: str) -> Path:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database file not found: {db_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{label}_{_timestamp()}.db"
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
        dst.execute("PRAGMA integrity_check;").fetchone()
    finally:
        dst.close()
        src.close()
    try:
        target.chmod(0o600)
    except OSError:
        pass
    return target


def backup_postgres(database_url: str, output_dir: Path, label: str) -> Path:
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("pg_dump is not installed on PATH.")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"{label}_{_timestamp()}.dump"
    parsed = make_url(database_url)
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    if parsed.host:
        env["PGHOST"] = parsed.host
    if parsed.port:
        env["PGPORT"] = str(parsed.port)
    if parsed.username:
        env["PGUSER"] = parsed.username
    if parsed.database:
        env["PGDATABASE"] = parsed.database
    result = subprocess.run(  # noqa: S603 - fixed binary from shutil.which with env-based auth
        [pg_dump, "--format=custom", "--no-owner", "--no-acl", f"--file={target}"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"pg_dump failed with exit code {result.returncode}.")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    return target


def main(argv: list[str] | None = None) -> int:
    load_dotenv(override=False)
    parser = argparse.ArgumentParser(description="Create a consistent backup of a GFI Dental OS database.")
    parser.add_argument(
        "--url",
        default=os.environ.get("DATABASE_URL", "sqlite:///./data/gfi_dental_demo.db"),
        help="SQLAlchemy database URL (defaults to DATABASE_URL env var).",
    )
    parser.add_argument(
        "--output-dir",
        default="backups",
        help="Directory to write backup artifacts (must be gitignored/encrypted in prod).",
    )
    parser.add_argument(
        "--label",
        default="gfi_dental",
        help="Filename prefix for backup archive.",
    )
    args = parser.parse_args(argv)

    parsed = make_url(args.url)
    out_dir = Path(args.output_dir)
    backend = parsed.get_backend_name()
    if backend == "sqlite":
        if not parsed.database or parsed.database == ":memory:":
            raise ValueError("Cannot back up an in-memory SQLite database.")
        backup_path = backup_sqlite(Path(parsed.database), out_dir, args.label)
    elif backend == "postgresql":
        backup_path = backup_postgres(args.url, out_dir, args.label)
    else:
        raise ValueError(f"Unsupported database backend: {backend}")

    print(f"Backup created successfully: {backup_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
