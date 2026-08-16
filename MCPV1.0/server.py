"""
Research Integration MCP Server (v0.1)
=======================================

A local Model Context Protocol server that lets an MCP host (Claude Desktop,
the MCP Inspector, or any other MCP client) do two things:

  1. Search and read a sandboxed local folder of research documents
     (PDFs, markdown, text, code).
  2. List and read files from public (or token-accessible) GitHub repos.

Design notes (v0.1 scope, matching the project's design doc):
  - Tools:    list_files, read_file, search_docs, list_repo_files, read_repo_file
  - Resources: research://files/{path}, research://directory
  - Prompts:  summarize_document
  - "Gateway" features kept intentionally minimal for v0.1: an in-memory TTL
    cache, structured logging, and a placeholder bearer-token check for the
    optional HTTP transport. See README.md for how to harden these later
    (OAuth2/RBAC, Redis cache, rate limiting, etc).

Run with:
    python -m research_mcp.server                 # stdio transport (Claude Desktop)
    python -m research_mcp.server --transport http # Streamable HTTP transport
"""
import argparse
import logging
import sys
from typing import Optional

from mcp.server.fastmcp import FastMCP

from . import github_tools
from .cache import TTLCache
from .config import Config
from .github_tools import GitHubError
from .pdf_utils import extract_pdf_text
from .security import PathSecurityError, resolve_safe_path

# --------------------------------------------------------------------------
# Logging setup. IMPORTANT: stdio transport uses stdout for the MCP protocol
# itself, so all logging must go to stderr or it will corrupt the protocol
# stream and break the connection to the MCP host.
# --------------------------------------------------------------------------
logging.basicConfig(
    level=getattr(logging, Config.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("research_mcp")

Config.ensure_base_dir()
cache = TTLCache(ttl_seconds=Config.CACHE_TTL_SECONDS)

TEXT_EXTENSIONS = {".txt", ".md", ".py", ".json", ".csv", ".yaml", ".yml", ".rst", ".log"}

mcp = FastMCP(
    "research-integration-server",
    instructions=(
        "This server gives you access to a local research folder of documents "
        "(PDFs, text, markdown, code) and read-only access to GitHub repositories. "
        "Call list_files or search_docs first to discover valid paths before "
        "calling read_file -- do not guess file paths. All local file access is "
        "sandboxed to a single configured base directory; paths outside it will "
        "be rejected."
    ),
)


# --------------------------------------------------------------------------
# Local file tools
# --------------------------------------------------------------------------

@mcp.tool()
def list_files(dir_path: str = ".") -> list[dict]:
    """List files and subdirectories inside the sandboxed research directory.

    Always call this (or search_docs) before read_file, so you know which
    paths actually exist instead of guessing.

    Args:
        dir_path: Path relative to the configured research base directory.
            Use "." for the top-level research folder.

    Returns:
        A list of entries, each: {"name", "path", "type", "size_bytes"},
        where "type" is "file" or "dir". On error, returns a single-item
        list like [{"error": "..."}].
    """
    try:
        target = resolve_safe_path(dir_path)
    except PathSecurityError as e:
        logger.warning("Blocked path traversal attempt in list_files: %s", e)
        return [{"error": str(e)}]

    if not target.exists():
        return [{"error": f"Directory not found: {dir_path}"}]
    if not target.is_dir():
        return [{"error": f"'{dir_path}' is a file, not a directory. Use read_file instead."}]

    try:
        entries = []
        for entry in sorted(target.iterdir()):
            entries.append(
                {
                    "name": entry.name,
                    "path": str(entry.relative_to(Config.BASE_DIR)),
                    "type": "dir" if entry.is_dir() else "file",
                    "size_bytes": entry.stat().st_size if entry.is_file() else None,
                }
            )
        return entries
    except PermissionError as e:
        logger.warning("Permission denied listing %s: %s", dir_path, e)
        return [{"error": f"Permission denied: {e}"}]


@mcp.tool()
def read_file(path: str) -> str:
    """Read the text content of a single file in the sandboxed research directory.

    Supports plain-text formats natively (.txt, .md, .py, .json, .csv, .yaml,
    .yml, .rst, .log) and PDFs via best-effort text extraction (requires the
    optional 'pypdf' package; scanned/image PDFs are not OCR'd in v0.1).

    Args:
        path: Path relative to the base research directory, e.g. "notes/lecture1.md".

    Returns:
        The file's text content (truncated with a notice if very large), or
        a string starting with "[Error]" / "[PDF ...]" describing the problem.
        Errors are returned rather than raised so a single bad file doesn't
        break a larger workflow (e.g. search_docs scanning many files).
    """
    try:
        target = resolve_safe_path(path)
    except PathSecurityError as e:
        logger.warning("Blocked path traversal attempt in read_file: %s", e)
        return f"[Error] {e}"

    if not target.exists():
        return f"[Error] File not found: {path}"
    if target.is_dir():
        return f"[Error] '{path}' is a directory, not a file. Use list_files instead."

    cache_key = f"read_file:{target}:{target.stat().st_mtime}"
    cached = cache.get(cache_key)
    if cached is not None:
        logger.debug("Cache hit for read_file(%s)", path)
        return cached

    suffix = target.suffix.lower()
    try:
        if suffix == ".pdf":
            content = extract_pdf_text(target)
        elif suffix in TEXT_EXTENSIONS or suffix == "":
            raw = target.read_bytes()
            if len(raw) > Config.MAX_FILE_READ_BYTES:
                content = (
                    raw[: Config.MAX_FILE_READ_BYTES].decode("utf-8", errors="replace")
                    + f"\n\n[... truncated: file exceeds {Config.MAX_FILE_READ_BYTES} bytes ...]"
                )
            else:
                content = raw.decode("utf-8", errors="replace")
        else:
            return (
                f"[Error] Unsupported file type '{suffix}' for '{path}'. "
                "Supported: PDF and common text-based formats."
            )
    except PermissionError:
        logger.warning("Permission denied reading %s", path)
        return f"[Error] Permission denied reading: {path}"
    except Exception as e:
        logger.exception("Unexpected error reading file %s", path)
        return f"[Error] Unexpected error reading '{path}': {e}"

    cache.set(cache_key, content)
    return content


@mcp.tool()
def search_docs(query: str, limit: int = 10, extensions: Optional[list[str]] = None) -> list[dict]:
    """Search for a keyword or phrase across all files in the research directory.

    Performs a case-insensitive substring search over file contents (PDFs
    included, if 'pypdf' is installed) and returns matching files along with
    a short surrounding snippet for context.

    Args:
        query: The keyword or phrase to search for. Must not be empty.
        limit: Maximum number of matching files to return (default 10).
        extensions: Optional list of extensions to restrict the search to,
            e.g. [".md", ".pdf"]. Defaults to all supported text/PDF types.

    Returns:
        A list of {"path", "snippet"} dicts for matching files, in the order
        found, up to `limit` results. Returns [{"error": "..."}] on failure.
    """
    if not query or not query.strip():
        return [{"error": "Query must not be empty."}]
    if limit < 1:
        return [{"error": "limit must be a positive integer."}]

    allowed_ext = {e.lower() for e in extensions} if extensions else (TEXT_EXTENSIONS | {".pdf"})
    query_lower = query.lower()
    matches: list[dict] = []

    try:
        for file_path in sorted(Config.BASE_DIR.rglob("*")):
            if len(matches) >= limit:
                break
            if not file_path.is_file() or file_path.suffix.lower() not in allowed_ext:
                continue

            rel_path = str(file_path.relative_to(Config.BASE_DIR))
            content = read_file(rel_path)  # reuses sandboxing, caching, and PDF extraction
            if content.startswith("[Error]"):
                continue

            idx = content.lower().find(query_lower)
            if idx == -1:
                continue

            start = max(0, idx - 80)
            end = min(len(content), idx + len(query) + 80)
            snippet = " ".join(content[start:end].split())
            matches.append({"path": rel_path, "snippet": f"...{snippet}..."})

    except Exception as e:
        logger.exception("search_docs failed")
        return [{"error": f"Search failed: {e}"}]

    return matches


# --------------------------------------------------------------------------
# GitHub tools
# --------------------------------------------------------------------------

@mcp.tool()
def list_repo_files(repo_url: str, path: str = "", ref: Optional[str] = None) -> list[dict]:
    """List files/folders at a path inside a public (or token-accessible) GitHub repo.

    Args:
        repo_url: "owner/repo" or a full URL, e.g. "https://github.com/owner/repo".
        path: Path inside the repo to list (default "" = repo root).
        ref: Optional branch, tag, or commit SHA. Defaults to the repo's default branch.

    Returns:
        A list of {"name", "path", "type", "size"} dicts, or [{"error": "..."}]
        on failure (repo/path not found, rate limited, etc).

    Notes:
        Set the GITHUB_TOKEN environment variable to raise the GitHub API
        rate limit from 60/hr (unauthenticated) to 5,000/hr, and to access
        private repositories you have permission for.
    """
    cache_key = f"list_repo:{repo_url}:{path}:{ref}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        result = github_tools.list_repo_files(repo_url, path, ref)
    except GitHubError as e:
        logger.info("GitHub error in list_repo_files: %s", e)
        return [{"error": str(e)}]
    except Exception as e:
        logger.exception("Unexpected error in list_repo_files")
        return [{"error": f"Unexpected error: {e}"}]

    cache.set(cache_key, result)
    return result


@mcp.tool()
def read_repo_file(repo_url: str, file_path: str, ref: Optional[str] = None) -> str:
    """Read the text content of a single file from a GitHub repository.

    Args:
        repo_url: "owner/repo" or a full GitHub URL.
        file_path: Path to the file within the repo, e.g. "src/main.py".
        ref: Optional branch, tag, or commit SHA.

    Returns:
        The file's decoded text content, or a string starting with "[Error]"
        on failure (not found, rate limited, binary/undecodable file, etc).
    """
    cache_key = f"read_repo:{repo_url}:{file_path}:{ref}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        content = github_tools.read_repo_file(repo_url, file_path, ref)
    except GitHubError as e:
        logger.info("GitHub error in read_repo_file: %s", e)
        return f"[Error] {e}"
    except Exception as e:
        logger.exception("Unexpected error in read_repo_file")
        return f"[Error] Unexpected error: {e}"

    cache.set(cache_key, content)
    return content


# --------------------------------------------------------------------------
# Resources -- expose the same underlying data as addressable MCP resources,
# useful for hosts that prefer resource-style access over tool calls.
# --------------------------------------------------------------------------

@mcp.resource("research://directory")
def directory_resource() -> list[dict]:
    """The root listing of the sandboxed research directory, as an MCP resource."""
    return list_files(".")


@mcp.resource("research://files/{path}")
def file_resource(path: str) -> str:
    """A single research file's content, addressable by its relative path."""
    return read_file(path)


# --------------------------------------------------------------------------
# Prompts -- reusable templates the host/user can invoke to kick off a
# common workflow.
# --------------------------------------------------------------------------

@mcp.prompt()
def summarize_document(path: str) -> str:
    """Build a prompt asking the model to read and summarize a specific document."""
    return (
        f"Please read the file at '{path}' using the read_file tool, then provide "
        "a concise summary highlighting key definitions, arguments, and any "
        "equations or results. If the file cannot be read, say so clearly."
    )


@mcp.prompt()
def research_repo_overview(repo_url: str) -> str:
    """Build a prompt asking the model to explore and summarize a GitHub repo's structure."""
    return (
        f"Please use list_repo_files on '{repo_url}' to explore its structure, "
        "then read any README or key entry-point files with read_repo_file, and "
        "summarize what this repository does and how it's organized."
    )


# --------------------------------------------------------------------------
# Entrypoint
# --------------------------------------------------------------------------

def main() -> None:
    """CLI entrypoint: parse args, log startup config, and run the server."""
    parser = argparse.ArgumentParser(description="Research Integration MCP Server (v0.1)")
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="Transport to run on. 'stdio' is what Claude Desktop uses (default). "
        "'http' runs a local Streamable HTTP server for remote/multi-client use.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind for --transport http")
    parser.add_argument("--port", type=int, default=8000, help="Port to bind for --transport http")
    args = parser.parse_args()

    logger.info("Starting Research Integration MCP Server v0.1")
    logger.info("Base directory (sandbox root): %s", Config.BASE_DIR)
    logger.info("GitHub token configured: %s", "yes" if Config.GITHUB_TOKEN else "no")
    logger.info("Cache TTL: %ss", Config.CACHE_TTL_SECONDS)

    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        if Config.MCP_AUTH_TOKEN:
            logger.warning(
                "MCP_AUTH_TOKEN is set, but v0.1's HTTP transport does not yet "
                "enforce it automatically. Treat this local HTTP server as "
                "trusted-network-only until a real auth gateway is added "
                "(see README 'Extending v0.1' section)."
            )
        else:
            logger.warning(
                "Running HTTP transport with no MCP_AUTH_TOKEN configured -- "
                "anyone who can reach %s:%s can call these tools. "
                "Bind to 127.0.0.1 (default) unless you add real auth.",
                args.host,
                args.port,
            )
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
