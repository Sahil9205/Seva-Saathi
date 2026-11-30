import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def test_migration_adds_journey_state(tmp_path: Path) -> None:
    database = tmp_path / "state.db"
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
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(journeys)")
    }
    assert {
        "state",
        "idempotency_key",
        "submitted_payload_hash",
        "submission_reference",
        "browser_accepted",
    } <= columns
    connection.close()
