# Research Integration MCP Server (v0.1)

A local [Model Context Protocol](https://modelcontextprotocol.io) server that
gives an LLM host (Claude Desktop, the MCP Inspector, or any other MCP
client) two capabilities:

1. **Local documents** — list, read, and keyword-search a sandboxed folder
   of PDFs / markdown / text / code.
2. **GitHub (read-only)** — list files in and read files from public (or
   token-accessible) GitHub repositories.

Built with the official [`mcp` Python SDK](https://github.com/modelcontextprotocol/python-sdk)
using `FastMCP`.

```
research-mcp-server/
├── research_mcp/
│   ├── __init__.py
│   ├── config.py        # env-var driven settings
│   ├── security.py      # path sandboxing (prevents directory traversal)
│   ├── cache.py          # simple in-memory TTL cache
│   ├── pdf_utils.py      # best-effort PDF text extraction
│   ├── github_tools.py   # GitHub Contents API wrapper
│   └── server.py         # FastMCP app: tools, resources, prompts, main()
├── research_docs/         # default sandboxed base directory (put your files here)
├── test_client.py         # standalone smoke test (no MCP host required)
├── requirements.txt
└── README.md
```

---

## 1. Install

```bash
# From the project root
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

Or with `uv`:

```bash
uv venv
uv pip install -r requirements.txt
```

## 2. Configure (environment variables)

All configuration is via environment variables (see `research_mcp/config.py`).
None are strictly required for a first run — sane defaults are used.

| Variable              | Default            | Purpose                                                        |
|------------------------|---------------------|------------------------------------------------------------------|
| `RESEARCH_BASE_DIR`    | `./research_docs`   | Sandbox root. All local file tools are locked to this directory. |
| `GITHUB_TOKEN`         | *(empty)*           | GitHub PAT. Raises rate limit 60/hr → 5,000/hr; needed for private repos. |
| `MCP_AUTH_TOKEN`       | *(empty)*           | Placeholder bearer-token for the HTTP transport (see limitations below). |
| `CACHE_TTL_SECONDS`    | `300`               | How long reads are cached in memory.                              |
| `MAX_FILE_READ_BYTES`  | `2000000`           | Per-file read cap, to protect the model's context window.         |
| `MCP_LOG_LEVEL`        | `INFO`              | Python logging level.                                             |

Example:

```bash
export RESEARCH_BASE_DIR=~/Documents/physics-notes
export GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx
```

## 3. Run it directly

```bash
# stdio transport (what Claude Desktop / most MCP hosts use)
python -m research_mcp.server

# Streamable HTTP transport, for remote/multi-client testing
python -m research_mcp.server --transport http --host 127.0.0.1 --port 8000
```

## 4. Test without a full MCP host

### Option A — the bundled smoke-test script

```bash
python test_client.py
```

This spawns the server exactly as Claude Desktop would (subprocess over
stdio), lists the available tools, and calls `list_files`, `search_docs`,
and `list_repo_files` so you can see real output immediately.

### Option B — the official MCP Inspector

```bash
npx @modelcontextprotocol/inspector python -m research_mcp.server
```

This opens a browser UI where you can call each tool manually, inspect
schemas, and view resources/prompts.

## 5. Connect to Claude Desktop

Edit your Claude Desktop config file:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Add an entry (adjust the path to where you cloned this project, and use the
full path to your venv's Python interpreter):

```json
{
  "mcpServers": {
    "research-integration": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["-m", "research_mcp.server"],
      "cwd": "/absolute/path/to/research-mcp-server",
      "env": {
        "RESEARCH_BASE_DIR": "/absolute/path/to/your/documents",
        "GITHUB_TOKEN": "ghp_xxxxxxxxxxxxxxxxxxxx"
      }
    }
  }
}
```

Restart Claude Desktop. You should see a 🔨 tools icon indicating the server
connected, with `list_files`, `read_file`, `search_docs`, `list_repo_files`,
and `read_repo_file` available.

## 6. Example prompts to try once connected

- *"List the files in my research folder."*
- *"Search my documents for 'quantum gravity' and summarize what you find, citing the file names."*
- *"Read welcome.md and tell me what this server does."*
- *"List the top-level files in the GitHub repo modelcontextprotocol/servers."*
- *"Read the README.md from octocat/Hello-World on GitHub."*
- *"Search my PDFs for mentions of 'Wheeler-DeWitt' and summarize the relevant sections."*

---

## Security notes (v0.1)

- **Path sandboxing**: every local file tool resolves paths through
  `security.resolve_safe_path()`, which normalizes `..` traversal attempts
  and absolute-path escapes so they can never leave `RESEARCH_BASE_DIR`.
  This was tested against traversal strings like `../../../../etc/passwd`
  and absolute paths like `/etc/passwd` — both are safely contained inside
  the sandbox.
- **stdio logging**: all logs go to `stderr`, never `stdout`, since `stdout`
  carries the MCP protocol itself over the stdio transport. Mixing the two
  will corrupt the connection.
- **GitHub access is read-only** in v0.1 — there is no `git_commit` /
  `create_pull_request` tool yet, by design, to avoid accidental writes.
- **HTTP transport auth is a placeholder.** `MCP_AUTH_TOKEN` is read and
  logged as configured/not-configured, but v0.1 does **not** enforce it
  automatically over HTTP — treat `--transport http` as trusted-network-only
  (bind to `127.0.0.1`, don't expose it publicly) until you add real
  middleware (see "Extending v0.1" below).

## Known limitations (v0.1)

- PDF extraction uses `pypdf`, which handles text-based PDFs well but does
  **not** OCR scanned/image-only PDFs — those will return a message saying
  no text was found.
- Caching is a single-process in-memory dict (no cross-process or
  multi-instance sharing). Fine for local single-user use; not suitable
  as-is for a multi-instance deployment.
- `search_docs` does a simple case-insensitive substring search — no
  fuzzy matching, ranking, or vector/semantic search.
- No rate limiting on the local tools themselves (only GitHub's own API
  rate limit applies to the GitHub tools).

## Extending v0.1

This project is intentionally modular so each piece can be swapped out:

- **Better PDF parsing**: replace `pdf_utils.extract_pdf_text` with
  `pdfplumber` (better layout/table handling) or add OCR via `pytesseract`
  + `pdf2image` for scanned documents.
- **Semantic search**: replace the substring scan in `search_docs` with
  embeddings + a vector store (e.g. `chromadb`, `faiss`) for real
  similarity search instead of exact keyword matches.
- **Shared/distributed cache**: swap `cache.TTLCache` for a Redis-backed
  cache if you run multiple server instances behind a load balancer.
- **Real HTTP auth**: add Starlette middleware (or an API gateway like
  MintMCP/TrueFoundry) enforcing `MCP_AUTH_TOKEN` or full OAuth2 in front
  of the `--transport http` mode, plus per-tool allow-lists.
- **Write-capable GitHub tools**: add `clone_repo`, `git_commit`, or
  `create_pull_request` tools in `github_tools.py`, gated behind an
  explicit "read-only mode" config flag so they're opt-in.
- **Structured logging/audit trail**: pipe the existing `logging` calls to
  a file or observability backend (e.g. via `python-json-logger` +
  Prometheus/Grafana) for a full audit log of tool invocations.
