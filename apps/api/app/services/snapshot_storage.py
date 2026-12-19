"""Exam camera snapshots: how many are kept, and how stored ones are read.

Trainers watch the live camera through the exam WebSocket hub, so most
snapshots are only needed for a few seconds. To keep storage cost and database
size small, at most ``MAX_SNAPSHOTS_PER_ATTEMPT`` photos are saved for each
student's attempt, in ``quiz_camera_snapshots.image_data`` (base64, no object
storage). Warning photos (any event that is not ``PERIODIC``) are kept first;
periodic photos are kept at most once every ``PERIODIC_SNAPSHOT_INTERVAL_SECONDS``
and never more than ``MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT``, so later warnings
still have room. The Excel export embeds up to 10 photos per student.

Older rows may hold ``storage-key:<key>`` (snapshots uploaded to object storage
before this limit existed); the readers below keep those working.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Any

from app.core.logging import get_logger
from app.services.storage import STORAGE_KEY_PREFIX, get_storage

log = get_logger("app.snapshot_storage")

SNAPSHOT_LINK_TTL_SECONDS = 3600

MAX_SNAPSHOTS_PER_ATTEMPT = 10
MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT = 6
PERIODIC_SNAPSHOT_INTERVAL_SECONDS = 600
PERIODIC_EVENT = "PERIODIC"


def snapshot_should_be_kept(
    *,
    saved_total: int,
    saved_periodic: int,
    last_periodic_at: datetime | None,
    event_type: str | None,
    at: datetime,
) -> bool:
    """Decide whether one more snapshot for an attempt is saved."""
    if saved_total >= MAX_SNAPSHOTS_PER_ATTEMPT:
        return False
    if (event_type or PERIODIC_EVENT) != PERIODIC_EVENT:
        return True
    if saved_periodic >= MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT:
        return False
    if last_periodic_at is None:
        return True
    return (at - last_periodic_at).total_seconds() >= PERIODIC_SNAPSHOT_INTERVAL_SECONDS


async def snapshot_quota_allows(
    conn: Any,
    quiz_id: Any,
    student_id: Any,
    attempt_id: Any,
    event_type: str | None,
    at: datetime | None = None,
) -> bool:
    """Look up what this attempt already has saved and apply the limit."""
    row = await conn.fetchrow(
        """
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE event_type = $4) AS periodic,
               MAX(snapshot_timestamp) FILTER (WHERE event_type = $4) AS last_periodic
        FROM quiz_camera_snapshots
        WHERE quiz_id = $1 AND student_user_id = $2
          AND attempt_id IS NOT DISTINCT FROM $3
        """,
        quiz_id, student_id, attempt_id, PERIODIC_EVENT,
    )
    return snapshot_should_be_kept(
        saved_total=int(row["total"] or 0) if row else 0,
        saved_periodic=int(row["periodic"] or 0) if row else 0,
        last_periodic_at=row["last_periodic"] if row else None,
        event_type=event_type,
        at=at or datetime.now(timezone.utc),
    )


def select_offline_snapshots(snapshots: list[dict[str, Any]], *, already_saved: int = 0) -> list[dict[str, Any]]:
    """Pick which snapshots from an offline exam upload are saved.

    Offline uploads arrive all at once, so the time rule can't be used. Warning
    photos come first; the remaining room goes to periodic photos spread evenly
    across the exam.
    """
    room = max(0, MAX_SNAPSHOTS_PER_ATTEMPT - already_saved)
    if room == 0:
        return []
    warnings = [s for s in snapshots if (s.get("eventType") or PERIODIC_EVENT) != PERIODIC_EVENT]
    periodic = [s for s in snapshots if (s.get("eventType") or PERIODIC_EVENT) == PERIODIC_EVENT]
    keep_warnings = warnings[:room]
    periodic_room = min(room - len(keep_warnings), MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT)
    keep_periodic: list[dict[str, Any]] = []
    if periodic_room > 0 and periodic:
        if len(periodic) <= periodic_room:
            keep_periodic = periodic
        else:
            step = len(periodic) / periodic_room
            keep_periodic = [periodic[int(i * step)] for i in range(periodic_room)]
    chosen = {id(s) for s in keep_warnings + keep_periodic}
    return [s for s in snapshots if id(s) in chosen]


async def snapshot_as_url(value: str | None) -> str | None:
    """For display: a short-lived link for stored snapshots, else the value as is."""
    if not value or not value.startswith(STORAGE_KEY_PREFIX):
        return value
    try:
        return await get_storage().signed_download_url(
            value[len(STORAGE_KEY_PREFIX):], ttl=SNAPSHOT_LINK_TTL_SECONDS
        )
    except Exception as exc:
        log.warning("snapshot_link_failed", extra={"error": repr(exc)})
        return None


async def snapshot_as_data_url(value: str | None) -> str | None:
    """For exports that embed images: a base64 data URL, as stored before."""
    if not value or not value.startswith(STORAGE_KEY_PREFIX):
        return value
    key = value[len(STORAGE_KEY_PREFIX):]
    try:
        data = await get_storage().get(key)
    except Exception as exc:
        log.warning("snapshot_read_failed", extra={"error": repr(exc)})
        return None
    mime = {"png": "image/png", "webp": "image/webp"}.get(key.rsplit(".", 1)[-1], "image/jpeg")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
