from __future__ import annotations

import base64
import json
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import settings
from .database import FeedItemModel, SourceStatusModel

USER_AGENT = "TrendTraceAI/1.0 (public social intelligence feed)"
REQUEST_TIMEOUT_SECONDS = 8
logger = logging.getLogger(__name__)


class SourceError(RuntimeError):
    pass


@dataclass(frozen=True)
class Provider:
    name: str
    fetch: Callable[[], list[dict[str, Any]]]
    missing_configuration: str | None = None
    minimum_interval_seconds: int = 0


def _request_bytes(
    url: str,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
) -> bytes:
    request_headers = {"User-Agent": USER_AGENT}
    request_headers.update(headers or {})
    request = Request(url, data=data, headers=request_headers)
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            payload = response.read(5 * 1024 * 1024 + 1)
            if len(payload) > 5 * 1024 * 1024:
                raise SourceError("Upstream response exceeded the 5 MB ingestion limit.")
            return payload
    except HTTPError as error:
        raise SourceError(
            f"Upstream returned HTTP {error.code}; check credentials, permissions, and API quota."
        ) from None
    except (TimeoutError, URLError, OSError):
        raise SourceError("Could not reach the upstream service; retry after checking connectivity.") from None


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
    title_text = re.sub(r"\s+", " ", str(title or "")).strip()
    body_text = re.sub(r"\s+", " ", str(text or "")).strip()
    return {
        "source": source,
        "external_id": str(external_id or fields.get("url") or title_text),
        "author": fields.get("author"),
        "author_verified": fields.get("author_verified"),
        "title": title_text[:1000] or "(untitled item)",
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


def _rss_text(element: ET.Element, name: str) -> str:
    for child in element.iter():
        if child.tag.rsplit("}", 1)[-1] == name:
            return "".join(child.itertext()).strip()
    return ""


def parse_rss(xml_bytes: bytes, source: str) -> list[dict[str, Any]]:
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
        guid = _rss_text(entry, "guid") or _rss_text(entry, "id") or link
        if not title or not (link or guid):
            continue
        published = _rss_text(entry, "pubDate") or _rss_text(entry, "published") or _rss_text(entry, "updated")
        publisher = _rss_text(entry, "source") or _rss_text(entry, "author")
        items.append(_base_item(
            source,
            guid,
            title,
            _rss_text(entry, "description") or _rss_text(entry, "content"),
            author=publisher or None,
            url=link or None,
            timestamp=published,
            content_type="news",
        ))
    return items[:50]


def fetch_rss() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    urls = [url.strip() for url in settings.NEWS_RSS_URLS.splitlines() if url.strip()]
    for url in urls[:5]:
        items.extend(parse_rss(_request_bytes(url), "News RSS"))
    return items


def fetch_gdelt() -> list[dict[str, Any]]:
    root = settings.GDELT_API_URL.rstrip("/")
    endpoint = root if root.endswith("/doc/doc") else f"{root}/doc/doc"
    result = _request_json(endpoint, {
        "query": settings.SOCIAL_SEARCH_QUERY,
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
    credentials = f"{settings.REDDIT_CLIENT_ID}:{settings.REDDIT_CLIENT_SECRET}".encode()
    basic = base64.b64encode(credentials).decode("ascii")
    token = _request_json(
        "https://www.reddit.com/api/v1/access_token",
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data=urlencode({"grant_type": "client_credentials"}).encode(),
    ).get("access_token")
    if not token:
        raise SourceError("Reddit did not issue an application access token.")
    result = _request_json(
        "https://oauth.reddit.com/search.json",
        {"q": settings.SOCIAL_SEARCH_QUERY, "sort": "new", "limit": 50, "t": "day"},
        {"Authorization": f"Bearer {token}"},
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
            "q": settings.SOCIAL_SEARCH_QUERY,
        },
    )
    items = []
    for video in result.get("items", []):
        snippet = video.get("snippet", {})
        video_id = video.get("id", {}).get("videoId")
        if not video_id:
            continue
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
        ))
    return items


def fetch_x() -> list[dict[str, Any]]:
    result = _request_json(
        "https://api.x.com/2/tweets/search/recent",
        {
            "query": settings.SOCIAL_SEARCH_QUERY,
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
            None if settings.REDDIT_CLIENT_ID and settings.REDDIT_CLIENT_SECRET
            else "Set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET to connect the official Reddit API.",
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


def _persist_items(db: Session, provider_name: str, items: list[dict[str, Any]]) -> int:
    changed = 0
    for item in items:
        external_id = item["external_id"]
        existing = db.scalar(select(FeedItemModel).where(
            FeedItemModel.source == provider_name,
            FeedItemModel.external_id == external_id,
        ))
        if existing is None:
            existing = FeedItemModel(
                source=provider_name,
                external_id=external_id,
                title=item["title"],
            )
            db.add(existing)
        existing.author = item.get("author")
        existing.author_verified = item.get("author_verified")
        existing.text = item.get("text")
        existing.url = item.get("url")
        existing.timestamp = item["timestamp"]
        existing.language = item.get("language")
        existing.content_type = item.get("content_type")
        existing.likes = item.get("likes")
        existing.comments = item.get("comments")
        existing.shares = item.get("shares")
        existing.views = item.get("views")
        existing.location = item.get("location")
        existing.raw_metadata = item.get("raw_metadata") or {}
        changed += 1
    return changed


def sync_sources(db: Session, force: bool = False) -> None:
    providers = get_providers()
    statuses = _ensure_status_rows(db, providers)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    due: list[Provider] = []

    for provider in providers:
        status = statuses[provider.name]
        interval = max(15, settings.SYNC_INTERVAL_SECONDS, provider.minimum_interval_seconds)
        if provider.missing_configuration:
            status.status = "Not Configured"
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
            ))
            if result.rowcount:
                due.append(provider)
    db.commit()

    if not due:
        return

    results: dict[str, tuple[list[dict[str, Any]] | None, str | None]] = {}
    with ThreadPoolExecutor(max_workers=min(8, len(due))) as pool:
        futures = {pool.submit(provider.fetch): provider.name for provider in due}
        for future in as_completed(futures):
            source_name = futures[future]
            try:
                results[source_name] = (future.result(), None)
            except SourceError as error:
                results[source_name] = (None, str(error))
            except Exception:
                logger.error(
                    "Unexpected sync failure for %s (%s)",
                    source_name,
                    type(future.exception()).__name__,
                )
                results[source_name] = (
                    None,
                    "The source sync failed unexpectedly; check the backend logs.",
                )

    completed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    for provider in due:
        status = statuses[provider.name]
        items, error_message = results[provider.name]
        if error_message:
            status.status = "Error"
            status.error_message = error_message
            status.detail = error_message
            continue
        assert items is not None
        item_count = _persist_items(db, provider.name, items)
        status.status = "Connected"
        status.error_message = None
        status.items_synced = item_count
        status.last_success_at = completed_at
        status.detail = f"Last sync received {item_count} current records."
    db.commit()


def serialize_source_status(row: SourceStatusModel) -> dict[str, Any]:
    return {
        "name": row.name,
        "status": row.status,
        "detail": row.detail,
        "last_checked": row.last_checked.isoformat() + "Z" if row.last_checked else None,
        "last_success_at": row.last_success_at.isoformat() + "Z" if row.last_success_at else None,
        "items_synced": row.items_synced or 0,
        "error_message": row.error_message,
    }


def serialize_feed_item(item: FeedItemModel) -> dict[str, Any]:
    timestamp = item.timestamp
    if timestamp and timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return {
        "source": item.source,
        "author": item.author,
        "author_verified": item.author_verified,
        "title": item.title,
        "text": item.text or "",
        "url": item.url,
        "timestamp": timestamp.isoformat() if timestamp else None,
        "language": item.language,
        "likes": item.likes,
        "comments": item.comments,
        "shares": item.shares,
        "views": item.views,
        "location": item.location,
        "content_type": item.content_type,
    }
