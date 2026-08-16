"""
Path-sandboxing utilities.

Every local-filesystem tool in this server MUST route user-supplied paths
through `resolve_safe_path` before touching the disk. This is the single
choke point that prevents directory-traversal attacks (e.g. a model or a
malicious prompt trying to read "../../../../etc/passwd" or an absolute
path like "/etc/passwd").
"""
from pathlib import Path

from .config import Config


class PathSecurityError(Exception):
    """Raised when a requested path would escape the sandboxed base directory."""


def resolve_safe_path(user_path: str) -> Path:
    """Resolve `user_path` against Config.BASE_DIR and verify it stays inside it.

    Args:
        user_path: A path as supplied by the model/tool caller. May be
            relative ("notes/file.md") or absolute -- both are treated as
            relative to the sandbox root for safety.

    Returns:
        The resolved, absolute Path, guaranteed to live under Config.BASE_DIR.

    Raises:
        PathSecurityError: If the resolved path would fall outside
            Config.BASE_DIR (e.g. via "..", symlink escape, or an absolute
            path pointing elsewhere).
    """
    base = Config.BASE_DIR.resolve()

    # Strip any leading slash / drive so an "absolute-looking" path supplied
    # by the model is still treated as relative to the sandbox, not the
    # real filesystem root.
    cleaned = user_path.strip()
    cleaned = cleaned.lstrip("/\\")

    candidate = (base / cleaned).resolve()

    try:
        candidate.relative_to(base)
    except ValueError:
        raise PathSecurityError(
            f"Path '{user_path}' resolves outside the allowed base directory "
            f"'{base}'. Access denied."
        )

    return candidate
