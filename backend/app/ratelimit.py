"""Small sliding-window rate limiter (per client IP + bucket).

In-memory, so limits are per server process. Good enough for one instance;
for several instances you would move this to Redis.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from .config import settings

LIMITS = {
    "login": (8, 60),
    "signup": (5, 300),
    "upload": (20, 300),
    "match": (60, 60),
    "export": (30, 60),
    "default": (240, 60),
}

_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def client_ip(request: Request) -> str:
    # behind one proxy (Render, Caddy, Nginx) the address the proxy saw is the LAST X-Forwarded-For entry;
    # earlier entries can be forged by the client
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[-1].strip()[:64]
    return request.client.host if request.client else "unknown"


def check(request: Request, bucket: str) -> None:
    if not settings.rate_limit:
        return
    limit, window = LIMITS.get(bucket, LIMITS["default"])
    key = f"{bucket}:{client_ip(request)}"
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            retry = int(window - (now - q[0])) + 1
            raise HTTPException(429, detail="Too many requests. Please slow down.", headers={"Retry-After": str(retry)})
        q.append(now)


def reset() -> None:
    with _lock:
        _hits.clear()
