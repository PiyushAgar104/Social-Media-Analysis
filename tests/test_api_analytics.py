import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, FeedItemModel, SyncHistoryModel
from backend.main import KeywordPayload, analytics, app, create_keyword, posts, trends


class AnalyticsApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.session = self.factory()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.session.add_all([
            FeedItemModel(
                source="Reddit",
                external_id="post-1",
                title="Climate benefit",
                text="Useful climate update",
                timestamp=now,
                likes=5,
                comments=2,
                raw_metadata={},
            ),
            FeedItemModel(
                source="YouTube",
                external_id="video-1",
                title="Climate report",
                text="Report text",
                timestamp=now - timedelta(days=1),
                raw_metadata={},
            ),
        ])
        self.session.commit()
        self.session.close()
        self.session_patch = patch("backend.main.SessionLocal", self.factory)
        self.session_patch.start()

    def tearDown(self):
        self.session_patch.stop()
        self.engine.dispose()

    def test_posts_apply_filters_and_pagination_without_filling_missing_metrics(self):
        result = posts(source="Reddit", keyword="Climate", limit=1, offset=0)

        self.assertEqual(result["total"], 1)
        self.assertEqual(result["posts"][0]["external_id"], "post-1")
        self.assertEqual(result["posts"][0]["engagement_count"], 7)
        self.assertIsNone(posts(source="YouTube", keyword=None, since=None, until=None, limit=50, offset=0)["posts"][0]["engagement_count"])

    def test_analytics_and_trends_aggregate_only_persisted_records(self):
        summary = analytics()
        trend_result = trends(days=7, limit=50)

        self.assertEqual(summary["records_analyzed"], 2)
        self.assertEqual(summary["engagement_total"], 7)
        self.assertEqual(summary["records_without_engagement_metrics"], 1)
        self.assertEqual(summary["platform_counts"], {"Reddit": 1, "YouTube": 1})
        climate_rows = [row for row in trend_result["trends"] if row["keyword"] == "climate"]
        self.assertEqual(len(climate_rows), 2)
        self.assertEqual(sum(row["mentions"] for row in climate_rows), 2)

    def test_keyword_creation_is_persisted_and_case_insensitive(self):
        created = create_keyword(KeywordPayload(keyword="Climate", category="environment"))

        self.assertEqual(created["keyword"], "Climate")
        with self.assertRaises(HTTPException) as raised:
            create_keyword(KeywordPayload(keyword="climate"))
        self.assertEqual(raised.exception.status_code, 409)

    def test_http_routes_return_documented_shapes_and_persist_keyword(self):
        with patch("backend.main.init_db"), patch("backend.main.start_scheduler"), patch(
            "backend.main.stop_scheduler"
        ), patch("backend.main.sync_sources"):
            with TestClient(app) as client:
                health_response = client.get("/api/health")
                dashboard_response = client.get("/api/dashboard")
                posts_response = client.get("/api/posts?source=Reddit&keyword=Climate&limit=1&offset=0")
                analytics_response = client.get("/api/analytics")
                trends_response = client.get("/api/trends?days=7")
                sources_response = client.get("/api/sources")
                keyword_response = client.post(
                    "/api/keywords",
                    json={"keyword": "climate", "category": "environment"},
                )
                history_response = client.get("/api/sync/history?limit=10")

        self.assertEqual(health_response.json()["status"], "ok")
        dashboard = dashboard_response.json()
        self.assertEqual(dashboard["metrics"]["verified_records"], 0)
        self.assertEqual(dashboard["metrics"]["unverified_historical_records"], 2)
        self.assertEqual(dashboard["feed"][0]["verification_status"], "Unverified historical")
        self.assertEqual(posts_response.status_code, 200)
        self.assertEqual(posts_response.json()["total"], 1)
        self.assertEqual(analytics_response.json()["records_analyzed"], 2)
        self.assertIn("trends", trends_response.json())
        sources = {source["name"]: source for source in sources_response.json()["sources"]}
        self.assertEqual(sources["TikTok"]["status"], "Unavailable")
        self.assertEqual(sources["Google Trends API"]["status"], "Permission Required")
        self.assertEqual(sources["News RSS"]["collection_mode"], "Request-driven")
        self.assertIn("records_fetched", sources["News RSS"])
        self.assertEqual(keyword_response.status_code, 201)
        self.assertEqual(keyword_response.json()["keyword"], "climate")
        self.assertEqual(history_response.status_code, 200)
        self.assertEqual(history_response.json()["history"], [])

    def test_sync_history_exposes_fetch_persistence_and_duplicate_counts(self):
        started = datetime.now(timezone.utc).replace(tzinfo=None)
        with self.factory() as db:
            db.add(SyncHistoryModel(
                source_name="News RSS",
                started_at=started,
                completed_at=started + timedelta(seconds=2),
                status="Connected",
                records_collected=2,
                records_fetched=3,
                records_inserted=2,
                records_updated=0,
                records_duplicate=1,
                records_failed=0,
            ))
            db.commit()

        with patch("backend.main.init_db"), patch("backend.main.start_scheduler"), patch(
            "backend.main.stop_scheduler"
        ):
            with TestClient(app) as client:
                result = client.get("/api/sync/history?source=News%20RSS").json()["history"]

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["records_fetched"], 3)
        self.assertEqual(result[0]["records_inserted"], 2)
        self.assertEqual(result[0]["records_duplicate"], 1)
        self.assertEqual(result[0]["records_failed"], 0)


if __name__ == "__main__":
    unittest.main()
