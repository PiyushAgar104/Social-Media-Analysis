from __future__ import annotations

import logging
from threading import Event, Lock, Thread

from .config import settings
from .database import SessionLocal
from .ingestion import sync_sources

logger = logging.getLogger(__name__)
_lock = Lock()
_stop_event = Event()
_thread: Thread | None = None


def _run() -> None:
    interval = max(15, settings.SYNC_INTERVAL_SECONDS)
    while not _stop_event.wait(interval):
        try:
            with SessionLocal() as db:
                sync_sources(db)
        except Exception:
            logger.exception("Scheduled source sync failed.")


def start_scheduler() -> None:
    global _thread
    if not settings.ENABLE_SCHEDULER:
        return
    with _lock:
        if _thread and _thread.is_alive():
            return
        _stop_event.clear()
        _thread = Thread(target=_run, name="trendtrace-sync-scheduler", daemon=True)
        _thread.start()
        logger.info("Started optional in-process source scheduler.")


def stop_scheduler() -> None:
    with _lock:
        if not _thread or not _thread.is_alive():
            return
        _stop_event.set()
        thread = _thread
    thread.join(timeout=1)
