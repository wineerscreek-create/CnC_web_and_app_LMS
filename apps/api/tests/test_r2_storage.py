"""S3 driver works with Cloudflare R2 (S3_ENDPOINT_URL set) and Amazon S3 alike."""
from __future__ import annotations

import pytest
from botocore.stub import ANY, Stubber

from app.core.config import Settings, settings
from app.services.storage import S3StorageDriver

pytestmark = pytest.mark.asyncio

R2_ENDPOINT = "https://example-account.r2.cloudflarestorage.com"


def _driver(monkeypatch, endpoint):
    monkeypatch.setattr(settings, "S3_BUCKET", "skillsharp-test-files")
    monkeypatch.setattr(settings, "S3_REGION", "auto" if endpoint else "ap-south-1")
    monkeypatch.setattr(settings, "S3_ENDPOINT_URL", endpoint)
    monkeypatch.setattr(settings, "AWS_ACCESS_KEY_ID", "test-access-key")
    monkeypatch.setattr(settings, "AWS_SECRET_ACCESS_KEY", "test-secret-key")
    return S3StorageDriver()


def _expect_put(stubber, with_sse):
    params = {
        "Bucket": "skillsharp-test-files",
        "Key": "trainers/t1/photo.jpg",
        "Body": ANY,
        "ContentType": "image/jpeg",
        "Metadata": ANY,
    }
    if with_sse:
        params["ServerSideEncryption"] = "AES256"
    stubber.add_response("put_object", {}, params)


async def test_r2_upload_sends_no_encryption_header(monkeypatch):
    driver = _driver(monkeypatch, R2_ENDPOINT)
    with Stubber(driver._client) as stubber:
        _expect_put(stubber, with_sse=False)
        stored = await driver.put("trainers/t1/photo.jpg", b"jpeg-bytes", "image/jpeg")
        stubber.assert_no_pending_responses()
    assert stored.bytes == len(b"jpeg-bytes")


async def test_amazon_s3_upload_still_asks_for_encryption(monkeypatch):
    driver = _driver(monkeypatch, None)
    with Stubber(driver._client) as stubber:
        _expect_put(stubber, with_sse=True)
        await driver.put("trainers/t1/photo.jpg", b"jpeg-bytes", "image/jpeg")
        stubber.assert_no_pending_responses()


async def test_r2_signed_link_uses_the_r2_endpoint(monkeypatch):
    driver = _driver(monkeypatch, R2_ENDPOINT)
    url = await driver.signed_download_url("trainers/t1/resume.pdf", ttl=60)
    assert url.startswith(R2_ENDPOINT + "/skillsharp-test-files/trainers/t1/resume.pdf")
    assert "X-Amz-Signature=" in url


async def test_r2_upload_link_falls_back_to_direct(monkeypatch):
    driver = _driver(monkeypatch, R2_ENDPOINT)
    upload = await driver.signed_upload("students/s1/practice/p1/audio", ttl=60, content_type="audio/webm")
    assert upload["strategy"] == "direct"
    assert upload["fields"]["key"] == "students/s1/practice/p1/audio"


async def test_amazon_s3_upload_link_is_presigned_post(monkeypatch):
    driver = _driver(monkeypatch, None)
    upload = await driver.signed_upload("students/s1/practice/p1/audio", ttl=60, content_type="audio/webm")
    assert upload["strategy"] == "presigned-post"


def _production_settings(**overrides):
    base = dict(
        ENV="production",
        STORAGE_DRIVER="s3",
        S3_BUCKET="skillsharp-prod-files",
        S3_ENDPOINT_URL=R2_ENDPOINT,
    )
    base.update(overrides)
    return Settings.model_construct(**{**settings.model_dump(), **base})


def _problems(cfg) -> str:
    try:
        cfg.assert_production_safe()
    except RuntimeError as exc:
        return str(exc)
    return ""


async def test_production_config_requires_keys_with_an_endpoint():
    message = "S3_ENDPOINT_URL (e.g. Cloudflare R2) needs AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY"
    without_keys = _production_settings(AWS_ACCESS_KEY_ID=None, AWS_SECRET_ACCESS_KEY=None)
    with_keys = _production_settings(AWS_ACCESS_KEY_ID="k", AWS_SECRET_ACCESS_KEY="s")
    assert message in _problems(without_keys)
    assert message not in _problems(with_keys)
