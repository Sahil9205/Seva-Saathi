import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest


def test_verified_service_version_cannot_be_edited(tmp_path: Path) -> None:
    database = tmp_path / "registry.db"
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
    assert "service_versions" in tables
    connection.execute(
        """
        INSERT INTO service_versions (
            id, service_id, version, display_name, jurisdiction, source_ref, fee_inr,
            verification_status, verified_on, max_age_days, connector_id, connector_kind,
            destination_origin, official_api_supported, browser_permitted, handoff_pinned,
            created_at
        ) VALUES (
            'draft-1', 'dl-income', 'draft', 'Income', 'Delhi', 'src-1', 10,
            'draft', NULL, 30, 'delhi-api', 'official_api',
            'https://edistrict.delhigovt.nic.in', 1, 0, 0, '2026-11-30'
        )
        """
    )
    connection.execute("UPDATE service_versions SET fee_inr = 12 WHERE id = 'draft-1'")
    connection.commit()
    connection.execute(
        """
        INSERT INTO service_versions (
            id, service_id, version, display_name, jurisdiction, source_ref, fee_inr,
            verification_status, verified_on, max_age_days, connector_id, connector_kind,
            destination_origin, official_api_supported, browser_permitted, handoff_pinned,
            created_at
        ) VALUES (
            'ver-1', 'dl-income', '2026-1', 'Income', 'Delhi', 'src-1', 15,
            'verified', '2026-11-30', 30, 'delhi-api', 'official_api',
            'https://edistrict.delhigovt.nic.in', 1, 0, 0, '2026-11-30'
        )
        """
    )
    connection.commit()
    with pytest.raises(sqlite3.DatabaseError):
        connection.execute("UPDATE service_versions SET fee_inr = 99 WHERE id = 'ver-1'")
        connection.commit()
    connection.close()
