from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import hmac
import logging
import re

from fastapi import FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select
from starlette.concurrency import run_in_threadpool

from .config import settings
from .database import (
    DeepfakeDetectionModel,
    FeedItemModel,
    SessionLocal,
    SourceStatusModel,
    SyncHistoryModel,
    TrackedKeywordModel,
    TrendSnapshotModel,
    init_db,
)
from .deepfake import DeepfakeUnavailable, InvalidMedia, analyze_media
from .ingestion import (
    SourceError,
    get_providers,
    recover_stale_syncs,
    search_gdelt_evidence,
    serialize_feed_item,
    sync_sources,
)
from .scheduler import start_scheduler, stop_scheduler
from .topics import extract_topic_terms

app = FastAPI(title="TrendTrace AI", version="2.0.0")
logger = logging.getLogger(__name__)


class KeywordPayload(BaseModel):
    keyword: str = Field(min_length=1, max_length=100)
    category: str | None = Field(default=None, max_length=100)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization", "X-Sync-Secret"],
)

POSITIVE_WORDS = {
    "accurate", "benefit", "better", "breakthrough", "effective", "improve",
    "improved", "positive", "progress", "success", "successful", "support",
    "strong", "useful", "win",
}
NEGATIVE_WORDS = {
    "attack", "bad", "crisis", "damage", "danger", "death", "decline", "fail",
    "failed", "fraud", "harm", "negative", "risk", "scam", "threat", "worse",
}
def _sentiment(text: str) -> str:
    words = set(re.findall(r"[a-z]{3,}", text.lower()))
    positive = len(words & POSITIVE_WORDS)
    negative = len(words & NEGATIVE_WORDS)
    if positive == negative:
        return "neutral"
    return "positive" if positive > negative else "negative"


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _live_dashboard(db: Any) -> dict[str, Any]:
    total_records = db.scalar(select(func.count()).select_from(FeedItemModel)) or 0
    verified_records = db.scalar(
        select(func.count()).select_from(FeedItemModel).where(FeedItemModel.verified_at.is_not(None))
    ) or 0
    current_time = datetime.now(timezone.utc).replace(tzinfo=None)
    new_records_24h = db.scalar(
        select(func.count()).select_from(FeedItemModel).where(
            FeedItemModel.first_collected_at >= current_time - timedelta(hours=24)
        )
    ) or 0
    items = db.scalars(
        select(FeedItemModel)
        .order_by(desc(FeedItemModel.timestamp).nulls_last(), desc(FeedItemModel.id))
        .limit(200)
    ).all()
    feed = [serialize_feed_item(item) for item in items]
    for row in feed:
        row["sentiment"] = _sentiment(f"{row['title']} {row['text']}")

    term_sources: dict[str, set[str]] = defaultdict(set)
    term_sentiment: dict[str, list[str]] = defaultdict(list)
    term_engagement: dict[str, list[int]] = defaultdict(list)
    hashtag_terms: set[str] = set()
    geography: Counter[str] = Counter()
    for row in feed:
        if row.get("location"):
            geography[row["location"]] += 1
        for term, is_hashtag in extract_topic_terms(row["title"], row["text"]).items():
            term_sources[term].add(row["source"])
            term_sentiment[term].append(row["sentiment"])
            if is_hashtag:
                hashtag_terms.add(term)
            if row["engagement_count"] is not None:
                term_engagement[term].append(row["engagement_count"])

    trends = []
    ranked_terms = sorted(
        (
            (term, sources)
            for term, sources in term_sources.items()
            if len(term_sentiment[term]) >= 2
        ),
        key=lambda pair: (len(term_sentiment[pair[0]]), len(pair[1])),
        reverse=True,
    )
    for term, matching_sources in ranked_terms[:12]:
        scores = term_sentiment[term]
        positive = scores.count("positive")
        negative = scores.count("negative")
        sentiment = round(100 * (positive + 0.5 * (len(scores) - positive - negative)) / len(scores))
        trends.append({
            "name": f"#{term}" if term in hashtag_terms else term,
            "volume": len(scores),
            "sentiment": sentiment,
            "engagement": sum(term_engagement[term]) if term_engagement[term] else None,
            "risk": None,
            "velocity": None,
            "signal": f"Observed in {len(matching_sources)} source(s)",
        })

    hourly_counts: Counter[str] = Counter()
    for row in feed:
        try:
            parsed = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
            hour = parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00Z")
            hourly_counts[hour] += 1
        except (AttributeError, ValueError):
            continue
    trend_series = [{"time": hour, "volume": count, "sentiment": None, "risk": None}
                    for hour, count in sorted(hourly_counts.items())]
    source_statuses = get_source_status(db)
    connected_count = sum(source["verified"] for source in source_statuses)
    configured_sources = {
        provider.name for provider in get_providers() if not provider.missing_configuration
    }
    failed_source_count = sum(
        source["name"] in configured_sources
        and source["status"] in {"Error", "Unavailable", "Rate Limited", "Permission Required"}
        for source in source_statuses
    )
    latest = max(
        (
            source.last_success_at
            for source in db.scalars(select(SourceStatusModel)).all()
            if source.last_success_at
        ),
        default=None,
    )
    sample_count = len(feed)
    status_message = (
        f"{connected_count} source(s) verified by a successful fetch; showing the latest "
        f"{sample_count} of {total_records} persisted records, including "
        f"{verified_records} live-source-verified and {total_records - verified_records} unverified historical."
        if sample_count
        else "No live records are available yet. Check source sync status and credentials."
    )
    return {
        "mode": "live",
        "banner": "LIVE DATA" if sample_count else "LIVE MODE — NO RECORDS",
        "status_message": status_message,
        "last_updated": latest.isoformat() + "Z" if latest else None,
        "record_count": total_records,
        "metrics": {
            "verified_records": verified_records,
            "unverified_historical_records": total_records - verified_records,
            "new_records_24h": new_records_24h,
            "active_sources": connected_count,
            "configured_sources": len(configured_sources),
            "failed_sources": failed_source_count,
        },
        "kpis": [
            {"label": "Live-source verified", "value": str(verified_records), "change": None, "trend": "neutral"},
            {"label": "Unverified historical", "value": str(total_records - verified_records), "change": None, "trend": "neutral"},
            {"label": "New in last 24h", "value": str(new_records_24h), "change": None, "trend": "neutral"},
            {"label": "Active sources", "value": str(connected_count), "change": None, "trend": "neutral"},
        ],
        "trend_series": trend_series,
        "trends": trends,
        "alerts": [],
        "feed": feed,
        "geography": [{"region": region, "value": count} for region, count in geography.most_common()],
        "sources": source_statuses,
    }


def get_source_status(db: Any) -> list[dict[str, Any]]:
    recover_stale_syncs(db)
    configured_rows = {
        row.name: row
        for row in db.scalars(select(SourceStatusModel)).all()
    }
    result = []
    for provider in get_providers():
        row = configured_rows.get(provider.name)
        if provider.missing_configuration:
            status, detail = provider.missing_status, provider.missing_configuration
        elif row is None:
            status, detail = "Not Synced", "Waiting for the first live sync."
        elif row.status == "Connected" and row.last_success_at is None:
            status, detail = "Error", "Stored status has no successful fetch timestamp; retry the source."
        else:
            status, detail = row.status, row.detail
        interval = max(
            15,
            settings.SYNC_INTERVAL_SECONDS,
            provider.minimum_interval_seconds,
        )
        next_sync = (
            row.last_checked + timedelta(seconds=interval)
            if settings.ENABLE_SCHEDULER
            and row
            and not provider.missing_configuration
            and row.last_checked
            and status != "Syncing"
            else None
        )
        last_attempted_at = row.last_checked.isoformat() + "Z" if row and row.last_checked else None
        result.append({
            "name": provider.name,
            "status": status,
            "detail": detail,
            "last_checked": last_attempted_at,
            "last_attempted_at": last_attempted_at,
            "last_success_at": row.last_success_at.isoformat() + "Z" if row and row.last_success_at else None,
            "items_synced": (row.items_synced or 0) if row else 0,
            "records_fetched": (row.records_fetched or 0) if row else 0,
            "records_inserted": (row.records_inserted or 0) if row else 0,
            "records_updated": (row.records_updated or 0) if row else 0,
            "records_duplicate": (row.records_duplicate or 0) if row else 0,
            "records_failed": (row.records_failed or 0) if row else 0,
            "error_message": row.error_message if row else None,
            "verified": status == "Connected" and bool(row and row.last_success_at),
            "collection_mode": "Background scheduler" if settings.ENABLE_SCHEDULER else "Request-driven",
            "next_scheduled_at": next_sync.isoformat() + "Z" if next_sync else None,
        })
    return result


@app.on_event("startup")
def startup_event() -> None:
    init_db()
    start_scheduler()


@app.on_event("shutdown")
def shutdown_event() -> None:
    stop_scheduler()


@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        with SessionLocal() as db:
            db.execute(select(1))
    except Exception:
        logger.exception("Database health check failed.")
        raise HTTPException(status_code=503, detail="Database is unavailable.") from None
    return {"status": "ok", "app": "TrendTrace AI", "version": app.version}


@app.get("/api/sources")
def sources() -> dict[str, Any]:
    with SessionLocal() as db:
        return {"sources": get_source_status(db)}


@app.get("/api/posts")
def posts(
    source: str | None = None,
    keyword: str | None = Query(default=None, max_length=100),
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    statement = select(FeedItemModel)
    filters = []
    if source:
        filters.append(FeedItemModel.source == source)
    if keyword and keyword.strip():
        value = keyword.strip()
        filters.append(or_(
            FeedItemModel.title.contains(value, autoescape=True),
            FeedItemModel.text.contains(value, autoescape=True),
        ))
    if since:
        filters.append(FeedItemModel.timestamp >= _utc_naive(since))
    if until:
        filters.append(FeedItemModel.timestamp <= _utc_naive(until))
    if filters:
        statement = statement.where(*filters)
    with SessionLocal() as db:
        total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = db.scalars(
            statement.order_by(
                desc(FeedItemModel.timestamp).nulls_last(),
                desc(FeedItemModel.id),
            ).limit(limit).offset(offset)
        ).all()
        return {
            "posts": [serialize_feed_item(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }


@app.get("/api/trends")
def trends(
    days: int = Query(default=7, ge=1, le=90),
    platform: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    statement = select(FeedItemModel).where(FeedItemModel.timestamp >= since)
    if platform:
        statement = statement.where(FeedItemModel.source == platform)
    with SessionLocal() as db:
        rows = db.scalars(statement).all()
        snapshot_statement = select(TrendSnapshotModel).where(TrendSnapshotModel.recorded_at >= since)
        if platform:
            snapshot_statement = snapshot_statement.where(TrendSnapshotModel.platform == platform)
        snapshots = db.scalars(
            snapshot_statement.order_by(
                desc(TrendSnapshotModel.recorded_at),
                desc(TrendSnapshotModel.id),
            ).limit(500)
        ).all()

    aggregates: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        for keyword in extract_topic_terms(row.title, row.text):
            key = (keyword, row.source)
            aggregate = aggregates.setdefault(key, {
                "keyword": keyword,
                "platform": row.source,
                "mentions": 0,
                "engagement": 0,
                "engagement_records": 0,
            })
            aggregate["mentions"] += 1
            metrics = [value for value in (row.likes, row.comments, row.shares) if value is not None]
            if metrics:
                aggregate["engagement"] += sum(metrics)
                aggregate["engagement_records"] += 1

    total_mentions_by_keyword: Counter[str] = Counter()
    for aggregate in aggregates.values():
        total_mentions_by_keyword[aggregate["keyword"]] += aggregate["mentions"]
    ranked = sorted(
        aggregates.values(),
        key=lambda item: (item["mentions"], item["engagement"]),
        reverse=True,
    )
    ranked = [
        item for item in ranked
        if total_mentions_by_keyword[item["keyword"]] >= 2
    ][:limit]
    for item in ranked:
        if not item["engagement_records"]:
            item["engagement"] = None
    return {
        "window_days": days,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "trends": ranked,
        "records_analyzed": len(rows),
        "tracked_keyword_snapshots": [
            {
                "keyword": row.keyword,
                "platform": row.platform,
                "mentions": row.mentions,
                "engagement": row.engagement,
                "engagement_records": row.engagement_records,
                "recorded_at": row.recorded_at.isoformat() + "Z",
            }
            for row in snapshots
        ],
    }


@app.get("/api/analytics")
def analytics(
    source: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> dict[str, Any]:
    statement = select(FeedItemModel)
    filters = []
    if source:
        filters.append(FeedItemModel.source == source)
    if since:
        filters.append(FeedItemModel.timestamp >= _utc_naive(since))
    if until:
        filters.append(FeedItemModel.timestamp <= _utc_naive(until))
    if filters:
        statement = statement.where(*filters)
    with SessionLocal() as db:
        rows = db.scalars(statement).all()

    platform_counts: Counter[str] = Counter(row.source for row in rows)
    sentiment_counts: Counter[str] = Counter(
        _sentiment(f"{row.title} {row.text or ''}") for row in rows
    )
    engagement_values = [
        sum(value for value in (row.likes, row.comments, row.shares) if value is not None)
        for row in rows
        if any(value is not None for value in (row.likes, row.comments, row.shares))
    ]
    return {
        "records_analyzed": len(rows),
        "platform_counts": dict(platform_counts),
        "sentiment_counts": dict(sentiment_counts),
        "sentiment_method": "English keyword heuristic; not machine learning and not supported for every language.",
        "engagement_total": sum(engagement_values) if engagement_values else None,
        "records_with_engagement_metrics": len(engagement_values),
        "records_without_engagement_metrics": len(rows) - len(engagement_values),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/keywords")
def keywords() -> dict[str, Any]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(TrackedKeywordModel)
            .where(TrackedKeywordModel.is_active.is_(True))
            .order_by(TrackedKeywordModel.keyword)
        ).all()
        return {
            "keywords": [
                {
                    "id": row.id,
                    "keyword": row.keyword,
                    "category": row.category,
                    "is_active": row.is_active,
                    "created_at": row.created_at.isoformat() + "Z",
                }
                for row in rows
            ],
        }


@app.post("/api/keywords", status_code=201)
def create_keyword(payload: KeywordPayload) -> dict[str, Any]:
    keyword = payload.keyword.strip()
    if not keyword:
        raise HTTPException(status_code=422, detail="Keyword cannot be blank.")
    with SessionLocal() as db:
        existing = db.scalar(
            select(TrackedKeywordModel).where(
                func.lower(TrackedKeywordModel.keyword) == keyword.lower()
            )
        )
        if existing:
            raise HTTPException(status_code=409, detail="Keyword is already tracked.")
        row = TrackedKeywordModel(keyword=keyword, category=payload.category)
        db.add(row)
        db.commit()
        db.refresh(row)
        return {
            "id": row.id,
            "keyword": row.keyword,
            "category": row.category,
            "is_active": row.is_active,
            "created_at": row.created_at.isoformat() + "Z",
        }


@app.get("/api/sync/history")
def sync_history(
    source: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    statement = select(SyncHistoryModel)
    if source:
        statement = statement.where(SyncHistoryModel.source_name == source)
    with SessionLocal() as db:
        rows = db.scalars(
            statement.order_by(
                desc(SyncHistoryModel.started_at),
                desc(SyncHistoryModel.id),
            ).limit(limit)
        ).all()
        return {
            "history": [
                {
                    "id": row.id,
                    "source": row.source_name,
                    "started_at": row.started_at.isoformat() + "Z",
                    "completed_at": row.completed_at.isoformat() + "Z",
                    "status": row.status,
                    "records_collected": row.records_collected,
                    "records_fetched": row.records_fetched,
                    "records_inserted": row.records_inserted,
                    "records_updated": row.records_updated,
                    "records_duplicate": row.records_duplicate,
                    "records_failed": row.records_failed,
                    "error_message": row.error_message,
                }
                for row in rows
            ],
        }


@app.get("/api/dashboard")
def dashboard() -> dict[str, Any]:
    with SessionLocal() as db:
        sync_sources(db)
        return _live_dashboard(db)


@app.post("/api/sync")
def sync(
    x_sync_secret: str | None = Header(default=None, alias="X-Sync-Secret"),
) -> dict[str, Any]:
    if not settings.SYNC_SECRET:
        raise HTTPException(status_code=503, detail="Manual sync is disabled; configure SYNC_SECRET.")
    if not x_sync_secret or not hmac.compare_digest(x_sync_secret, settings.SYNC_SECRET):
        raise HTTPException(status_code=401, detail="Invalid sync secret.")
    with SessionLocal() as db:
        sync_sources(db, force=True)
        return {"sources": get_source_status(db)}


@app.get("/api/claims/search")
def search_claim_evidence(claim: str = Query(min_length=8, max_length=500)) -> dict[str, Any]:
    normalized_claim = claim.strip()
    if len(normalized_claim) < 8:
        raise HTTPException(status_code=422, detail="Enter a claim with at least 8 non-whitespace characters.")
    try:
        evidence = search_gdelt_evidence(normalized_claim)
    except SourceError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return {
        "claim": normalized_claim,
        "evidence": evidence,
        "disclaimer": "Related news coverage only; sources are not classified as supporting or contradicting the claim.",
    }


@app.post("/api/deepfake/analyze")
async def analyze_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read(max(1, settings.DEEPFAKE_MAX_UPLOAD_MB) * 1024 * 1024 + 1)
    try:
        result = await run_in_threadpool(
            analyze_media,
            file.filename or "upload",
            file.content_type or "",
            content,
        )
    except InvalidMedia as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except DeepfakeUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception:
        logger.exception("Deepfake inference failed")
        raise HTTPException(status_code=500, detail="Deepfake inference failed; check backend logs.") from None

    with SessionLocal() as db:
        detection = DeepfakeDetectionModel(
            filename=result["filename"],
            media_type=result["media_type"],
            classification=result["classification"],
            deepfake_score=result["deepfake_score"],
            confidence=result["confidence"],
            frames_processed=result["frames_processed"],
            inference_ms=result["inference_ms"],
            model_id=result["model_id"],
        )
        db.add(detection)
        db.commit()
        db.refresh(detection)
        result["detection_id"] = detection.id
        result["created_at"] = detection.created_at.isoformat() + "Z"
    return result


@app.get("/api/deepfake/history")
def deepfake_history(limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(DeepfakeDetectionModel)
            .order_by(desc(DeepfakeDetectionModel.created_at), desc(DeepfakeDetectionModel.id))
            .limit(limit)
        ).all()
        return {
            "detections": [
                {
                    "id": row.id,
                    "filename": row.filename,
                    "media_type": row.media_type,
                    "classification": row.classification,
                    "deepfake_score": row.deepfake_score,
                    "confidence": row.confidence,
                    "frames_processed": row.frames_processed,
                    "inference_ms": row.inference_ms,
                    "model_id": row.model_id,
                    "created_at": row.created_at.isoformat() + "Z",
                }
                for row in rows
            ],
        }


frontend_dir = Path(__file__).resolve().parent.parent / "dist"
if frontend_dir.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
