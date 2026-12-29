from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from .database import (
    AlertModel,
    Base,
    DeepfakeDetectionModel,
    FeedItemModel,
    SourceStatusModel,
    SyncHistoryModel,
    TrackedKeywordModel,
    TrendModel,
    TrendSnapshotModel,
)


def _record_migration(engine: Engine, version: int) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO schema_migrations (version, applied_at) "
                "VALUES (:version, CURRENT_TIMESTAMP)"
            ),
            {"version": version},
        )


def _add_missing_columns(engine: Engine, table_name: str, columns: dict[str, str]) -> None:
    inspector = inspect(engine)
    existing = {column["name"] for column in inspector.get_columns(table_name)}
    with engine.begin() as connection:
        for name, definition in columns.items():
            if name not in existing:
                connection.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN {name} {definition}")
                )


def run_migrations(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(version INTEGER PRIMARY KEY, applied_at TIMESTAMP NOT NULL)"
        ))
        applied = {
            row[0]
            for row in connection.execute(text("SELECT version FROM schema_migrations"))
        }

    if 1 not in applied:
        Base.metadata.create_all(bind=engine, tables=[
            SourceStatusModel.__table__,
            FeedItemModel.__table__,
            TrendModel.__table__,
            AlertModel.__table__,
            DeepfakeDetectionModel.__table__,
        ])
        _add_missing_columns(engine, "source_status", {
            "last_success_at": "TIMESTAMP",
            "items_synced": "INTEGER NOT NULL DEFAULT 0",
            "error_message": "VARCHAR",
        })
        _add_missing_columns(engine, "feed_items", {
            "author_verified": "BOOLEAN",
        })
        _record_migration(engine, 1)

    if 2 not in applied:
        Base.metadata.create_all(bind=engine, tables=[
            TrackedKeywordModel.__table__,
            TrendSnapshotModel.__table__,
            SyncHistoryModel.__table__,
        ])
        _add_missing_columns(engine, "feed_items", {
            "collected_at": "TIMESTAMP",
        })
        _record_migration(engine, 2)

    if 3 not in applied:
        _add_missing_columns(engine, "trend_snapshots", {
            "engagement_records": "INTEGER NOT NULL DEFAULT 0",
        })
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_tracked_keyword_lower "
                "ON tracked_keywords (LOWER(keyword))"
            ))
        _record_migration(engine, 3)

    if 4 not in applied:
        _add_missing_columns(engine, "feed_items", {
            "first_collected_at": "TIMESTAMP",
            "verified_at": "TIMESTAMP",
        })
        _add_missing_columns(engine, "source_status", {
            "records_fetched": "INTEGER NOT NULL DEFAULT 0",
            "records_inserted": "INTEGER NOT NULL DEFAULT 0",
            "records_updated": "INTEGER NOT NULL DEFAULT 0",
            "records_duplicate": "INTEGER NOT NULL DEFAULT 0",
            "records_failed": "INTEGER NOT NULL DEFAULT 0",
        })
        _add_missing_columns(engine, "sync_history", {
            "records_fetched": "INTEGER NOT NULL DEFAULT 0",
            "records_inserted": "INTEGER NOT NULL DEFAULT 0",
            "records_updated": "INTEGER NOT NULL DEFAULT 0",
            "records_duplicate": "INTEGER NOT NULL DEFAULT 0",
            "records_failed": "INTEGER NOT NULL DEFAULT 0",
        })
        _record_migration(engine, 4)
