"""Periodic platform jobs run inside the API process."""

from __future__ import annotations

import asyncio
import logging

from app.core.config import get_settings
from app.core.database import session_factory
from app.services.v1.school_erp_transport import purge_expired_gps_points
from app.services.v1.subscription_service import expire_due_subscriptions

logger = logging.getLogger("eschool")


def run_background_jobs() -> dict[str, int]:
    db = session_factory()()
    expired = 0
    purged = 0
    try:
        expired = expire_due_subscriptions(db, commit=True)
        purged = purge_expired_gps_points(db)
    finally:
        db.close()
    return {"expired_subscriptions": expired, "purged_gps_points": purged}


async def background_jobs_loop(stop: asyncio.Event) -> None:
    settings = get_settings()
    interval = max(60, int(settings.background_jobs_interval_seconds or 3600))
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
            break
        except asyncio.TimeoutError:
            pass
        try:
            result = await asyncio.to_thread(run_background_jobs)
            if result["expired_subscriptions"] or result["purged_gps_points"]:
                logger.info("background_jobs %s", result)
        except Exception:
            logger.exception("background_jobs_failed")
