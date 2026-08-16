"""
Minimal GitHub integration using the public GitHub REST API (Contents API).

This deliberately avoids `git clone` for v0.1 -- it's simpler, requires no
local disk writes outside the sandbox, and works well for read-only
"list files" / "read a specific file" use cases. If you need full repo
clones later (e.g. for running code, diffing, or committing changes),
consider adding a separate module using GitPython or subprocess + git,
with its own clone-directory sandbox and cleanup logic.
"""
import base64
import re
from typing import Optional

import requests

from .config import Config

GITHUB_API = "https://api.github.com"
_REPO_URL_RE = re.compile(r"^(?:https?://github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


class GitHubError(Exception):
    """Raised for any GitHub API failure (not found, rate limit, bad input, etc)."""


def _parse_repo_url(repo_url: str) -> tuple[str, str]:
    """Extract (owner, repo) from either 'owner/repo' or a full GitHub URL."""
    match = _REPO_URL_RE.match(repo_url.strip())
    if not match:
        raise GitHubError(
            f"Could not parse a GitHub repository from '{repo_url}'. "
            "Expected 'owner/repo' or 'https://github.com/owner/repo'."
        )
    return match.group(1), match.group(2)


def _headers() -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    if Config.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {Config.GITHUB_TOKEN}"
    return headers


def _handle_common_errors(resp: requests.Response, owner: str, repo: str, path: str) -> None:
    if resp.status_code == 404:
        raise GitHubError(f"Not found: {owner}/{repo}/{path} (check the repo name, path, and ref).")
    if resp.status_code == 403:
        remaining = resp.headers.get("X-RateLimit-Remaining")
        if remaining == "0":
            raise GitHubError(
                "GitHub API rate limit exceeded. Set the GITHUB_TOKEN environment "
                "variable to raise your limit from 60/hr to 5,000/hr."
            )
        raise GitHubError(f"Access forbidden for {owner}/{repo}/{path}. It may be a private repo.")
    if resp.status_code >= 400:
        raise GitHubError(f"GitHub API error {resp.status_code} for {owner}/{repo}/{path}: {resp.text[:200]}")


def list_repo_files(repo_url: str, path: str = "", ref: Optional[str] = None) -> list[dict]:
    """List the files/directories at `path` inside a GitHub repository.

    Returns a list of dicts with keys: name, path, type ("file"/"dir"), size.
    """
    owner, repo = _parse_repo_url(repo_url)
    url = f"{GITHUB_API}/repos/{owner}/{repo}/contents/{path.lstrip('/')}"
    params = {"ref": ref} if ref else {}

    resp = requests.get(url, headers=_headers(), params=params, timeout=15)
    _handle_common_errors(resp, owner, repo, path)

    data = resp.json()
    if isinstance(data, dict):  # a single file was requested, not a directory
        data = [data]

    return [
        {
            "name": item["name"],
            "path": item["path"],
            "type": item["type"],
            "size": item.get("size", 0),
        }
        for item in data
    ]


def read_repo_file(repo_url: str, file_path: str, ref: Optional[str] = None) -> str:
    """Read and decode the text content of a single file in a GitHub repository."""
    owner, repo = _parse_repo_url(repo_url)
    url = f"{GITHUB_API}/repos/{owner}/{repo}/contents/{file_path.lstrip('/')}"
    params = {"ref": ref} if ref else {}

    resp = requests.get(url, headers=_headers(), params=params, timeout=15)
    _handle_common_errors(resp, owner, repo, file_path)

    data = resp.json()
    if data.get("type") != "file":
        raise GitHubError(f"'{file_path}' is a {data.get('type', 'unknown')}, not a file.")

    content = data.get("content", "")
    encoding = data.get("encoding", "base64")

    if encoding == "base64":
        try:
            return base64.b64decode(content).decode("utf-8", errors="replace")
        except Exception as e:
            raise GitHubError(f"Failed to decode content of '{file_path}': {e}")

    return content
