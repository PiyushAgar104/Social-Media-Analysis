import unittest
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import (
    Base,
    FeedItemModel,
    SourceStatusModel,
    SyncHistoryModel,
    TrackedKeywordModel,
    TrendSnapshotModel,
)
from backend.ingestion import (
    Provider,
    SourceError,
    _base_item,
    fetch_bluesky,
    fetch_mastodon,
    fetch_google_trends_rss,
    fetch_reddit,
    fetch_youtube,
    get_search_query,
    _request_bytes,
    parse_rss,
    recover_stale_syncs,
    search_gdelt_evidence,
    sync_sources,
)
from backend.main import _live_dashboard, _sentiment, search_claim_evidence
from backend.topics import extract_topic_terms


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

    def test_rss_description_removes_markup_urls_and_hidden_script_text(self):
        rss = b"""<rss><channel><item>
          <title>Climate update</title><link>https://publisher.example/story</link>
          <description><![CDATA[<a href="https://publisher.example">Climate report</a>
          <script>tracking parameter</script> energy transition]]></description>
        </item></channel></rss>"""

        [record] = parse_rss(rss, "News RSS")

        self.assertEqual(record["text"], "Climate report energy transition")
        self.assertNotIn("href", record["text"])
        self.assertNotIn("tracking", record["text"])

    def test_google_trends_records_use_real_article_links_and_distinct_topic_ids(self):
        rss = b"""<rss><channel>
          <item><title>Solar energy</title><link>https://trends.google.com/feed</link>
            <news_item><news_item_title>Solar report</news_item_title>
              <news_item_url>https://publisher.example/solar</news_item_url>
              <news_item_source>Example Publisher</news_item_source>
            </news_item>
          </item>
          <item><title>Wind energy</title><link>https://trends.google.com/feed</link>
            <news_item><news_item_title>Wind report</news_item_title>
              <news_item_url>https://publisher.example/solar</news_item_url>
              <news_item_source>Example Publisher</news_item_source>
            </news_item>
          </item>
        </channel></rss>"""

        records = parse_rss(rss, "Google Trends RSS", "https://trends.google.com/feed")

        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0]["external_id"], records[1]["external_id"])
        self.assertEqual(records[0]["url"], "https://publisher.example/solar")
        self.assertEqual(records[0]["title"], "Solar energy")
        self.assertEqual(records[0]["author"], "Example Publisher")

    def test_topic_extraction_ignores_markup_attributes_urls_and_common_noise(self):
        topics = extract_topic_terms(
            "Climate report",
            '<a href="https://news.example/articles">climate</a> '
            '<script>tracking parameter</script> the and new climate-transition #Climate',
        )

        self.assertEqual(topics, {
            "climate": True,
            "climate-transition": False,
        })

    @patch("backend.ingestion._request_json")
    def test_youtube_items_use_returned_ids_and_do_not_invent_metrics(self, request_json):
        request_json.side_effect = [
            {
                "items": [{
                    "id": {"videoId": "video-1"},
                    "snippet": {
                        "title": "Actual video title",
                        "description": "Description from YouTube",
                        "channelTitle": "Actual channel",
                        "publishedAt": "2026-12-29T10:00:00Z",
                    },
                }],
            },
            {"items": [{"id": "video-1", "statistics": {}}]},
        ]

        with patch("backend.ingestion.get_search_query", return_value="climate"):
            [record] = fetch_youtube()

        self.assertEqual(record["external_id"], "video-1")
        self.assertEqual(record["url"], "https://www.youtube.com/watch?v=video-1")
        self.assertEqual(record["author"], "Actual channel")
        self.assertIsNone(record["likes"])
        self.assertEqual(request_json.call_count, 2)

    @patch("backend.ingestion._request_json")
    def test_youtube_uses_only_statistics_returned_by_video_details(self, request_json):
        request_json.side_effect = [
            {"items": [{
                "id": {"videoId": "video-2"},
                "snippet": {"title": "Title", "description": "Text"},
            }]},
            {"items": [{
                "id": "video-2",
                "statistics": {"viewCount": "120", "likeCount": "9", "commentCount": "3"},
            }]},
        ]

        with patch("backend.ingestion.get_search_query", return_value="climate"):
            [record] = fetch_youtube()

        self.assertEqual((record["views"], record["likes"], record["comments"]), (120, 9, 3))

    @patch("backend.ingestion._request_json")
    def test_bluesky_search_follows_cursor_and_normalizes_public_metrics(self, request_json):
        request_json.side_effect = [
            {
                "posts": [{
                    "uri": "at://did:plc:abc/app.bsky.feed.post/key-1",
                    "record": {"text": "Climate report", "createdAt": "2026-12-29T10:00:00Z", "langs": ["en"]},
                    "author": {"did": "did:plc:abc", "handle": "reader.example", "displayName": "Reader"},
                    "likeCount": 4,
                    "replyCount": 2,
                    "repostCount": 1,
                }],
                "cursor": "page-two",
            },
            {
                "posts": [{
                    "uri": "at://did:plc:def/app.bsky.feed.post/key-2",
                    "record": {"text": "Another post"},
                    "author": {"handle": "writer.example"},
                }],
            },
        ]

        with patch("backend.ingestion.get_search_query", return_value="climate"):
            records = fetch_bluesky()

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["url"], "https://bsky.app/profile/reader.example/post/key-1")
        self.assertEqual(records[0]["likes"], 4)
        self.assertEqual(records[0]["shares"], 1)
        self.assertIsNone(records[1]["likes"])
        self.assertEqual(request_json.call_count, 2)
        self.assertEqual(request_json.call_args_list[1].args[1]["cursor"], "page-two")

    @patch("backend.ingestion._request_json")
    def test_mastodon_status_search_cleans_html_and_preserves_returned_metrics(self, request_json):
        request_json.return_value = {"statuses": [{
            "id": "status-1",
            "content": "<p>Public <strong>climate</strong> update</p>",
            "created_at": "2026-12-29T10:00:00Z",
            "url": "https://mastodon.example/@author/1",
            "language": "en",
            "favourites_count": 8,
            "replies_count": 3,
            "reblogs_count": 2,
            "visibility": "public",
            "account": {"acct": "author"},
        }]}
        with patch("backend.ingestion.settings.MASTODON_INSTANCE_URL", "https://mastodon.example"), patch(
            "backend.ingestion.settings.MASTODON_ACCESS_TOKEN", "test-token"
        ), patch("backend.ingestion.settings.SOCIAL_SEARCH_QUERY", "climate"), patch(
            "backend.ingestion.get_search_query", return_value="climate"
        ):
            [record] = fetch_mastodon()

        self.assertEqual(record["text"], "Public climate update")
        self.assertEqual(record["author"], "@author")
        self.assertEqual((record["likes"], record["comments"], record["shares"]), (8, 3, 2))
        self.assertEqual(request_json.call_args.args[1]["type"], "statuses")

    def test_mastodon_requires_search_access_or_public_hashtag_query(self):
        with patch("backend.ingestion.settings.MASTODON_INSTANCE_URL", "https://mastodon.example"), patch(
            "backend.ingestion.settings.MASTODON_ACCESS_TOKEN", ""
        ), patch("backend.ingestion.settings.SOCIAL_SEARCH_QUERY", "climate change"), patch(
            "backend.ingestion.get_search_query", return_value="climate change"
        ):
            with self.assertRaises(SourceError) as raised:
                fetch_mastodon()

        self.assertEqual(raised.exception.status, "Permission Required")

    @patch("backend.ingestion._request_bytes")
    def test_google_trends_feed_is_parsed_as_rss_without_invented_metrics(self, request_bytes):
        request_bytes.return_value = b"""<rss><channel><item>
          <title>Current search topic</title><link>https://trends.example/topic</link>
          <guid>topic-1</guid><pubDate>Tue, 29 Dec 2026 10:00:00 GMT</pubDate>
        </item></channel></rss>"""
        with patch("backend.ingestion.settings.GOOGLE_TRENDS_RSS_URL", "https://trends.example/rss"):
            [record] = fetch_google_trends_rss()
        self.assertEqual(record["source"], "Google Trends RSS")
        self.assertEqual(record["title"], "Current search topic")
        self.assertIsNone(record["views"])

    @patch("backend.ingestion.time.sleep")
    @patch("backend.ingestion.urlopen")
    def test_request_retries_rate_limit_with_bounded_retry_after(self, urlopen, sleep):
        rate_limit = HTTPError(
            "https://source.example",
            429,
            "rate limited",
            {"Retry-After": "1"},
            None,
        )
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b"payload"
        urlopen.side_effect = [rate_limit, response]

        payload = _request_bytes("https://source.example")

        self.assertEqual(payload, b"payload")
        sleep.assert_called_once_with(1.0)

    @patch("backend.ingestion.urlopen")
    def test_forbidden_api_response_is_reported_as_permission_required(self, urlopen):
        urlopen.side_effect = HTTPError("https://source.example", 403, "forbidden", {}, None)

        with self.assertRaises(SourceError) as raised:
            _request_bytes("https://source.example")

        self.assertEqual(raised.exception.status, "Permission Required")

    @patch("backend.ingestion._request_json")
    def test_reddit_sends_app_credentials_in_authorization_header(self, request_json):
        request_json.side_effect = [
            {"access_token": "temporary-token"},
            {"data": {"children": []}},
        ]

        with patch("backend.ingestion.settings.REDDIT_CLIENT_ID", "client-id"), patch(
            "backend.ingestion.settings.REDDIT_CLIENT_SECRET", "client-secret"
        ), patch("backend.ingestion.settings.REDDIT_USER_AGENT", "TrendTraceAI/1.0 by u/test-user"), patch(
            "backend.ingestion.get_search_query", return_value="climate"
        ):
            fetch_reddit()

        token_call = request_json.call_args_list[0]
        self.assertIn("Authorization", token_call.kwargs["headers"])
        self.assertTrue(token_call.kwargs["headers"]["Authorization"].startswith("Basic "))
        self.assertNotIn("Authorization", token_call.kwargs.get("params", {}))

    def test_tracked_keywords_are_included_in_provider_search_query(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine)
        with factory() as db:
            db.add_all([
                TrackedKeywordModel(keyword="climate change"),
                TrackedKeywordModel(keyword="energy"),
                TrackedKeywordModel(keyword="inactive", is_active=False),
            ])
            db.commit()
        with patch("backend.ingestion.SessionLocal", factory), patch(
            "backend.ingestion.settings.SOCIAL_SEARCH_QUERY", "technology"
        ):
            query = get_search_query()
        self.assertEqual(query, 'technology OR "climate change" OR energy')
        engine.dispose()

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
        provider = Provider("Test", lambda: [item, item, without_metrics])
        db.add(SourceStatusModel(
            name="Test",
            status="Syncing",
            detail="Prior sync did not finish.",
            last_checked=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=60),
        ))
        db.add(TrackedKeywordModel(keyword="upstream"))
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
        self.assertIsNotNone(stored.first_collected_at)
        self.assertIsNotNone(stored.verified_at)
        self.assertIsNone(missing_metrics.likes)
        self.assertIsNone(missing_metrics.comments)
        self.assertIsNone(missing_metrics.shares)
        self.assertIsNone(missing_metrics.views)
        self.assertIsNone(missing_metrics.timestamp)
        self.assertIsNone(missing_metrics.language)
        self.assertIsNone(missing_metrics.author_verified)
        self.assertEqual(db.scalar(select(SourceStatusModel.status)), "Connected")
        history = db.scalars(
            select(SyncHistoryModel).order_by(SyncHistoryModel.id.desc())
        ).first()
        self.assertEqual(history.records_collected, 2)
        self.assertEqual(history.records_fetched, 3)
        self.assertEqual(history.records_inserted, 2)
        self.assertEqual(history.records_duplicate, 1)
        snapshot = db.scalar(select(TrendSnapshotModel))
        self.assertEqual(
            (snapshot.keyword, snapshot.mentions, snapshot.engagement, snapshot.engagement_records),
            ("upstream", 1, 12, 1),
        )
        self.assertEqual(
            db.scalar(select(func.count()).select_from(SourceStatusModel)),
            1,
        )
        db.close()
        engine.dispose()

    def test_existing_records_are_counted_as_duplicates_on_repeated_forced_sync(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        db = Session(engine)
        item = _base_item("Test", "post-1", "A real upstream post")
        with patch("backend.ingestion.get_providers", return_value=[
            Provider("Test", lambda: [item]),
        ]):
            sync_sources(db, force=True)
            sync_sources(db, force=True)

        latest = db.scalars(
            select(SyncHistoryModel).order_by(SyncHistoryModel.id.desc())
        ).first()
        status = db.scalar(select(SourceStatusModel))
        self.assertEqual(latest.records_inserted, 0)
        self.assertEqual(latest.records_updated, 0)
        self.assertEqual(latest.records_duplicate, 1)
        self.assertEqual(status.records_inserted, 0)
        self.assertEqual(status.records_duplicate, 1)
        db.close()
        engine.dispose()

    def test_stale_sync_is_recovered_and_written_to_history(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)
        db = Session(engine)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(SourceStatusModel(
            name="Test",
            status="Syncing",
            detail="Collection started.",
            last_checked=now - timedelta(minutes=5),
        ))
        db.commit()

        recovered = recover_stale_syncs(db, now)
        duplicate_recoveries = recover_stale_syncs(db, now)

        status = db.scalar(select(SourceStatusModel))
        history = db.scalar(select(SyncHistoryModel))
        self.assertEqual(recovered, 1)
        self.assertEqual(duplicate_recoveries, 0)
        self.assertEqual(status.status, "Error")
        self.assertIn("ready to retry", status.detail)
        self.assertEqual(history.status, "Error")
        self.assertEqual(history.records_failed, 1)
        self.assertEqual(
            db.scalar(select(func.count()).select_from(SyncHistoryModel)),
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
