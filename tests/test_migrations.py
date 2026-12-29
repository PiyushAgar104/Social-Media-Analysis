import unittest

from sqlalchemy import MetaData, Table, create_engine, inspect, select

from backend.database import FeedItemModel
from backend.migrations import run_migrations


class MigrationTests(unittest.TestCase):
    def test_migrations_are_versioned_idempotent_and_preserve_rows(self):
        engine = create_engine("sqlite://")
        run_migrations(engine)
        with engine.begin() as connection:
            connection.execute(
                FeedItemModel.__table__.insert().values(
                    source="RSS",
                    external_id="existing-item",
                    title="Existing row",
                )
            )

        run_migrations(engine)

        inspector = inspect(engine)
        self.assertIn("sync_history", inspector.get_table_names())
        feed_columns = {column["name"] for column in inspector.get_columns("feed_items")}
        self.assertIn("collected_at", feed_columns)
        self.assertIn("verified_at", feed_columns)
        self.assertIn("records_duplicate", {
            column["name"] for column in inspector.get_columns("source_status")
        })
        with engine.connect() as connection:
            row = connection.execute(
                select(FeedItemModel.external_id).where(FeedItemModel.external_id == "existing-item")
            ).one()
            migration_table = Table("schema_migrations", MetaData(), autoload_with=engine)
            versions = connection.execute(
                select(migration_table.c.version).order_by(migration_table.c.version)
            ).scalars().all()
        self.assertEqual(row[0], "existing-item")
        self.assertEqual(versions, [1, 2, 3, 4])
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
