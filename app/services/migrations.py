"""Безопасное применение миграций Alembic к рабочей SQLite-базе.

Правила совместимости (прод уже крутится):
1. Схему меняем только новой ревизией Alembic — никогда create_all.
2. Миграция должна быть обратимой (downgrade) и не терять строки.
3. Перед upgrade на существующем файле делаем одноразовый бэкап.
4. Если базу создавали до Alembic (таблицы есть, alembic_version нет) —
   ставим stamp на baseline и только затем апгрейдим.
5. Проверку миграций прогоняем несколько раз (tests/test_migrations.py).
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

log = logging.getLogger("migrations")

BASELINE = "0001_initial"
BASELINE_TABLES = {"users", "pairs", "messages", "settings"}


def _alembic_config() -> Config:
    return Config(str(Path.cwd() / "alembic.ini"))


def _db_path_from_url(url: str) -> Path | None:
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return None
    return Path(url[len(prefix) :])


def backup_sqlite_if_needed(url: str, data_dir: Path) -> Path | None:
    path = _db_path_from_url(url)
    if path is None or not path.exists() or path.stat().st_size == 0:
        return None

    data_dir.mkdir(parents=True, exist_ok=True)
    backup = data_dir / f"{path.name}.pre-upgrade.bak"
    if backup.exists():
        return backup
    shutil.copy2(path, backup)
    log.info("sqlite backup created: %s", backup)
    return backup


def _table_names(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _has_alembic_version(engine) -> bool:
    return "alembic_version" in _table_names(engine)


def _current_rev(engine) -> str | None:
    if not _has_alembic_version(engine):
        return None
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def _row_counts(engine) -> dict[str, int]:
    names = _table_names(engine)
    counts: dict[str, int] = {}
    with engine.connect() as conn:
        for name in sorted(names):
            if name == "alembic_version":
                continue
            counts[name] = conn.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar() or 0
    return counts


def stamp_baseline_if_legacy(engine) -> bool:
    """База создана без Alembic, но полный baseline уже есть — ставим stamp."""
    if _has_alembic_version(engine):
        return False
    if not BASELINE_TABLES.issubset(_table_names(engine)):
        return False

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS alembic_version "
                "(version_num VARCHAR(32) NOT NULL, PRIMARY KEY (version_num))"
            )
        )
        conn.execute(text("DELETE FROM alembic_version"))
        conn.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:v)"),
            {"v": BASELINE},
        )
    log.warning("legacy database stamped at %s", BASELINE)
    return True


def _heads(cfg: Config) -> set[str]:
    return set(ScriptDirectory.from_config(cfg).get_heads())


def _already_at_head(engine) -> bool:
    rev = _current_rev(engine)
    if rev is None:
        return False
    cfg = _alembic_config()
    return rev in _heads(cfg)


def run_migrations(database_url: str, data_dir: Path) -> dict[str, int]:
    """Приводит базу к head. Идемпотентно. Возвращает счётчики строк после upgrade."""
    from sqlalchemy import create_engine

    engine = create_engine(database_url, future=True)
    try:
        # Быстрый путь: прод уже на head — без backup/upgrade/verify на каждом старте
        if _has_alembic_version(engine) and _already_at_head(engine):
            counts = _row_counts(engine)
            log.info("database already at head, skip upgrade rows=%s", counts)
            return counts
    finally:
        engine.dispose()

    backup_sqlite_if_needed(database_url, data_dir)

    engine = create_engine(database_url, future=True)
    try:
        before = _row_counts(engine)
        stamp_baseline_if_legacy(engine)

        cfg = _alembic_config()
        cfg.set_main_option("sqlalchemy.url", database_url)
        command.upgrade(cfg, "head")

        after = _row_counts(engine)
        for name, count in before.items():
            if name in after and after[name] < count:
                raise RuntimeError(
                    f"migration would lose data: {name} {count} -> {after[name]}"
                )

        rev = _current_rev(engine)
        log.info("database at revision: %s rows=%s", rev, after)
        return after
    finally:
        engine.dispose()


def verify_against_head(database_url: str) -> str:
    """Проверка: текущая ревизия == head. AssertionError при расхождении."""
    from sqlalchemy import create_engine

    engine = create_engine(database_url, future=True)
    try:
        current = _current_rev(engine)
        cfg = _alembic_config()
        cfg.set_main_option("sqlalchemy.url", database_url)
        script = ScriptDirectory.from_config(cfg)
        heads = set(script.get_heads())
        if current not in heads:
            raise AssertionError(
                f"database revision {current!r} is not a head; heads={heads!r}"
            )
        return current or ""
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    """CLI: python -m app.services.migrations [upgrade|verify] [repeats]."""
    import sys

    args = argv if argv is not None else sys.argv[1:]
    cmd = args[0] if args else "verify"
    repeats = int(args[1]) if len(args) > 1 else 1

    from app.config import settings

    if cmd == "upgrade":
        run_migrations(settings.database_url, settings.data_dir)
        verify_against_head(settings.database_url)
        print("upgrade ok")
        return 0

    if cmd == "verify":
        for i in range(max(1, repeats)):
            rev = verify_against_head(settings.database_url)
            print(f"verify [{i + 1}/{repeats}] ok: {rev}")
        return 0

    print("usage: python -m app.services.migrations [upgrade|verify] [repeats]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
