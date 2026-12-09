"""Exam camera snapshots in object storage (S3) instead of inside PostgreSQL.

Students' browsers send each snapshot as a base64 JPEG (often a ``data:`` URL).
Storing thousands of those in ``quiz_camera_snapshots.image_data`` makes the
database large and slow, so new snapshots are uploaded to storage and the
column keeps only ``storage-key:<key>``.

Exam integrity comes first: if the upload fails for any reason, the original
base64 is kept in the database exactly as before, so no snapshot is lost and
the exam is never interrupted. Old rows (plain base64) keep working.
"""
from __future__ import annotations

import base64
import binascii
import uuid
from typing import Any

from app.core.logging import get_logger
from app.services.storage import STORAGE_KEY_PREFIX, get_storage

log = get_logger("app.snapshot_storage")

SNAPSHOT_LINK_TTL_SECONDS = 3600
MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024


def _decode_image(image_data: str) -> tuple[bytes, str] | None:
    """Return (bytes, mime type) for a base64 / data-URL image, or None."""
    raw = image_data.strip()
    mime = "image/jpeg"
    if raw.startswith("data:"):
        header, _, raw = raw.partition(",")
        mime = header[5:].split(";", 1)[0] or mime
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        return None
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not data or len(data) > MAX_SNAPSHOT_BYTES:
        return None
    return data, mime


async def store_snapshot_image(quiz_id: Any, student_id: Any, image_data: str) -> str:
    """Upload a snapshot and return the value to save in ``image_data``."""
    if not image_data or image_data.startswith(STORAGE_KEY_PREFIX):
        return image_data
    decoded = _decode_image(image_data)
    if decoded is None:
        return image_data
    data, mime = decoded
    ext = {"image/png": "png", "image/webp": "webp"}.get(mime, "jpg")
    key = f"proctoring/{quiz_id}/{student_id}/{uuid.uuid4().hex}.{ext}"
    try:
        await get_storage().put(key, data, mime)
    except Exception as exc:
        log.warning("snapshot_upload_failed_kept_in_db", extra={"error": repr(exc)})
        return image_data
    return f"{STORAGE_KEY_PREFIX}{key}"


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
