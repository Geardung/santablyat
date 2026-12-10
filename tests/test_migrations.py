from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from app.services.migrations import run_migrations, verify_against_head


LEGACY_SCHEMA = """
CREATE TABLE users (
  id INTEGER PRIMARY KEY, token TEXT UNIQUE, name TEXT, about TEXT,
  wishes TEXT, budget_confirmed INTEGER, telegram_id INTEGER,
  created_at DATETIME, updated_at DATETIME
);
CREATE TABLE pairs (
  id INTEGER PRIMARY KEY, giver_id INTEGER, recipient_id INTEGER, created_at DATETIME
);
CREATE TABLE messages (
  id INTEGER PRIMARY KEY, pair_id INTEGER, sender_id INTEGER,
  body TEXT, created_at DATETIME, read_at DATETIME
);
CREATE TABLE settings (
  id INTEGER PRIMARY KEY, reveal_at DATETIME, budget_rub INTEGER
);
"""


@pytest.fixture()
def fresh_db(tmp_path: Path):
    url = f"sqlite:///{tmp_path / 'migrate.db'}"
    yield url, tmp_path


def test_upgrade_fresh_db(fresh_db):
    url, data_dir = fresh_db
    run_migrations(url, data_dir)
    assert verify_against_head(url) == "0001_initial"

    engine = create_engine(url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    assert {"users", "pairs", "messages", "settings", "alembic_version"} <= tables


def test_upgrade_is_idempotent_multiple_times(fresh_db):
    """Миграции можно гонять повторно — данные и head не ломаются."""
    url, data_dir = fresh_db
    run_migrations(url, data_dir)
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (token, name, about, wishes, budget_confirmed, created_at, updated_at) "
                "VALUES (:t, 'Анна', 'кофе и настолки', 'без сладкого', 1, '2026-01-01', '2026-01-01')"
            ),
            {"t": "abc12345"},
        )
    engine.dispose()

    for i in range(3):
        run_migrations(url, data_dir)
        rev = verify_against_head(url)
        assert rev == "0001_initial", f"iteration {i}"

    engine = create_engine(url)
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT name, wishes FROM users WHERE token = 'abc12345'")
        ).fetchone()
    engine.dispose()
    assert row is not None
    assert row[0] == "Анна"
    assert row[1] == "без сладкого"


def test_legacy_db_without_alembic_version_keeps_data(fresh_db):
    """База «до Alembic» (create_all): стамп baseline + upgrade сохраняет строки."""
    url, data_dir = fresh_db
    engine = create_engine(url)
    with engine.begin() as conn:
        for stmt in LEGACY_SCHEMA.strip().split(";"):
            if stmt.strip():
                conn.execute(text(stmt))
        conn.execute(
            text(
                "INSERT INTO users (token, name, about, wishes, budget_confirmed, created_at, updated_at) "
                "VALUES ('legacy01', 'Борис', 'серфинг и кофе', 'тёплые носки', 1, '2025-12-01', '2025-12-01')"
            )
        )
    engine.dispose()

    run_migrations(url, data_dir)
    assert verify_against_head(url) == "0001_initial"

    engine = create_engine(url)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT name FROM users WHERE token = 'legacy01'")).fetchone()
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    engine.dispose()
    assert row is not None
    assert row[0] == "Борис"
    assert rev == "0001_initial"


def test_backup_created_before_upgrade(fresh_db):
    url, data_dir = fresh_db
    engine = create_engine(url)
    with engine.begin() as conn:
        for stmt in LEGACY_SCHEMA.strip().split(";"):
            if stmt.strip():
                conn.execute(text(stmt))
    engine.dispose()

    run_migrations(url, data_dir)
    backups = list(data_dir.glob("migrate.db.pre-upgrade.bak"))
    assert backups, "ожидался бэкап перед upgrade существующей базы"


def test_downgrade_upgrade_recreates_schema(fresh_db):
    """downgrade → upgrade: схема восстанавливается, head снова валиден."""
    url, data_dir = fresh_db
    run_migrations(url, data_dir)

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(Path.cwd() / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.downgrade(cfg, "base")

    engine = create_engine(url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    assert "users" not in tables

    run_migrations(url, data_dir)
    engine = create_engine(url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    assert verify_against_head(url) == "0001_initial"
    assert {"users", "pairs", "messages", "settings"} <= tables
