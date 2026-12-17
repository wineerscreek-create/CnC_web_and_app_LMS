"""Exam camera snapshots: only a few per attempt are kept; old stored rows still read."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import pytest

from app.services import snapshot_storage
from app.services.snapshot_storage import (
    MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT,
    MAX_SNAPSHOTS_PER_ATTEMPT,
    PERIODIC_SNAPSHOT_INTERVAL_SECONDS,
    select_offline_snapshots,
    snapshot_as_data_url,
    snapshot_as_url,
    snapshot_quota_allows,
    snapshot_should_be_kept,
)
from app.services.storage import STORAGE_KEY_PREFIX, get_storage

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
DATA_URL = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
NOW = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)

pytestmark = pytest.mark.asyncio


def _keep(total=0, periodic=0, last=None, event="PERIODIC", at=NOW):
    return snapshot_should_be_kept(
        saved_total=total, saved_periodic=periodic, last_periodic_at=last, event_type=event, at=at
    )


async def test_first_periodic_photo_is_kept():
    assert _keep()


async def test_periodic_photo_waits_for_the_interval():
    assert not _keep(total=1, periodic=1, last=NOW - timedelta(seconds=30))
    assert _keep(total=1, periodic=1, last=NOW - timedelta(seconds=PERIODIC_SNAPSHOT_INTERVAL_SECONDS))


async def test_periodic_photos_leave_room_for_warnings():
    long_ago = NOW - timedelta(hours=2)
    assert not _keep(total=MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT, periodic=MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT, last=long_ago)
    assert _keep(total=MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT, periodic=MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT, event="tab_switch")


async def test_warning_photos_are_kept_until_the_cap():
    assert _keep(total=MAX_SNAPSHOTS_PER_ATTEMPT - 1, event="face_not_detected")
    assert not _keep(total=MAX_SNAPSHOTS_PER_ATTEMPT, event="face_not_detected")


async def test_quota_reads_what_the_attempt_already_has():
    class Conn:
        def __init__(self, row):
            self.row = row

        async def fetchrow(self, query, *args):
            assert "attempt_id IS NOT DISTINCT FROM $3" in query
            return self.row

    full = Conn({"total": MAX_SNAPSHOTS_PER_ATTEMPT, "periodic": 2, "last_periodic": None})
    assert not await snapshot_quota_allows(full, "q", "s", "a", "tab_switch", NOW)
    empty = Conn({"total": 0, "periodic": 0, "last_periodic": None})
    assert await snapshot_quota_allows(empty, "q", "s", None, "PERIODIC", NOW)


async def test_offline_upload_keeps_warnings_then_spread_periodic():
    snaps = [{"eventType": "PERIODIC", "n": i} for i in range(100)]
    snaps.insert(50, {"eventType": "tab_switch", "n": "w1"})
    snaps.insert(80, {"eventType": "multiple_faces", "n": "w2"})
    chosen = select_offline_snapshots(snaps)
    assert len(chosen) <= MAX_SNAPSHOTS_PER_ATTEMPT
    names = [s["n"] for s in chosen]
    assert "w1" in names and "w2" in names
    periodic = [n for n in names if isinstance(n, int)]
    assert len(periodic) == MAX_PERIODIC_SNAPSHOTS_PER_ATTEMPT
    assert periodic[0] == 0 and periodic[-1] > 50  # spread across the exam, in order
    assert periodic == sorted(periodic)


async def test_offline_upload_respects_photos_already_saved():
    snaps = [{"eventType": "tab_switch"} for _ in range(5)]
    assert len(select_offline_snapshots(snaps, already_saved=MAX_SNAPSHOTS_PER_ATTEMPT - 2)) == 2
    assert select_offline_snapshots(snaps, already_saved=MAX_SNAPSHOTS_PER_ATTEMPT) == []


async def test_old_storage_key_rows_still_read_back():
    key = "proctoring/quiz-1/student-1/old.jpg"
    await get_storage().put(key, JPEG, "image/jpeg")
    stored = STORAGE_KEY_PREFIX + key
    assert await snapshot_as_data_url(stored) == DATA_URL
    assert "/files/signed?token=" in (await snapshot_as_url(stored))


async def test_base64_rows_are_returned_unchanged():
    assert await snapshot_as_url(DATA_URL) == DATA_URL
    assert await snapshot_as_data_url(DATA_URL) == DATA_URL


async def test_unreadable_stored_snapshot_gives_none(monkeypatch):
    class Broken:
        async def get(self, *args, **kwargs):
            raise RuntimeError("storage down")

    monkeypatch.setattr(snapshot_storage, "get_storage", lambda: Broken())
    assert await snapshot_as_data_url(STORAGE_KEY_PREFIX + "proctoring/x.jpg") is None
