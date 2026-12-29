import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import Base, FeedItemModel, SourceStatusModel
from backend.ingestion import (
    Provider,
    SourceError,
    _base_item,
    fetch_reddit,
    fetch_youtube,
    parse_rss,
    search_gdelt_evidence,
    sync_sources,
)
from backend.main import _live_dashboard, _sentiment, search_claim_evidence


class IngestionTests(unittest.TestCase):
    def test_rss_records_keep_source_identity_and_unknown_metrics(self):
        rss = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel><item>
          <title>Grid storage update</title>
          <link>https://publisher.example/articles/1</link>
          <guid>article-1</guid>
          <description>Operators publish a useful update.</description>
          <pubDate>Tue, 29 Dec 2026 10:00:00 GMT</pubDate>
          <source>Example Publisher</source>
        </item></channel></rss>"""

        [record] = parse_rss(rss, "News RSS")

        self.assertEqual(record["source"], "News RSS")
        self.assertEqual(record["author"], "Example Publisher")
        self.assertEqual(record["url"], "https://publisher.example/articles/1")
        self.assertIsNone(record["likes"])
        self.assertIsNone(record["author_verified"])
        self.assertIsNotNone(record["timestamp"])

    def test_missing_source_metrics_and_timestamp_stay_unknown(self):
        record = _base_item("News RSS", "article-2", "Undated story")

        self.assertIsNone(record["timestamp"])
        self.assertIsNone(record["likes"])
        self.assertIsNone(record["comments"])
        self.assertIsNone(record["views"])

    def test_atom_feed_link_and_timestamp_are_normalized(self):
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <id>entry-2</id><title>Climate report</title>
          <link href="https://publisher.example/2" />
          <updated>2026-12-29T10:00:00Z</updated>
        </entry></feed>"""

        [record] = parse_rss(atom, "News RSS")

        self.assertEqual(record["external_id"], "entry-2")
        self.assertEqual(record["url"], "https://publisher.example/2")
        self.assertEqual(record["timestamp"].isoformat(), "2026-12-29T10:00:00")

    @patch("backend.ingestion._request_json")
    def test_youtube_items_use_returned_ids_and_do_not_invent_metrics(self, request_json):
        request_json.return_value = {
            "items": [{
                "id": {"videoId": "video-1"},
                "snippet": {
                    "title": "Actual video title",
                    "description": "Description from YouTube",
                    "channelTitle": "Actual channel",
                    "publishedAt": "2026-12-29T10:00:00Z",
                },
            }],
        }

        [record] = fetch_youtube()

        self.assertEqual(record["external_id"], "video-1")
        self.assertEqual(record["url"], "https://www.youtube.com/watch?v=video-1")
        self.assertEqual(record["author"], "Actual channel")
        self.assertIsNone(record["likes"])
        request_json.assert_called_once()

    @patch("backend.ingestion._request_json")
    def test_reddit_sends_app_credentials_in_authorization_header(self, request_json):
        request_json.side_effect = [
            {"access_token": "temporary-token"},
            {"data": {"children": []}},
        ]

        with patch("backend.ingestion.settings.REDDIT_CLIENT_ID", "client-id"), patch(
            "backend.ingestion.settings.REDDIT_CLIENT_SECRET", "client-secret"
        ):
            fetch_reddit()

        token_call = request_json.call_args_list[0]
        self.assertIn("Authorization", token_call.kwargs["headers"])
        self.assertTrue(token_call.kwargs["headers"]["Authorization"].startswith("Basic "))
        self.assertNotIn("Authorization", token_call.kwargs.get("params", {}))

    def test_sync_upserts_items_and_keeps_source_failures_isolated(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        db = Session(engine)
        item = _base_item(
            "Test",
            "post-1",
            "A real upstream post",
            "Original provider text",
            url="https://source.example/post-1",
            likes=12,
        )
        without_metrics = _base_item(
            "Test",
            "post-2",
            "A record without engagement fields",
        )
        provider = Provider("Test", lambda: [item, without_metrics])
        db.add(SourceStatusModel(
            name="Test",
            status="Syncing",
            detail="Prior sync did not finish.",
            last_checked=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=60),
        ))
        db.commit()

        with patch("backend.ingestion.get_providers", return_value=[provider]):
            sync_sources(db)
            sync_sources(db)

        self.assertEqual(
            db.scalar(select(func.count()).select_from(FeedItemModel)),
            2,
        )
        stored = db.scalar(select(FeedItemModel).where(FeedItemModel.external_id == "post-1"))
        missing_metrics = db.scalar(select(FeedItemModel).where(FeedItemModel.external_id == "post-2"))
        self.assertEqual(stored.title, "A real upstream post")
        self.assertEqual(stored.likes, 12)
        self.assertIsNone(missing_metrics.likes)
        self.assertIsNone(missing_metrics.comments)
        self.assertIsNone(missing_metrics.shares)
        self.assertIsNone(missing_metrics.views)
        self.assertIsNone(missing_metrics.timestamp)
        self.assertIsNone(missing_metrics.language)
        self.assertIsNone(missing_metrics.author_verified)
        self.assertEqual(db.scalar(select(SourceStatusModel.status)), "Connected")
        self.assertEqual(
            db.scalar(select(func.count()).select_from(SourceStatusModel)),
            1,
        )
        db.close()
        engine.dispose()

    def test_provider_errors_are_saved_as_errors_not_connections(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        db = Session(engine)

        def fail():
            raise SourceError("Upstream returned HTTP 401; check credentials.")

        with patch("backend.ingestion.get_providers", return_value=[Provider("Test", fail)]):
            sync_sources(db, force=True)

        status = db.scalar(select(SourceStatusModel))
        self.assertEqual(status.status, "Error")
        self.assertIn("HTTP 401", status.detail)
        self.assertEqual(db.scalar(select(func.count()).select_from(FeedItemModel)), 0)
        db.close()
        engine.dispose()

    def test_sentiment_is_a_content_lexicon_not_a_claim_verdict(self):
        self.assertEqual(_sentiment("A useful improvement"), "positive")
        self.assertEqual(_sentiment("A dangerous threat"), "negative")
        self.assertEqual(_sentiment("The report was published today"), "neutral")

    @patch("backend.ingestion._request_json")
    def test_gdelt_claim_search_returns_deduplicated_publisher_links(self, request_json):
        request_json.return_value = {
            "articles": [
                {"title": "Report title", "url": "https://publisher.example/report", "domain": "publisher.example"},
                {"title": "Duplicate", "url": "https://publisher.example/report", "domain": "publisher.example"},
                {"title": "Unsafe link", "url": "javascript:alert(1)", "domain": "untrusted"},
            ],
        }

        [evidence] = search_gdelt_evidence("  A test   claim  ")

        self.assertEqual(evidence["title"], "Report title")
        self.assertEqual(evidence["source"], "publisher.example")
        params = request_json.call_args.args[1]
        self.assertEqual(params["query"], "A test claim")
        self.assertEqual(params["mode"], "ArtList")

    @patch("backend.main.search_gdelt_evidence")
    def test_claim_search_disclaims_truth_verification(self, search):
        search.return_value = [{"title": "Report", "url": "https://publisher.example", "source": "publisher.example", "published_at": None}]

        result = search_claim_evidence("A sufficiently long claim")

        self.assertEqual(len(result["evidence"]), 1)
        self.assertIn("not classified as supporting or contradicting", result["disclaimer"])

    def test_claim_search_rejects_whitespace_only_input(self):
        with self.assertRaises(HTTPException) as raised:
            search_claim_evidence("          ")
        self.assertEqual(raised.exception.status_code, 422)

    @patch("backend.main.search_gdelt_evidence", side_effect=SourceError("GDELT is unavailable."))
    def test_claim_search_returns_upstream_failure_without_fake_evidence(self, search):
        with self.assertRaises(HTTPException) as raised:
            search_claim_evidence("A sufficiently long claim")
        self.assertEqual(raised.exception.status_code, 502)
        search.assert_called_once()

    def test_live_dashboard_never_falls_back_to_preview_content(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        db = Session(engine)

        payload = _live_dashboard(db)

        self.assertEqual(payload["mode"], "live")
        self.assertEqual(payload["feed"], [])
        self.assertEqual(payload["trends"], [])
        self.assertEqual(payload["alerts"], [])
        self.assertEqual(payload["record_count"], 0)
        self.assertIn("No live records", payload["status_message"])
        db.close()
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
