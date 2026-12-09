"""Exam camera snapshots are stored in object storage, never lost on failure."""
from __future__ import annotations

import base64

import pytest

from app.services import snapshot_storage
from app.services.snapshot_storage import (
    snapshot_as_data_url,
    snapshot_as_url,
    store_snapshot_image,
)
from app.services.storage import STORAGE_KEY_PREFIX

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
DATA_URL = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()

pytestmark = pytest.mark.asyncio


async def test_snapshot_goes_to_storage_and_reads_back():
    stored = await store_snapshot_image("quiz-1", "student-1", DATA_URL)
    assert stored.startswith(STORAGE_KEY_PREFIX + "proctoring/quiz-1/student-1/")
    assert await snapshot_as_data_url(stored) == DATA_URL
    assert "/files/signed?token=" in (await snapshot_as_url(stored))


async def test_old_base64_rows_are_returned_unchanged():
    assert await snapshot_as_url(DATA_URL) == DATA_URL
    assert await snapshot_as_data_url(DATA_URL) == DATA_URL


async def test_unreadable_image_is_kept_in_database():
    assert await store_snapshot_image("q", "s", "not-an-image") == "not-an-image"


async def test_upload_failure_keeps_original(monkeypatch):
    class Broken:
        async def put(self, *args, **kwargs):
            raise RuntimeError("storage down")

    monkeypatch.setattr(snapshot_storage, "get_storage", lambda: Broken())
    assert await store_snapshot_image("q", "s", DATA_URL) == DATA_URL
