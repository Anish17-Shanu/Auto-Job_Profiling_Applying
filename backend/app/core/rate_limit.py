import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import settings


class SlidingWindowLimiter:
    """In-process limiter. Per-worker; pair with a reverse proxy limit for multi-replica deployments."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] < now - window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please slow down.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)


limiter = SlidingWindowLimiter()


def rate_limit(bucket: str, limit: int, window_seconds: int = 60):
    async def dependency(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        limiter.check(f"{bucket}:{client}", limit, window_seconds)

    return dependency


auth_limit = rate_limit("auth", 10, 60)
signup_limit = rate_limit("signup", 5, 300)
import_limit = rate_limit("import", 30, 60)
general_limit = rate_limit("general", 600 if not settings.is_production else 240, 60)
