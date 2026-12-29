from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import hmac
import logging
import re

from fastapi import FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import desc, func, select
from starlette.concurrency import run_in_threadpool

from .config import settings
from .database import (
    DeepfakeDetectionModel,
    FeedItemModel,
    SessionLocal,
    SourceStatusModel,
    init_db,
)
from .deepfake import DeepfakeUnavailable, InvalidMedia, analyze_media
from .ingestion import (
    SourceError,
    get_providers,
    search_gdelt_evidence,
    serialize_feed_item,
    serialize_source_status,
    sync_sources,
)

app = FastAPI(title="TrendTrace AI", version="2.0.0")
logger = logging.getLogger(__name__)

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
STOP_WORDS = {
    "about", "after", "again", "also", "among", "been", "before", "being",
    "could", "from", "have", "into", "just", "more", "most", "over", "said",
    "says", "some", "than", "that", "their", "there", "these", "they", "this",
    "through", "under", "very", "what", "when", "where", "which", "while",
    "will", "with", "would", "your", "https", "http", "www", "com",
}


def _sentiment(text: str) -> str:
    words = set(re.findall(r"[a-z]{3,}", text.lower()))
    positive = len(words & POSITIVE_WORDS)
    negative = len(words & NEGATIVE_WORDS)
    if positive == negative:
        return "neutral"
    return "positive" if positive > negative else "negative"


def _live_dashboard(db: Any) -> dict[str, Any]:
    sources = db.scalars(select(SourceStatusModel).order_by(SourceStatusModel.name)).all()
    total_records = db.scalar(select(func.count()).select_from(FeedItemModel)) or 0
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
    geography: Counter[str] = Counter()
    for row in feed:
        if row.get("location"):
            geography[row["location"]] += 1
        for term in set(re.findall(r"(?<!\w)#?[a-z][a-z0-9_-]{3,}", f"{row['title']} {row['text']}".lower())):
            clean_term = term.lstrip("#")
            if clean_term not in STOP_WORDS and not clean_term.isdigit():
                term_sources[clean_term].add(row["source"])
                term_sentiment[clean_term].append(row["sentiment"])

    trends = []
    ranked_terms = sorted(
        term_sources.items(),
        key=lambda pair: (len(term_sentiment[pair[0]]), len(pair[1])),
        reverse=True,
    )
    for term, matching_sources in ranked_terms[:12]:
        scores = term_sentiment[term]
        positive = scores.count("positive")
        negative = scores.count("negative")
        sentiment = round(100 * (positive + 0.5 * (len(scores) - positive - negative)) / len(scores))
        trends.append({
            "name": f"#{term}",
            "volume": len(scores),
            "sentiment": sentiment,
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
    latest = max((source.last_success_at for source in sources if source.last_success_at), default=None)
    connected_count = sum(source.status == "Connected" for source in sources)
    sample_count = len(feed)
    status_message = (
        f"{connected_count} source(s) connected; showing the latest {sample_count} of {total_records} persisted records."
        if sample_count
        else "No live records are available yet. Check source sync status and credentials."
    )
    return {
        "mode": "live",
        "banner": "LIVE DATA" if sample_count else "LIVE MODE — NO RECORDS",
        "status_message": status_message,
        "last_updated": latest.isoformat() + "Z" if latest else None,
        "record_count": total_records,
        "kpis": [
            {"label": "Persisted records", "value": str(total_records), "change": None, "trend": "neutral"},
            {"label": "Connected sources", "value": str(connected_count), "change": None, "trend": "neutral"},
            {"label": "Positive sentiment", "value": str(sum(row["sentiment"] == "positive" for row in feed)), "change": None, "trend": "neutral"},
            {"label": "Negative sentiment", "value": str(sum(row["sentiment"] == "negative" for row in feed)), "change": None, "trend": "neutral"},
        ],
        "trend_series": trend_series,
        "trends": trends,
        "alerts": [],
        "feed": feed,
        "geography": [{"region": region, "value": count} for region, count in geography.most_common()],
        "sources": [serialize_source_status(source) for source in sources],
    }


def get_source_status(db: Any) -> list[dict[str, Any]]:
    configured = {
        "Reddit": bool(settings.REDDIT_CLIENT_ID and settings.REDDIT_CLIENT_SECRET),
        "YouTube": bool(settings.YOUTUBE_API_KEY),
        "X": bool(settings.X_BEARER_TOKEN),
        "Instagram": bool(settings.META_ACCESS_TOKEN and settings.INSTAGRAM_USER_ID),
        "Facebook": bool(settings.META_ACCESS_TOKEN and settings.META_PAGE_ID),
        "LinkedIn": bool(settings.LINKEDIN_ACCESS_TOKEN and settings.LINKEDIN_AUTHOR_URN),
        "GDELT": bool(settings.GDELT_API_URL),
        "News RSS": bool(settings.NEWS_RSS_URLS.strip()),
    }
    configured_rows = {
        row.name: row
        for row in db.scalars(select(SourceStatusModel)).all()
    }
    missing_configuration = {provider.name: provider.missing_configuration for provider in get_providers()}
    result = []
    for name, is_configured in configured.items():
        row = configured_rows.get(name)
        if not is_configured:
            status, detail = "Not Configured", missing_configuration[name]
        elif row is None:
            status, detail = "Not Synced", "Waiting for the first live sync."
        else:
            status, detail = row.status, row.detail
        result.append({
            "name": name,
            "status": status,
            "detail": detail,
            "last_checked": row.last_checked.isoformat() + "Z" if row and row.last_checked else None,
            "last_success_at": row.last_success_at.isoformat() + "Z" if row and row.last_success_at else None,
            "items_synced": (row.items_synced or 0) if row else 0,
            "error_message": row.error_message if row else None,
        })
    return result


@app.on_event("startup")
def startup_event() -> None:
    init_db()


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "app": "TrendTrace AI", "version": app.version}


@app.get("/api/sources")
def sources() -> dict[str, Any]:
    with SessionLocal() as db:
        return {"sources": get_source_status(db)}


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
