"""Check that object storage works, using the app's own storage driver.

Run once after setting up a bucket (Amazon S3 or Cloudflare R2), for example as
an ECS one-off task with the command override
``python,-m,app.services.storage_check``:

    python -m app.services.storage_check

It uploads one tiny text file under ``imports/healthcheck/``, reads it back,
makes a signed download link and deletes the file. No student data is touched
and no secret is printed. Exit code 0 means every step passed.
"""
from __future__ import annotations

import asyncio
import sys
import uuid

from app.core.config import settings
from app.services.storage import get_storage


async def run_storage_check() -> bool:
    storage = get_storage()
    print(f"Storage driver: {storage.name}")
    if storage.name == "s3":
        print(f"Bucket: {settings.S3_BUCKET}  Region: {settings.S3_REGION}")
        print(f"Endpoint: {settings.S3_ENDPOINT_URL or 'Amazon S3 (default)'}")

    key = f"imports/healthcheck/{uuid.uuid4().hex}.txt"
    payload = b"skillsharp storage check\n"
    steps = (
        ("upload", lambda: storage.put(key, payload, "text/plain")),
        ("read back", lambda: storage.get(key)),
        ("signed link", lambda: storage.signed_download_url(key, ttl=60)),
        ("delete", lambda: storage.delete(key)),
    )
    for name, step in steps:
        try:
            result = await step()
        except Exception as exc:  # report and stop; the probe file may need deleting by hand
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
            return False
        if name == "read back" and result != payload:
            print("[FAIL] read back: content differs from what was uploaded")
            return False
        print(f"[PASS] {name}")
    print("Storage check passed.")
    return True


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run_storage_check()) else 1)
