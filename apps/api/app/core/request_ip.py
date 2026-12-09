"""Single place to work out the caller's IP address.

X-Forwarded-For is a comma-separated list. Every proxy *appends* the address it
received the request from, so only the right-hand entries were written by our
own infrastructure. The left-most entry is whatever the client sent and can be
forged to dodge per-IP rate limits and lockouts.

With ``TRUSTED_PROXY_HOPS = N`` (N >= 1) we take the N-th entry from the right:
the address our outermost trusted proxy saw. With N = 0 we keep the legacy
behaviour (left-most entry) until the real proxy chain is confirmed.
"""
from __future__ import annotations

from starlette.requests import HTTPConnection

from app.core.config import settings


def client_ip(request: HTTPConnection) -> str | None:
    peer = request.client.host if request.client else None
    header = request.headers.get("x-forwarded-for")
    if not header:
        return peer
    hops = [part.strip() for part in header.split(",") if part.strip()]
    if not hops:
        return peer
    trusted = max(0, int(settings.TRUSTED_PROXY_HOPS or 0))
    if trusted == 0:
        return hops[0]
    if len(hops) >= trusted:
        return hops[-trusted]
    # Fewer entries than expected proxies: the request skipped a proxy, so the
    # header cannot be trusted at all. Fall back to the direct peer address.
    return peer
