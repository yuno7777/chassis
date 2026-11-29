"""Per-tenant sliding-window / token-bucket rate limiter."""

from __future__ import annotations

import math
import time
from collections import deque


class PerTenantRateLimiter:
    """Sliding 60-second window + burst rate limiter keyed by (tenant_id, tool_name)."""

    def __init__(self) -> None:
        self._windows: dict[tuple[str, str], deque[float]] = {}

    def reset(self) -> None:
        self._windows.clear()

    def check_and_consume(
        self,
        tenant_id: str,
        tool_name: str,
        *,
        requests_per_minute: int,
        burst: int,
    ) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        key = (tenant_id, tool_name)
        q = self._windows.setdefault(key, deque())

        # Evict timestamps older than 60s
        cutoff = now - 60.0
        while q and q[0] <= cutoff:
            q.popleft()

        effective_limit = min(requests_per_minute, burst) if burst > 0 else requests_per_minute
        # Also check 1-second burst window and 60-second RPM window
        one_sec_count = sum(1 for ts in q if ts >= now - 1.0)
        if len(q) >= requests_per_minute:
            retry_after = max(1, math.ceil(60.0 - (now - q[0])))
            return False, retry_after
        if burst > 0 and one_sec_count >= effective_limit:
            return False, 1

        q.append(now)
        return True, 0
