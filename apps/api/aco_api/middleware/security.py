from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from aco_api.config import get_settings
from aco_api.security import enforce_csrf


class SlidingWindowRateLimiter:
    """Distributed Redis-backed sliding window rate limiter with bounded in-memory fallback."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()
        self._redis = None
        settings = get_settings()
        if settings.redis_url:
            try:
                import redis.asyncio as aioredis
                self._redis = aioredis.from_url(settings.redis_url, decode_responses=True)
            except Exception:
                self._redis = None

    async def check(self, key: str, *, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        if self._redis is not None:
            try:
                now = int(time.time())
                bucket = f"aco:rl:{key}:{now // window_seconds}"
                count = await self._redis.incr(bucket)
                if count == 1:
                    await self._redis.expire(bucket, window_seconds + 2)
                remaining = max(0, limit - int(count))
                return int(count) <= limit, remaining
            except Exception:
                pass

        now_f = time.monotonic()
        cutoff = now_f - window_seconds
        async with self._lock:
            q = self._buckets[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                return False, 0
            q.append(now_f)
            return True, max(0, limit - len(q))


rate_limiter = SlidingWindowRateLimiter()


async def security_and_rate_limit_middleware(request: Request, call_next):
    settings = get_settings()

    # Enforce request body size limit
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > settings.max_request_bytes:
        return JSONResponse(status_code=413, content={"detail": "Request entity too large"})

    # Skip strict rate-limit in test environment unless configured, or still keep generous threshold
    if settings.app_env != "testing":
        client_ip = request.client.host if request.client else "unknown"
        is_auth_path = request.url.path.startswith("/api/v1/auth/")
        limit = settings.auth_rate_limit_per_minute if is_auth_path else settings.rate_limit_per_minute
        ok, remaining = await rate_limiter.check(f"{client_ip}:{int(is_auth_path)}", limit=limit)
        if not ok:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry shortly."},
                headers={"X-RateLimit-Remaining": "0"},
            )
    else:
        remaining = settings.rate_limit_per_minute

    try:
        enforce_csrf(request)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    return response
