"""
scripts/demo.py — exercises the running gateway end-to-end using only the
stdlib (no extra deps needed beyond what the server itself requires).

Usage (with the server already running on :8000):
    python scripts/demo.py
"""
import json
import urllib.request
import uuid

BASE_URL = "http://127.0.0.1:8000"
API_KEY = "local-dev-hcie-key"  # matches .env.example HCIE_AUTH_MOCK_API_KEY
SESSION_ID = str(uuid.uuid4())


def rpc(method: str, params: dict, role: str = "bystander") -> dict:
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": method,
        "params": params,
        "id": str(uuid.uuid4()),
    }).encode()

    req = urllib.request.Request(
        f"{BASE_URL}/mcp",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-api-key": API_KEY,
            "x-mock-role": role,
            "x-session-id": SESSION_ID,
        },
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def get(path: str) -> dict:
    with urllib.request.urlopen(f"{BASE_URL}{path}") as resp:
        return json.loads(resp.read())


def main():
    print("== /health ==")
    print(json.dumps(get("/health"), indent=2))

    print("\n== /ready ==")
    print(json.dumps(get("/ready"), indent=2))

    print("\n== run_emergency_engine (John, chest pain + unconscious, Kakkanad) ==")
    engine_resp = rpc(
        "run_emergency_engine",
        {
            "raw_input": "Chest pain, difficulty breathing, sweating, unconscious",
            "patient_id": "John",
            "location": "Kakkanad",
            "session_id": SESSION_ID,
            "consent": "granted",
            "emergency_level": "high",
        },
    )
    print(json.dumps(engine_resp, indent=2))

    plan = engine_resp["result"]["plan"]
    print(f"\nGenerated plan {plan['plan_id']} — requires human approval before execution.")

    print("\n== execute_emergency_plan (unapproved — should be rejected) ==")
    rejected = rpc(
        "execute_emergency_plan",
        {"plan": plan, "approved": False, "session_id": SESSION_ID,
         "consent": "granted", "emergency_level": "high"},
    )
    print(json.dumps(rejected, indent=2))

    print("\n== /admin/approve (human clicks 'Approve') ==")
    req = urllib.request.Request(
        f"{BASE_URL}/admin/approve/{SESSION_ID}/execute_emergency_plan", method="POST"
    )
    with urllib.request.urlopen(req) as resp:
        print(json.dumps(json.loads(resp.read()), indent=2))

    print("\n== execute_emergency_plan (approved) ==")
    executed = rpc(
        "execute_emergency_plan",
        {"plan": plan, "approved": True, "session_id": SESSION_ID,
         "consent": "granted", "emergency_level": "high"},
    )
    print(json.dumps(executed, indent=2))


if __name__ == "__main__":
    main()
