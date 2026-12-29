from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, Index, Integer, String, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


class SourceStatusModel(Base):
    __tablename__ = "source_status"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    status = Column(String, nullable=False)
    detail = Column(String, nullable=False)
    last_checked = Column(DateTime, nullable=True)
    last_success_at = Column(DateTime, nullable=True)
    items_synced = Column(Integer, nullable=False, default=0)
    records_fetched = Column(Integer, nullable=False, default=0)
    records_inserted = Column(Integer, nullable=False, default=0)
    records_updated = Column(Integer, nullable=False, default=0)
    records_duplicate = Column(Integer, nullable=False, default=0)
    records_failed = Column(Integer, nullable=False, default=0)
    error_message = Column(String, nullable=True)


Index("uq_source_status_name", SourceStatusModel.name, unique=True)


class FeedItemModel(Base):
    __tablename__ = "feed_items"

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String, nullable=False)
    external_id = Column(String, index=True)
    author = Column(String, nullable=True)
    author_verified = Column(Boolean, nullable=True)
    title = Column(String, nullable=False)
    text = Column(String, nullable=True)
    url = Column(String, nullable=True)
    timestamp = Column(DateTime, nullable=True)
    collected_at = Column(DateTime, nullable=True)
    first_collected_at = Column(DateTime, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    language = Column(String, nullable=True)
    content_type = Column(String, default="social")
    likes = Column(Integer, nullable=True)
    comments = Column(Integer, nullable=True)
    shares = Column(Integer, nullable=True)
    views = Column(Integer, nullable=True)
    location = Column(String, nullable=True)
    raw_metadata = Column(JSON, default=dict)


Index(
    "uq_feed_source_external_id",
    FeedItemModel.source,
    FeedItemModel.external_id,
    unique=True,
)


class TrendModel(Base):
    __tablename__ = "trends"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)
    source = Column(String, default="multi")
    volume = Column(Float, default=0.0)
    sentiment = Column(Float, default=50.0)
    risk = Column(Float, default=0.0)
    velocity = Column(Float, default=0.0)
    signal = Column(String, default="watch")
    created_at = Column(DateTime, default=datetime.utcnow)


class AlertModel(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    level = Column(String, nullable=False)
    title = Column(String, nullable=False)
    summary = Column(String, nullable=False)
    source = Column(String, default="system")
    created_at = Column(DateTime, default=datetime.utcnow)


class DeepfakeDetectionModel(Base):
    __tablename__ = "deepfake_detections"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, nullable=False)
    media_type = Column(String, nullable=False)
    classification = Column(String, nullable=False)
    deepfake_score = Column(Float, nullable=False)
    confidence = Column(Float, nullable=False)
    frames_processed = Column(Integer, nullable=False, default=1)
    inference_ms = Column(Integer, nullable=False)
    model_id = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class TrackedKeywordModel(Base):
    __tablename__ = "tracked_keywords"

    id = Column(Integer, primary_key=True, index=True)
    keyword = Column(String(100), nullable=False, unique=True)
    category = Column(String(100), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


Index(
    "uq_tracked_keyword_lower",
    func.lower(TrackedKeywordModel.keyword),
    unique=True,
)


class TrendSnapshotModel(Base):
    __tablename__ = "trend_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    keyword = Column(String(100), nullable=False)
    platform = Column(String(100), nullable=False)
    mentions = Column(Integer, nullable=False, default=0)
    engagement = Column(Integer, nullable=True)
    engagement_records = Column(Integer, nullable=False, default=0)
    recorded_at = Column(DateTime, default=datetime.utcnow, nullable=False)


Index("ix_trend_snapshots_keyword_platform_recorded", TrendSnapshotModel.keyword, TrendSnapshotModel.platform, TrendSnapshotModel.recorded_at)


class SyncHistoryModel(Base):
    __tablename__ = "sync_history"

    id = Column(Integer, primary_key=True, index=True)
    source_name = Column(String(100), nullable=False)
    started_at = Column(DateTime, nullable=False)
    completed_at = Column(DateTime, nullable=False)
    status = Column(String(40), nullable=False)
    records_collected = Column(Integer, nullable=False, default=0)
    records_fetched = Column(Integer, nullable=False, default=0)
    records_inserted = Column(Integer, nullable=False, default=0)
    records_updated = Column(Integer, nullable=False, default=0)
    records_duplicate = Column(Integer, nullable=False, default=0)
    records_failed = Column(Integer, nullable=False, default=0)
    error_message = Column(String, nullable=True)


Index("ix_sync_history_source_started", SyncHistoryModel.source_name, SyncHistoryModel.started_at)


def get_engine():
    url = settings.DATABASE_URL
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True, future=True)


engine = get_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


def init_db() -> None:
    from .migrations import run_migrations

    run_migrations(engine)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
