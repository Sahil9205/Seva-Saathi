import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest


def test_migration_creates_tables_and_blocks_audit_edits(tmp_path: Path) -> None:
    database = tmp_path / "accounts.db"
    url = f"sqlite+aiosqlite:///{database.as_posix()}"
    backend = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = url
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    connection = sqlite3.connect(database)
    tables = {
        row[0]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"users", "session_tokens", "journeys", "consent_records", "audit_events"} <= tables
    connection.execute(
        """
        INSERT INTO audit_events (id, user_id, operation, details, created_at)
        VALUES ('abc', 'user', 'account_registered', '{}', '2026-01-01')
        """
    )
    connection.commit()
    with pytest.raises(sqlite3.DatabaseError):
        connection.execute("UPDATE audit_events SET operation = 'tampered'")
        connection.commit()
    connection.close()
