from __future__ import annotations

import base64
import hashlib
from html import unescape
from html.parser import HTMLParser
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .config import settings
from .database import (
    FeedItemModel,
    SessionLocal,
    SourceStatusModel,
    SyncHistoryModel,
    TrackedKeywordModel,
    TrendSnapshotModel,
)

USER_AGENT = "TrendTraceAI/1.0 (public social intelligence feed)"
REQUEST_TIMEOUT_SECONDS = 8
MAX_RETRIES = 2
logger = logging.getLogger(__name__)


class SourceError(RuntimeError):
    def __init__(self, message: str, status: str = "Error") -> None:
        super().__init__(message)
        self.status = status


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth and data.strip():
            self.parts.append(data.strip())


def _plain_text(value: Any) -> str:
    parser = _HTMLText()
    parser.feed(unescape(str(value or "")))
    text = " ".join(parser.parts)
    text = re.sub(r"(?:https?://|www\.)[^\s<>]+", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", unescape(text)).strip()


@dataclass(frozen=True)
class Provider:
    name: str
    fetch: Callable[[], list[dict[str, Any]]]
    missing_configuration: str | None = None
    minimum_interval_seconds: int = 0
    missing_status: str = "Credentials Required"


@dataclass(frozen=True)
class PersistenceCounts:
    inserted: int = 0
    updated: int = 0
    duplicate: int = 0
    failed: int = 0


def _request_bytes(
    url: str,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
) -> bytes:
    request_headers = {"User-Agent": USER_AGENT}
    request_headers.update(headers or {})
    request = Request(url, data=data, headers=request_headers)
    for attempt in range(MAX_RETRIES + 1):
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                payload = response.read(5 * 1024 * 1024 + 1)
                if len(payload) > 5 * 1024 * 1024:
                    raise SourceError("Upstream response exceeded the 5 MB ingestion limit.")
                return payload
        except HTTPError as error:
            if error.code == 429 and attempt < MAX_RETRIES:
                retry_after = error.headers.get("Retry-After", "") if error.headers else ""
                try:
                    delay = min(2.0, max(0.0, float(retry_after)))
                except ValueError:
                    delay = min(2.0, 0.25 * (2 ** attempt))
                time.sleep(delay)
                continue
            if error.code in {401, 403}:
                raise SourceError(
                    f"Upstream returned HTTP {error.code}; access was denied by the endpoint or its access policy.",
                    "Permission Required",
                ) from None
            if error.code == 429:
                raise SourceError("Upstream rate limit reached; retry after the provider's reset window.", "Rate Limited") from None
            if error.code >= 500:
                raise SourceError(f"Upstream returned HTTP {error.code}.", "Unavailable") from None
            raise SourceError(
                f"Upstream returned HTTP {error.code}; check the endpoint and provider response.",
            ) from None
        except (TimeoutError, URLError, OSError):
            if attempt < MAX_RETRIES:
                time.sleep(min(2.0, 0.25 * (2 ** attempt)))
                continue
            raise SourceError("Could not reach the upstream service after retries.", "Unavailable") from None
    raise SourceError("Could not reach the upstream service after retries.", "Unavailable")


def _request_json(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
) -> dict[str, Any]:
    if params:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}{urlencode(params, doseq=True)}"
    try:
        payload = json.loads(_request_bytes(url, headers, data))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise SourceError("Upstream returned an invalid JSON response.") from None
    if not isinstance(payload, dict):
        raise SourceError("Upstream returned an unexpected response.")
    if payload.get("error"):
        raise SourceError("Upstream rejected the request; check credentials, permissions, and API quota.")
    return payload


def _iso_timestamp(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000 if value > 10_000_000_000 else value, timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    value = str(value)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def _base_item(
    source: str,
    external_id: Any,
    title: Any,
    text: Any = "",
    **fields: Any,
) -> dict[str, Any]:
    body_text = _plain_text(text)
    title_text = _plain_text(title) or body_text
    return {
        "source": source,
        "external_id": str(external_id or fields.get("url") or title_text),
        "author": fields.get("author"),
        "author_verified": fields.get("author_verified"),
        "title": title_text[:1000],
        "text": body_text[:10000],
        "url": fields.get("url"),
        "timestamp": _iso_timestamp(fields.get("timestamp")),
        "language": fields.get("language"),
        "content_type": fields.get("content_type", "social"),
        "likes": fields.get("likes"),
        "comments": fields.get("comments"),
        "shares": fields.get("shares"),
        "views": fields.get("views"),
        "location": fields.get("location"),
        "raw_metadata": fields.get("raw_metadata", {}),
    }


def get_search_query() -> str:
    try:
        with SessionLocal() as db:
            tracked = db.scalars(
                select(TrackedKeywordModel.keyword)
                .where(TrackedKeywordModel.is_active.is_(True))
                .order_by(TrackedKeywordModel.keyword)
            ).all()
    except SQLAlchemyError:
        raise SourceError("Could not read tracked keywords; check the database connection and migrations.") from None
    terms = [settings.SOCIAL_SEARCH_QUERY.strip()] if settings.SOCIAL_SEARCH_QUERY.strip() else []
    terms.extend(f'"{keyword}"' if " " in keyword.strip() else keyword.strip() for keyword in tracked)
    query = " OR ".join(dict.fromkeys(term for term in terms if term))
    if len(query) > 1500:
        raise SourceError("The configured query and tracked keywords exceed the 1,500-character query limit.")
    return query


def _rss_text(element: ET.Element, name: str) -> str:
    for child in element.iter():
        if child.tag.rsplit("}", 1)[-1] == name:
            return "".join(child.itertext()).strip()
    return ""


def parse_rss(xml_bytes: bytes, source: str, feed_url: str | None = None) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        raise SourceError("The configured RSS feed is not valid XML.") from None

    items: list[dict[str, Any]] = []
    for entry in root.iter():
        if entry.tag.rsplit("}", 1)[-1] not in {"item", "entry"}:
            continue
        title = _rss_text(entry, "title")
        link = _rss_text(entry, "link")
        if not link:
            for child in entry:
                if child.tag.rsplit("}", 1)[-1] == "link":
                    link = child.attrib.get("href", "")
                    if link:
                        break
        published = _rss_text(entry, "pubDate") or _rss_text(entry, "published") or _rss_text(entry, "updated")
        publisher = _rss_text(entry, "source") or _rss_text(entry, "author")
        description = _rss_text(entry, "description") or _rss_text(entry, "content")
        metadata: dict[str, Any] = {"feed_url": feed_url}
        if source == "Google Trends RSS":
            related_titles = []
            related_urls = []
            for related in entry.iter():
                if related.tag.rsplit("}", 1)[-1] != "news_item":
                    continue
                related_title = _rss_text(related, "news_item_title")
                related_snippet = _rss_text(related, "news_item_snippet")
                related_url = _rss_text(related, "news_item_url")
                related_source = _rss_text(related, "news_item_source")
                if related_title:
                    related_titles.append(related_title)
                if related_snippet:
                    related_titles.append(related_snippet)
                if related_url:
                    related_urls.append(related_url)
                if related_source and not publisher:
                    publisher = related_source
            if related_titles:
                description = " ".join(related_titles)
            if related_urls:
                link = related_urls[0]
            metadata["approximate_search_traffic"] = _rss_text(entry, "approx_traffic") or None
            metadata["related_article_urls"] = related_urls
        guid = _rss_text(entry, "guid") or _rss_text(entry, "id")
        if not title or not (link or guid):
            continue
        is_feed_link = bool(feed_url and link.rstrip("/") == feed_url.rstrip("/"))
        if source == "Google Trends RSS" and feed_url:
            identity = "|".join((source, feed_url, title.casefold(), published))
            external_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        elif guid:
            external_id = guid
        elif link and not is_feed_link:
            external_id = link
        else:
            identity = "|".join((source, feed_url or "", title.casefold(), published))
            external_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        item_url = None if is_feed_link else link
        items.append(_base_item(
            source,
            external_id,
            title,
            description,
            author=publisher or None,
            url=item_url or None,
            timestamp=published,
            content_type="news",
            raw_metadata=metadata,
        ))
    return items[:50]


def fetch_rss() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    urls = [url.strip() for url in settings.NEWS_RSS_URLS.splitlines() if url.strip()]
    for url in urls[:5]:
        items.extend(parse_rss(_request_bytes(url), "News RSS", feed_url=url))
    return items


def fetch_google_trends_rss() -> list[dict[str, Any]]:
    url = settings.GOOGLE_TRENDS_RSS_URL.strip()
    if not url:
        return []
    return parse_rss(_request_bytes(url), "Google Trends RSS", feed_url=url)


def _unsupported_source() -> list[dict[str, Any]]:
    raise SourceError("This source has no enabled collector in this build.", "Unavailable")


def fetch_gdelt() -> list[dict[str, Any]]:
    root = settings.GDELT_API_URL.rstrip("/")
    endpoint = root if root.endswith("/doc/doc") else f"{root}/doc/doc"
    result = _request_json(endpoint, {
        "query": get_search_query(),
        "mode": "ArtList",
        "format": "json",
        "sort": "DateDesc",
        "maxrecords": 50,
    })
    items = []
    for article in result.get("articles", []):
        items.append(_base_item(
            "GDELT",
            article.get("url"),
            article.get("title"),
            author=article.get("domain"),
            url=article.get("url"),
            timestamp=article.get("seendate"),
            language=article.get("language"),
            location=article.get("sourcecountry"),
            content_type="news",
            raw_metadata={"domain": article.get("domain")},
        ))
    return items


def search_gdelt_evidence(claim: str, limit: int = 8) -> list[dict[str, Any]]:
    root = settings.GDELT_API_URL.rstrip("/")
    endpoint = root if root.endswith("/doc/doc") else f"{root}/doc/doc"
    result = _request_json(endpoint, {
        "query": " ".join(claim.split()),
        "mode": "ArtList",
        "format": "json",
        "sort": "DateDesc",
        "maxrecords": max(1, min(limit, 20)),
    })
    articles = result.get("articles", [])
    if not isinstance(articles, list):
        raise SourceError("GDELT returned an unexpected article list.")
    evidence = []
    seen_urls: set[str] = set()
    for article in articles:
        if not isinstance(article, dict):
            continue
        title = str(article.get("title") or "").strip()
        url = str(article.get("url") or "").strip()
        if not title or not url.startswith(("https://", "http://")) or url in seen_urls:
            continue
        seen_urls.add(url)
        published = _iso_timestamp(article.get("seendate"))
        evidence.append({
            "title": title,
            "url": url,
            "source": str(article.get("domain") or "").strip() or None,
            "published_at": published.isoformat() + "Z" if published else None,
        })
        if len(evidence) >= limit:
            break
    return evidence


def fetch_reddit() -> list[dict[str, Any]]:
    user_agent = settings.REDDIT_USER_AGENT.strip()
    if not user_agent or "replace-with-your-reddit-username" in user_agent.lower():
        raise SourceError(
            "Set REDDIT_USER_AGENT to a descriptive application identity before using Reddit.",
            "Credentials Required",
        )
    credentials = f"{settings.REDDIT_CLIENT_ID}:{settings.REDDIT_CLIENT_SECRET}".encode()
    basic = base64.b64encode(credentials).decode("ascii")
    token = _request_json(
        "https://www.reddit.com/api/v1/access_token",
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": user_agent,
        },
        data=urlencode({"grant_type": "client_credentials"}).encode(),
    ).get("access_token")
    if not token:
        raise SourceError("Reddit did not issue an application access token.")
    result = _request_json(
        "https://oauth.reddit.com/search.json",
        {"q": get_search_query(), "sort": "new", "limit": 50, "t": "day"},
        {"Authorization": f"Bearer {token}", "User-Agent": user_agent},
    )
    items = []
    for post in result.get("data", {}).get("children", []):
        data = post.get("data", {})
        items.append(_base_item(
            "Reddit",
            data.get("id"),
            data.get("title"),
            data.get("selftext"),
            author=f"u/{data['author']}" if data.get("author") else None,
            url=f"https://www.reddit.com{data.get('permalink', '')}",
            timestamp=data.get("created_utc"),
            likes=data.get("score"),
            comments=data.get("num_comments"),
            location=None,
            raw_metadata={"subreddit": data.get("subreddit")},
        ))
    return items


def fetch_youtube() -> list[dict[str, Any]]:
    result = _request_json(
        "https://www.googleapis.com/youtube/v3/search",
        {
            "key": settings.YOUTUBE_API_KEY,
            "part": "snippet",
            "type": "video",
            "order": "date",
            "maxResults": 25,
            "q": re.sub(r"\s+OR\s+", "|", get_search_query(), flags=re.IGNORECASE),
        },
    )
    search_items = result.get("items", [])
    video_ids = [
        item.get("id", {}).get("videoId")
        for item in search_items
        if item.get("id", {}).get("videoId")
    ]
    statistics: dict[str, dict[str, Any]] = {}
    if video_ids:
        detail_result = _request_json(
            "https://www.googleapis.com/youtube/v3/videos",
            {
                "key": settings.YOUTUBE_API_KEY,
                "part": "statistics",
                "id": ",".join(video_ids),
            },
        )
        statistics = {
            video.get("id"): video.get("statistics", {})
            for video in detail_result.get("items", [])
        }
    items = []
    for video in search_items:
        snippet = video.get("snippet", {})
        video_id = video.get("id", {}).get("videoId")
        if not video_id:
            continue
        metrics = statistics.get(video_id, {})
        items.append(_base_item(
            "YouTube",
            video_id,
            snippet.get("title"),
            snippet.get("description"),
            author=snippet.get("channelTitle"),
            url=f"https://www.youtube.com/watch?v={video_id}",
            timestamp=snippet.get("publishedAt"),
            language=snippet.get("defaultLanguage") or snippet.get("defaultAudioLanguage"),
            content_type="video",
            views=int(metrics["viewCount"]) if metrics.get("viewCount") is not None else None,
            likes=int(metrics["likeCount"]) if metrics.get("likeCount") is not None else None,
            comments=int(metrics["commentCount"]) if metrics.get("commentCount") is not None else None,
        ))
    return items


def fetch_bluesky() -> list[dict[str, Any]]:
    endpoint = f"{settings.BLUESKY_API_URL.rstrip('/')}/xrpc/app.bsky.feed.searchPosts"
    cursor: str | None = None
    items: list[dict[str, Any]] = []
    for _ in range(2):
        params: dict[str, Any] = {
            "q": get_search_query(),
            "limit": 100,
        }
        if cursor:
            params["cursor"] = cursor
        result = _request_json(endpoint, params)
        posts = result.get("posts", [])
        for post in posts:
            record = post.get("record") or {}
            author = post.get("author") or {}
            uri = str(post.get("uri") or "")
            if not uri:
                continue
            parts = uri.split("/")
            rkey = parts[-1] if len(parts) >= 3 else ""
            handle = author.get("handle")
            items.append(_base_item(
                "Bluesky",
                uri,
                record.get("text"),
                record.get("text"),
                author=author.get("displayName") or handle,
                url=f"https://bsky.app/profile/{handle}/post/{rkey}" if handle and rkey else None,
                timestamp=record.get("createdAt") or post.get("indexedAt"),
                language=(record.get("langs") or [None])[0],
                likes=post.get("likeCount"),
                comments=post.get("replyCount"),
                shares=post.get("repostCount"),
                raw_metadata={"did": author.get("did"), "uri": uri},
            ))
        cursor = result.get("cursor")
        if not cursor or not posts:
            break
    return items


def fetch_mastodon() -> list[dict[str, Any]]:
    instance = settings.MASTODON_INSTANCE_URL.strip().rstrip("/")
    parsed = urlparse(instance)
    if not instance:
        raise SourceError("Set MASTODON_INSTANCE_URL to an instance you are permitted to query.", "Not Configured")
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise SourceError("MASTODON_INSTANCE_URL must be an HTTPS instance URL without embedded credentials.")

    headers = {}
    if settings.MASTODON_ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {settings.MASTODON_ACCESS_TOKEN}"
        result = _request_json(
            f"{instance}/api/v2/search",
            {"q": get_search_query(), "type": "statuses", "limit": 40},
            headers,
        )
        statuses = result.get("statuses", [])
    else:
        tags = re.findall(r"#([A-Za-z0-9_]+)", get_search_query())
        if not tags:
            raise SourceError(
                "Configure MASTODON_ACCESS_TOKEN for status search, or include #hashtags in SOCIAL_SEARCH_QUERY for public hashtag timelines.",
                "Permission Required",
            )
        statuses = []
        for tag in tags[:5]:
            payload = json.loads(_request_bytes(
                f"{instance}/api/v1/timelines/tag/{quote(tag, safe='')}"
                f"?{urlencode({'limit': 40})}",
            ))
            if isinstance(payload, list):
                statuses.extend(payload)

    items = []
    for status in statuses:
        if status.get("visibility") != "public":
            continue
        account = status.get("account", {})
        account_name = account.get("acct") or account.get("username")
        status_id = status.get("id")
        text = _plain_text(status.get("content"))
        items.append(_base_item(
            "Mastodon",
            status_id,
            text[:300] or "Mastodon status",
            text,
            author=f"@{account_name}" if account_name else None,
            url=status.get("url"),
            timestamp=status.get("created_at"),
            language=status.get("language"),
            likes=status.get("favourites_count"),
            comments=status.get("replies_count"),
            shares=status.get("reblogs_count"),
            raw_metadata={"instance": parsed.netloc, "visibility": status.get("visibility")},
        ))
    return items


def fetch_x() -> list[dict[str, Any]]:
    result = _request_json(
        "https://api.x.com/2/tweets/search/recent",
        {
            "query": get_search_query(),
            "max_results": 100,
            "tweet.fields": "created_at,public_metrics,lang,author_id",
            "expansions": "author_id",
            "user.fields": "username,verified",
        },
        {"Authorization": f"Bearer {settings.X_BEARER_TOKEN}"},
    )
    users = {
        user.get("id"): user
        for user in result.get("includes", {}).get("users", [])
    }
    items = []
    for post in result.get("data", []):
        user = users.get(post.get("author_id"), {})
        metrics = post.get("public_metrics", {})
        user_name = user.get("username")
        items.append(_base_item(
            "X",
            post.get("id"),
            post.get("text"),
            author=f"@{user_name}" if user_name else None,
            author_verified=user.get("verified"),
            url=f"https://x.com/{user_name}/status/{post.get('id')}" if user_name else f"https://x.com/i/web/status/{post.get('id')}",
            timestamp=post.get("created_at"),
            language=post.get("lang"),
            likes=metrics.get("like_count"),
            comments=metrics.get("reply_count"),
            shares=metrics.get("retweet_count"),
            views=metrics.get("impression_count"),
        ))
    return items


def fetch_instagram() -> list[dict[str, Any]]:
    result = _request_json(
        f"https://graph.facebook.com/{settings.META_API_VERSION}/{settings.INSTAGRAM_USER_ID}/media",
        {
            "fields": "id,caption,media_type,permalink,timestamp,username,like_count,comments_count",
            "limit": 50,
        },
        {"Authorization": f"Bearer {settings.META_ACCESS_TOKEN}"},
    )
    items = []
    for media in result.get("data", []):
        items.append(_base_item(
            "Instagram",
            media.get("id"),
            media.get("caption") or "Instagram media",
            author=f"@{media['username']}" if media.get("username") else None,
            url=media.get("permalink"),
            timestamp=media.get("timestamp"),
            likes=media.get("like_count"),
            comments=media.get("comments_count"),
            content_type=str(media.get("media_type", "social")).lower(),
        ))
    return items


def fetch_facebook() -> list[dict[str, Any]]:
    result = _request_json(
        f"https://graph.facebook.com/{settings.META_API_VERSION}/{settings.META_PAGE_ID}/feed",
        {"fields": "id,message,story,permalink_url,created_time,from", "limit": 50},
        {"Authorization": f"Bearer {settings.META_ACCESS_TOKEN}"},
    )
    items = []
    for post in result.get("data", []):
        items.append(_base_item(
            "Facebook",
            post.get("id"),
            post.get("message") or post.get("story"),
            author=post.get("from", {}).get("name"),
            url=post.get("permalink_url"),
            timestamp=post.get("created_time"),
            raw_metadata={"page_id": settings.META_PAGE_ID},
        ))
    return items


def fetch_linkedin() -> list[dict[str, Any]]:
    result = _request_json(
        "https://api.linkedin.com/rest/posts",
        {"author": settings.LINKEDIN_AUTHOR_URN, "q": "author", "count": 50},
        {
            "Authorization": f"Bearer {settings.LINKEDIN_ACCESS_TOKEN}",
            "LinkedIn-Version": settings.LINKEDIN_API_VERSION,
            "X-Restli-Protocol-Version": "2.0.0",
        },
    )
    items = []
    for post in result.get("elements", []):
        content = post.get("commentary") or post.get("description") or ""
        post_id = post.get("id")
        items.append(_base_item(
            "LinkedIn",
            post_id,
            content[:300] or "LinkedIn post",
            content,
            author=post.get("author"),
            url=f"https://www.linkedin.com/feed/update/{post_id}" if post_id else None,
            timestamp=post.get("publishedAt"),
            content_type="social",
        ))
    return items


def get_providers() -> list[Provider]:
    return [
        Provider(
            "Reddit",
            fetch_reddit,
            None if (
                settings.REDDIT_CLIENT_ID
                and settings.REDDIT_CLIENT_SECRET
                and settings.REDDIT_USER_AGENT.strip()
                and "replace-with-your-reddit-username" not in settings.REDDIT_USER_AGENT.lower()
            )
            else "Set Reddit app credentials and a descriptive REDDIT_USER_AGENT to connect the official API.",
        ),
        Provider(
            "YouTube",
            fetch_youtube,
            None if settings.YOUTUBE_API_KEY
            else "Set YOUTUBE_API_KEY to connect the YouTube Data API.",
            max(1200, settings.YOUTUBE_SYNC_INTERVAL_SECONDS),
        ),
        Provider(
            "X",
            fetch_x,
            None if settings.X_BEARER_TOKEN
            else "Set X_BEARER_TOKEN to connect X API v2 recent search.",
        ),
        Provider(
            "Instagram",
            fetch_instagram,
            None if settings.META_ACCESS_TOKEN and settings.INSTAGRAM_USER_ID
            else "Set META_ACCESS_TOKEN and INSTAGRAM_USER_ID for an authorized Instagram Graph API account.",
        ),
        Provider(
            "Facebook",
            fetch_facebook,
            None if settings.META_ACCESS_TOKEN and settings.META_PAGE_ID
            else "Set META_ACCESS_TOKEN and META_PAGE_ID for an authorized Facebook Page.",
        ),
        Provider(
            "LinkedIn",
            fetch_linkedin,
            None if settings.LINKEDIN_ACCESS_TOKEN and settings.LINKEDIN_AUTHOR_URN
            else "Set LINKEDIN_ACCESS_TOKEN and LINKEDIN_AUTHOR_URN for an authorized LinkedIn organization.",
        ),
        Provider(
            "GDELT",
            fetch_gdelt,
            None if settings.GDELT_API_URL.strip()
            else "Set GDELT_API_URL to the GDELT DOC API base URL.",
        ),
        Provider(
            "News RSS",
            fetch_rss,
            None if settings.NEWS_RSS_URLS.strip()
            else "Set NEWS_RSS_URLS to one or more RSS or Atom feed URLs.",
            missing_status="Not Configured",
        ),
        Provider(
            "Bluesky",
            fetch_bluesky,
        ),
        Provider(
            "Mastodon",
            fetch_mastodon,
            None if settings.MASTODON_INSTANCE_URL.strip()
            else "Set MASTODON_INSTANCE_URL to a public or authorized instance.",
            missing_status="Not Configured",
        ),
        Provider(
            "Google Trends RSS",
            fetch_google_trends_rss,
            None if settings.GOOGLE_TRENDS_RSS_URL.strip()
            else "Optionally set GOOGLE_TRENDS_RSS_URL; this feed is not the limited-access official Trends API.",
            missing_status="Not Configured",
        ),
        Provider(
            "Google Trends API",
            _unsupported_source,
            "Official API access is limited to accepted alpha testers; no API connector is enabled.",
            missing_status="Permission Required",
        ),
        Provider(
            "TikTok",
            _unsupported_source,
            "No general keyword-search connector is enabled; approved TikTok products have narrower access.",
            missing_status="Unavailable",
        ),
        Provider(
            "Public Web",
            _unsupported_source,
            "Arbitrary-page crawling is not enabled; use configured RSS/Atom feeds or GDELT.",
            missing_status="Unavailable",
        ),
    ]


def _ensure_status_rows(db: Session, providers: list[Provider]) -> dict[str, SourceStatusModel]:
    for provider in providers:
        values = {
            "name": provider.name,
            "status": "Not Synced",
            "detail": "Waiting for the first live sync.",
            "last_checked": None,
            "items_synced": 0,
            "records_fetched": 0,
            "records_inserted": 0,
            "records_updated": 0,
            "records_duplicate": 0,
            "records_failed": 0,
        }
        dialect_name = db.get_bind().dialect.name
        if dialect_name == "sqlite":
            statement = sqlite_insert(SourceStatusModel).values(**values).on_conflict_do_nothing(
                index_elements=[SourceStatusModel.name]
            )
        elif dialect_name == "postgresql":
            statement = postgresql_insert(SourceStatusModel).values(**values).on_conflict_do_nothing(
                index_elements=[SourceStatusModel.name]
            )
        else:
            if db.scalar(select(SourceStatusModel.id).where(SourceStatusModel.name == provider.name)) is not None:
                continue
            db.add(SourceStatusModel(**values))
            continue
        db.execute(statement)
    db.commit()
    return {
        row.name: row
        for row in db.scalars(select(SourceStatusModel)).all()
    }


def recover_stale_syncs(db: Session, now: datetime | None = None) -> int:
    current_time = now or datetime.now(timezone.utc).replace(tzinfo=None)
    stale_after = max(30, REQUEST_TIMEOUT_SECONDS * (MAX_RETRIES + 1) + 2)
    recovered = 0
    for row in db.scalars(
        select(SourceStatusModel).where(SourceStatusModel.status == "Syncing")
    ).all():
        if row.last_checked and (current_time - row.last_checked).total_seconds() < stale_after:
            continue
        message = "A previous collection job did not finish; the source is ready to retry."
        statement = update(SourceStatusModel).where(
            SourceStatusModel.id == row.id,
            SourceStatusModel.status == "Syncing",
        )
        if row.last_checked is None:
            statement = statement.where(SourceStatusModel.last_checked.is_(None))
        else:
            statement = statement.where(
                SourceStatusModel.last_checked <= current_time - timedelta(seconds=stale_after)
            )
        result = db.execute(statement.values(
            status="Error",
            detail=message,
            error_message=message,
            records_fetched=0,
            records_inserted=0,
            records_updated=0,
            records_duplicate=0,
            records_failed=1,
        ))
        if result.rowcount != 1:
            continue
        db.add(SyncHistoryModel(
            source_name=row.name,
            started_at=row.last_checked or current_time,
            completed_at=current_time,
            status="Error",
            records_collected=0,
            records_failed=1,
            error_message=message,
        ))
        recovered += 1
    if recovered:
        db.commit()
    return recovered


def _unique_items(
    provider_name: str,
    items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int, int]:
    unique: list[dict[str, Any]] = []
    seen_external_ids: set[str] = set()
    duplicates = 0
    failed = 0
    for item in items:
        if not isinstance(item, dict):
            failed += 1
            continue
        external_id = str(item.get("external_id") or "").strip()
        title = str(item.get("title") or "").strip()
        url = item.get("url")
        parsed_url = urlparse(str(url)) if url else None
        if (
            item.get("source") != provider_name
            or not external_id
            or not title
            or (
                url is not None
                and (
                    parsed_url is None
                    or parsed_url.scheme not in {"http", "https"}
                    or not parsed_url.netloc
                )
            )
        ):
            failed += 1
            continue
        if external_id in seen_external_ids:
            duplicates += 1
            continue
        seen_external_ids.add(external_id)
        unique.append(item)
    return unique, duplicates, failed


def _persist_items(
    db: Session,
    provider_name: str,
    items: list[dict[str, Any]],
    collected_at: datetime,
) -> PersistenceCounts:
    inserted = 0
    updated = 0
    duplicate = 0
    for item in items:
        external_id = str(item["external_id"])
        existing = db.scalar(select(FeedItemModel).where(
            FeedItemModel.source == provider_name,
            FeedItemModel.external_id == external_id,
        ))
        is_new = existing is None
        if is_new:
            existing = FeedItemModel(
                source=provider_name,
                external_id=external_id,
                title=item["title"],
                first_collected_at=collected_at,
            )
            db.add(existing)
            inserted += 1
        fields = {
            "author": item.get("author"),
            "author_verified": item.get("author_verified"),
            "title": item["title"],
            "text": item.get("text"),
            "url": item.get("url"),
            "timestamp": item.get("timestamp"),
            "language": item.get("language"),
            "content_type": item.get("content_type"),
            "likes": item.get("likes"),
            "comments": item.get("comments"),
            "shares": item.get("shares"),
            "views": item.get("views"),
            "location": item.get("location"),
            "raw_metadata": item.get("raw_metadata") or {},
        }
        changed = is_new or any(getattr(existing, field) != value for field, value in fields.items())
        if not is_new and changed:
            updated += 1
        elif not is_new:
            duplicate += 1
        for field, value in fields.items():
            setattr(existing, field, value)
        existing.collected_at = collected_at
        existing.verified_at = collected_at
    return PersistenceCounts(inserted=inserted, updated=updated, duplicate=duplicate)


def sync_sources(db: Session, force: bool = False) -> None:
    providers = get_providers()
    statuses = _ensure_status_rows(db, providers)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    recover_stale_syncs(db, now)
    due: list[Provider] = []

    for provider in providers:
        status = statuses[provider.name]
        interval = max(15, settings.SYNC_INTERVAL_SECONDS, provider.minimum_interval_seconds)
        if provider.missing_configuration:
            status.status = provider.missing_status
            status.detail = provider.missing_configuration
            status.error_message = None
        else:
            stale_sync = status.status == "Syncing"
            if stale_sync:
                stale_after = max(30, REQUEST_TIMEOUT_SECONDS * 3)
                if status.last_checked and (now - status.last_checked).total_seconds() < stale_after:
                    continue
                query = update(SourceStatusModel).where(
                    SourceStatusModel.id == status.id,
                    SourceStatusModel.status == "Syncing",
                )
                if status.last_checked is None:
                    query = query.where(SourceStatusModel.last_checked.is_(None))
                else:
                    query = query.where(
                        SourceStatusModel.last_checked <= now - timedelta(seconds=stale_after)
                    )
            elif force or status.last_checked is None or (now - status.last_checked).total_seconds() >= interval:
                query = update(SourceStatusModel).where(
                    SourceStatusModel.id == status.id,
                    SourceStatusModel.status != "Syncing",
                )
                if not force and status.last_checked is not None:
                    query = query.where(
                        SourceStatusModel.last_checked <= now - timedelta(seconds=interval)
                    )
            else:
                continue
            result = db.execute(query.values(
                status="Syncing",
                detail="Fetching the latest public or authorized source records.",
                last_checked=now,
                error_message=None,
                records_fetched=0,
                records_inserted=0,
                records_updated=0,
                records_duplicate=0,
                records_failed=0,
            ))
            if result.rowcount:
                due.append(provider)
    db.commit()

    if not due:
        return

    results: dict[str, tuple[list[dict[str, Any]] | None, str | None, str]] = {}
    with ThreadPoolExecutor(max_workers=min(8, len(due))) as pool:
        futures = {pool.submit(provider.fetch): provider.name for provider in due}
        for future in as_completed(futures):
            source_name = futures[future]
            try:
                results[source_name] = (future.result(), None, "Connected")
            except SourceError as error:
                results[source_name] = (None, str(error), error.status)
            except Exception:
                logger.error(
                    "Unexpected sync failure for %s (%s)",
                    source_name,
                    type(future.exception()).__name__,
                )
                results[source_name] = (
                    None,
                    "The source sync failed unexpectedly; check the backend logs.",
                    "Error",
                )

    completed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    for provider in due:
        status = statuses[provider.name]
        items, error_message, result_status = results[provider.name]
        if error_message:
            status.status = result_status
            status.error_message = error_message
            status.detail = error_message
            status.items_synced = 0
            status.records_fetched = 0
            status.records_inserted = 0
            status.records_updated = 0
            status.records_duplicate = 0
            status.records_failed = 1
            db.add(SyncHistoryModel(
                source_name=provider.name,
                started_at=now,
                completed_at=completed_at,
                status=result_status,
                records_collected=0,
                records_failed=1,
                error_message=error_message,
            ))
            continue
        assert items is not None
        unique_items, batch_duplicates, invalid_items = _unique_items(provider.name, items)
        counts = _persist_items(db, provider.name, unique_items, completed_at)
        duplicate_count = counts.duplicate + batch_duplicates
        fetched_count = len(items)
        status.status = "Connected"
        status.error_message = None
        status.items_synced = fetched_count
        status.last_success_at = completed_at
        status.records_fetched = fetched_count
        status.records_inserted = counts.inserted
        status.records_updated = counts.updated
        status.records_duplicate = duplicate_count
        status.records_failed = counts.failed + invalid_items
        status.detail = (
            f"Fetch returned {fetched_count}; inserted {counts.inserted}, updated "
            f"{counts.updated}, duplicates {duplicate_count}, failed {counts.failed + invalid_items}."
        )
        db.add(SyncHistoryModel(
            source_name=provider.name,
            started_at=now,
            completed_at=completed_at,
            status="Connected",
            records_collected=len(unique_items),
            records_fetched=fetched_count,
            records_inserted=counts.inserted,
            records_updated=counts.updated,
            records_duplicate=duplicate_count,
            records_failed=counts.failed + invalid_items,
        ))
        tracked_keywords = db.scalars(
            select(TrackedKeywordModel).where(TrackedKeywordModel.is_active.is_(True))
        ).all()
        for tracked in tracked_keywords:
            pattern = re.compile(
                rf"(?<!\w){re.escape(tracked.keyword.casefold())}(?!\w)",
                flags=re.IGNORECASE,
            )
            matching = [
                item for item in unique_items
                if pattern.search(f"{item.get('title', '')} {item.get('text', '')}")
            ]
            engagement_values = [
                sum(value for value in (item.get("likes"), item.get("comments"), item.get("shares")) if value is not None)
                for item in matching
                if any(value is not None for value in (item.get("likes"), item.get("comments"), item.get("shares")))
            ]
            db.add(TrendSnapshotModel(
                keyword=tracked.keyword,
                platform=provider.name,
                mentions=len(matching),
                engagement=sum(engagement_values) if engagement_values else None,
                engagement_records=len(engagement_values),
                recorded_at=completed_at,
            ))
    db.commit()


def serialize_source_status(row: SourceStatusModel) -> dict[str, Any]:
    return {
        "name": row.name,
        "status": row.status,
        "detail": row.detail,
        "last_checked": row.last_checked.isoformat() + "Z" if row.last_checked else None,
        "last_attempted_at": row.last_checked.isoformat() + "Z" if row.last_checked else None,
        "last_success_at": row.last_success_at.isoformat() + "Z" if row.last_success_at else None,
        "items_synced": row.items_synced or 0,
        "records_fetched": row.records_fetched or 0,
        "records_inserted": row.records_inserted or 0,
        "records_updated": row.records_updated or 0,
        "records_duplicate": row.records_duplicate or 0,
        "records_failed": row.records_failed or 0,
        "error_message": row.error_message,
    }


def serialize_feed_item(item: FeedItemModel) -> dict[str, Any]:
    timestamp = item.timestamp
    if timestamp and timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return {
        "id": item.id,
        "external_id": item.external_id,
        "source": item.source,
        "author": item.author,
        "author_verified": item.author_verified,
        "title": item.title,
        "text": item.text or "",
        "url": item.url,
        "timestamp": timestamp.isoformat() if timestamp else None,
        "collected_at": item.collected_at.isoformat() + "Z" if item.collected_at else None,
        "first_collected_at": (
            item.first_collected_at.isoformat() + "Z" if item.first_collected_at else None
        ),
        "verified_at": item.verified_at.isoformat() + "Z" if item.verified_at else None,
        "verification_status": "Live fetch verified" if item.verified_at else "Unverified historical",
        "language": item.language,
        "likes": item.likes,
        "comments": item.comments,
        "shares": item.shares,
        "views": item.views,
        "location": item.location,
        "content_type": item.content_type,
        "engagement_count": (
            sum(value for value in (item.likes, item.comments, item.shares) if value is not None)
            if any(value is not None for value in (item.likes, item.comments, item.shares))
            else None
        ),
        "source_metadata": item.raw_metadata or {},
    }
