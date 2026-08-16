"""
Minimal in-memory TTL cache.

This is intentionally simple for v0.1: a single process, in-memory,
thread-safe dict with expiry. It avoids repeated disk reads / GitHub API
calls for the same query within a short window. Swap this out for Redis
or another shared cache if you scale to multiple server instances later
(see the TrueFoundry/MintMCP-style gateway caching discussed in the
project's design docs).
"""
import time
from threading import Lock
from typing import Any, Optional


class TTLCache:
    """A tiny thread-safe cache where each entry expires after `ttl` seconds."""

    def __init__(self, ttl_seconds: int = 300):
        self.ttl = ttl_seconds
        self._store: dict[str, tuple[Any, float]] = {}
        self._lock = Lock()

    def get(self, key: str) -> Optional[Any]:
        """Return the cached value for `key`, or None if missing/expired."""
        if self.ttl <= 0:
            return None
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expires_at = entry
            if time.time() > expires_at:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: Any) -> None:
        """Store `value` under `key` with the configured TTL."""
        if self.ttl <= 0:
            return
        with self._lock:
            self._store[key] = (value, time.time() + self.ttl)

    def clear(self) -> None:
        """Remove all cached entries."""
        with self._lock:
            self._store.clear()
