# HCIE MCP Servers — made runnable

Four independent MCP (Model Context Protocol) servers, each exposing one
slice of emergency-care context over HTTP:

| Server                          | Port | Exposes                                   |
|----------------------------------|------|--------------------------------------------|
| `patient_context_server.py`      | 8001 | Consent-verified patient summary/contacts  |
| `hospital_server.py`             | 8002 | Ranked hospital/department discovery       |
| `emergency_contact_server.py`    | 8003 | Emergency contact lookup & priority order   |
| `maps_server.py`                 | 8004 | Geocoding + distance/ETA                    |

## What was wrong

- **`maps_server.py` was a completely empty file (0 bytes).** It's now
  fully implemented, following the exact same structure as the other
  two working servers (`hospital_server.py`, `patient_context_server.py`):
  a mock repository, a `FastMCP` app, `@mcp.tool()` functions, a
  read-only resource, a prompt template, and a `uvicorn` entry point.
  It exposes `geocode_address`, `calculate_route`, and
  `resolve_location`, using the same Kochi mock-location data the other
  servers already reference.

- **`emergency_contact_server.py` was importable but not runnable.**
  It fully implemented an `EmergencyContactServer` class with an async
  `handle_request` dispatcher and five working methods (search
  contacts, get primary contact, get contact priority, list
  capabilities, health check) — but it never created a `FastMCP` app,
  never registered any of those methods as MCP tools, and had no
  `if __name__ == "__main__":` block. There was no way to actually
  start it as a server. I added the missing `FastMCP` wiring (thin
  `@mcp.tool()` wrappers around the existing methods) and a `uvicorn`
  entry point on port 8003, keeping all of the original logic
  untouched.

- **No `requirements.txt`** — added (`mcp`, `pydantic`, `uvicorn`).
- **No way to run everything at once** — added `run_all.py`, which
  launches all four as subprocesses and shuts them down together on
  Ctrl+C.

`hospital_server.py` and `patient_context_server.py` were already
complete and correct as uploaded — no changes were made to their logic.

## Run it

```bash
pip install -r requirements.txt

# one at a time
python3 servers/hospital_server.py

# or all four together
python3 run_all.py
```

Each server listens on `http://127.0.0.1:<port>/mcp` using MCP's
streamable-HTTP transport, so it's ready to be added as an MCP
connector in any MCP-compatible client (Claude Desktop, an MCP
Inspector session, etc.), or called directly by an orchestrator over
HTTP.

## Notes

- Data is mock/in-memory in all four servers and resets on restart —
  none of them share state, and none of them talk to each other.
- I verified all four import cleanly and exercised every tool function
  (hospital ranking, patient consent/override logic, contact priority
  ordering, geocoding + ETA math) against a local test-only shim of the
  `mcp`/`pydantic` packages, since this environment has no network
  access to actually `pip install` the real ones. Run
  `pip install -r requirements.txt` and try `python3 run_all.py`
  yourself to confirm against the real `mcp` package.
- `emergency_contact_server.py`'s mock patient IDs (`patient_123`,
  `patient_456`) don't match `patient_context_server.py`'s
  (`P-1001`, `P-1002`) or `hospital_server.py`'s hospital IDs
  (`H-001`..`H-003`) — each server's mock data was written
  independently, so if you wire these together behind a gateway,
  you'll want a shared mock ID space (or a real backend) rather than
  relying on IDs lining up across servers as-is.
