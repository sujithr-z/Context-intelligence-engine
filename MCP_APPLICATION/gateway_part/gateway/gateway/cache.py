"""
gateway/cache.py
The Performance Optimization Layer for the HCIE MCP Gateway.

This module provides a thread-safe, async-compatible caching mechanism with 
LRU eviction, configurable TTLs, and smart key generation. It is designed to 
be transparent to the Router and easily swappable with Redis in the future.
"""

import asyncio
import hashlib
import json
import time
from abc import ABC, abstractmethod
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Optional

try:
    import structlog
except ImportError:  # pragma: no cover - exercised when structlog is absent
    class _NullLogger:
        def __getattr__(self, _name):
            def _noop(*args, **kwargs):
                return None
            return _noop

    class _StructlogCompat:
        @staticmethod
        def get_logger(*args, **kwargs):
            return _NullLogger()

    structlog = _StructlogCompat()

from pydantic import BaseModel, Field

logger = structlog.get_logger()

# ==============================================================================
# 1. Core Data Models
# ==============================================================================

class CacheMetrics(BaseModel):
    """Tracks cache performance and health statistics."""
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    current_size: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return (self.hits / total) if total > 0 else 0.0

class CacheEntry(BaseModel):
    """Represents a single cached item with metadata."""
    value: Any
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime
    hit_count: int = 0

    @property
    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) > self.expires_at

# ==============================================================================
# 2. Abstract Base Class (For future Redis/External implementation)
# ==============================================================================

class CacheBackend(ABC):
    """Abstract interface for cache implementations."""
    
    @abstractmethod
    async def get(self, key: str) -> Optional[Any]:
        pass

    @abstractmethod
    async def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        pass

    @abstractmethod
    async def invalidate(self, key: str) -> None:
        pass

    @abstractmethod
    async def clear(self) -> None:
        pass

    @abstractmethod
    async def get_metrics(self) -> CacheMetrics:
        pass

# ==============================================================================
# 3. In-Memory LRU Cache Implementation
# ==============================================================================

class InMemoryCache(CacheBackend):
    """
    Async-safe, in-memory cache with LRU eviction and TTL support.
    Uses OrderedDict to maintain access order for O(1) LRU eviction.
    """
    def __init__(self, max_size: int = 1000, default_ttl: int = 300):
        self.max_size = max_size
        self.default_ttl = default_ttl
        self._store: OrderedDict[str, CacheEntry] = OrderedDict()
        self._metrics = CacheMetrics()
        self._lock = asyncio.Lock()  # Prevents thundering herd on cache misses

    async def get(self, key: str) -> Optional[Any]:
        async with self._lock:
            entry = self._store.get(key)
            if not entry:
                self._metrics.misses += 1
                return None
            
            if entry.is_expired:
                self._evict_key(key)
                self._metrics.misses += 1
                return None
            
            # Cache hit: update hit count and move to end (most recently used)
            entry.hit_count += 1
            self._store.move_to_end(key)
            self._metrics.hits += 1
            return entry.value

    async def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl)
        entry = CacheEntry(value=value, expires_at=expires_at)

        async with self._lock:
            # If key exists, update it and move to end
            if key in self._store:
                self._store[key] = entry
                self._store.move_to_end(key)
                return

            # Evict if at capacity
            while len(self._store) >= self.max_size:
                self._evict_lru()

            self._store[key] = entry
            self._metrics.current_size = len(self._store)

    async def invalidate(self, key: str) -> None:
        async with self._lock:
            self._evict_key(key)

    async def clear(self) -> None:
        async with self._lock:
            self._store.clear()
            self._metrics.current_size = 0
            logger.info("cache_cleared")

    async def get_metrics(self) -> CacheMetrics:
        async with self._lock:
            # Return a copy to prevent mutation by caller
            return self._metrics.model_copy(update={"current_size": len(self._store)})

    def _evict_key(self, key: str) -> None:
        """Evicts a specific key (must be called within lock)."""
        if key in self._store:
            del self._store[key]
            self._metrics.current_size = len(self._store)

    def _evict_lru(self) -> None:
        """Evicts the least recently used (first) item (must be called within lock)."""
        if self._store:
            # popitem(last=False) removes the first (oldest) item
            self._store.popitem(last=False)
            self._metrics.evictions += 1

# ==============================================================================
# 4. Smart Cache Key Generation
# ==============================================================================

def generate_cache_key(
    capability: str,
    params: Dict[str, Any],
    context: Optional[Dict[str, Any]] = None
) -> str:
    """
    Generates a deterministic, unique cache key based on capability, parameters, 
    and optional session context.
    
    Ensures that {"location": "A", "type": "B"} generates the same key as 
    {"type": "B", "location": "A"} by sorting dictionary keys.
    """
    # Normalize params: sort dict keys and convert to stable JSON string
    def normalize(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: normalize(v) for k, v in sorted(obj.items())}
        elif isinstance(obj, list):
            return [normalize(i) for i in obj]
        return obj

    normalized_params = normalize(params)
    normalized_context = normalize(context) if context else {}
    
    # Combine into a single string and hash
    key_payload = json.dumps({
        "capability": capability,
        "params": normalized_params,
        "context": normalized_context
    }, sort_keys=True, separators=(',', ':'))
    
    # Use SHA-256 for a fixed-length, URL-safe key
    return hashlib.sha256(key_payload.encode('utf-8')).hexdigest()

# ==============================================================================
# 5. Cache Manager (Facade)
# ==============================================================================

class CacheManager:
    """
    High-level facade for caching operations. 
    Handles TTL configuration per capability and provides a clean API for the Router.
    """
    def __init__(self, backend: CacheBackend):
        self.backend = backend
        # Configurable TTLs per capability (in seconds)
        self.ttl_overrides: Dict[str, int] = {
            "search_hospitals": 600,      # 10 minutes
            "get_location": 3600,         # 1 hour
            "get_patient_summary": 300,   # 5 minutes (strict HIPAA/privacy bounds)
        }
        self.default_ttl = 300

    def get_ttl(self, capability: str) -> int:
        return self.ttl_overrides.get(capability, self.default_ttl)

    async def get_or_fetch(
        self,
        capability: str,
        params: Dict[str, Any],
        fetch_func: Callable[[], Awaitable[Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> Any:
        """
        Transparently retrieves data from cache or fetches it via fetch_func.
        This is the primary method the Router should use.
        """
        cache_key = generate_cache_key(capability, params, context)
        
        # 1. Try cache
        cached_value = await self.backend.get(cache_key)
        if cached_value is not None:
            logger.debug("cache_hit", capability=capability, key=cache_key[:8])
            return cached_value

        # 2. Cache miss: fetch from backend
        logger.debug("cache_miss", capability=capability, key=cache_key[:8])
        result = await fetch_func()
        
        # 3. Populate cache (if result is valid)
        if result is not None:
            ttl = self.get_ttl(capability)
            await self.backend.set(cache_key, result, ttl_seconds=ttl)
            
        return result

    async def invalidate_capability(self, capability: str) -> None:
        """
        Bulk invalidation for a specific capability. 
        Note: In-memory implementation requires full clear or key tracking. 
        For MVP, we clear the whole cache. In Redis, this would use SCAN + DEL.
        """
        logger.warning("cache_invalidate_capability", capability=capability)
        await self.backend.clear()

    async def get_metrics(self) -> CacheMetrics:
        return await self.backend.get_metrics()