"""
Central configuration for the Research Integration MCP Server.

All settings are read from environment variables so the server can be
configured differently per-deployment (e.g. in a Claude Desktop config
file, a shell profile, or a `.env` file loaded before startup) without
touching code.
"""
import os
from pathlib import Path


class Config:
    """Static configuration container, populated once at import time."""

    # Local base directory that ALL local file tools are sandboxed to.
    # Any path a tool tries to access is resolved relative to this and
    # verified to stay inside it (see security.py).
    BASE_DIR: Path = Path(
        os.environ.get("RESEARCH_BASE_DIR", "./research_docs")
    ).expanduser().resolve()

    # Optional GitHub personal access token. Without it, GitHub tools still
    # work for public repos but are subject to GitHub's low unauthenticated
    # rate limit (60 requests/hour).
    GITHUB_TOKEN: str = os.environ.get("GITHUB_TOKEN", "")

    # Optional shared-secret token for the HTTP transport. This is a
    # placeholder "gateway" auth check for v0.1 -- see README for its
    # current limitations and how to harden it later (OAuth2, RBAC, etc).
    MCP_AUTH_TOKEN: str = os.environ.get("MCP_AUTH_TOKEN", "")

    # How long cached reads (local files and GitHub responses) are kept,
    # in seconds. Set to 0 to effectively disable caching.
    CACHE_TTL_SECONDS: int = int(os.environ.get("CACHE_TTL_SECONDS", "300"))

    # Safety cap on how much of a single file is read into memory / returned
    # to the model in one call, to avoid blowing up the LLM's context window.
    MAX_FILE_READ_BYTES: int = int(os.environ.get("MAX_FILE_READ_BYTES", str(2_000_000)))

    LOG_LEVEL: str = os.environ.get("MCP_LOG_LEVEL", "INFO")

    @classmethod
    def ensure_base_dir(cls) -> None:
        """Create the sandboxed base directory if it does not already exist."""
        cls.BASE_DIR.mkdir(parents=True, exist_ok=True)
