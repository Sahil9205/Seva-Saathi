import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest


def test_matched_document_cannot_be_edited(tmp_path: Path) -> None:
    database = tmp_path / "documents.db"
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
    columns = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    assert "content_sha256" in columns
    assert "content" not in columns
    assert "subject_name" not in columns
    connection.execute(
        """
        INSERT INTO users (id, login_id, password_hash, identity_verified, created_at, updated_at)
        VALUES ('user-1', 'owner@example.com', 'hash', 1, '2026-11-30', '2026-11-30')
        """
    )
    connection.execute(
        """
        INSERT INTO journeys (id, user_id, created_at, updated_at, state, browser_accepted)
        VALUES ('journey-1', 'user-1', '2026-11-30', '2026-11-30', 'draft', 0)
        """
    )
    connection.execute(
        """
        INSERT INTO documents (
            id, user_id, journey_id, content_sha256, byte_size, media_type,
            subject_matched, created_at
        ) VALUES (
            'doc-1', 'user-1', 'journey-1', 'abc', 8, 'application/pdf', 0, '2026-11-30'
        )
        """
    )
    connection.execute("UPDATE documents SET byte_size = 9 WHERE id = 'doc-1'")
    connection.commit()
    connection.execute("UPDATE documents SET subject_matched = 1 WHERE id = 'doc-1'")
    connection.commit()
    with pytest.raises(sqlite3.DatabaseError):
        connection.execute("UPDATE documents SET byte_size = 10 WHERE id = 'doc-1'")
        connection.commit()
    connection.close()
