"""
agents/execution_agent.py

Execution Agent — calls MCP tools only after explicit human approval.
Kept isolated from ChiefAgent specifically so the approval-gated boundary is
easy to audit and cannot be bypassed by a change elsewhere in the engine
(Section 8 of the HCIE v0.3.1 blueprint).

Maps directly onto the execution-class MCP tools in Section 14:
call_ambulance*, connect_physician* (approval-gated), plus notify_family,
navigate, share_patient_summary.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List

APPROVAL_GATED_ACTIONS = {"call_ambulance", "connect_physician"}


async def _call_ambulance(target: str) -> Dict[str, Any]:
    await asyncio.sleep(0.02)
    return {"status": "dispatched", "hospital": target, "eta_minutes": 7}


async def _notify_family(target: str) -> Dict[str, Any]:
    await asyncio.sleep(0.01)
    return {"status": "notified", "contact": target}


async def _navigate(target: str) -> Dict[str, Any]:
    await asyncio.sleep(0.01)
    return {"status": "route_calculated", "destination": target}


async def _share_patient_summary(target: str) -> Dict[str, Any]:
    await asyncio.sleep(0.01)
    return {"status": "shared", "hospital": target}


async def _connect_physician(target: str) -> Dict[str, Any]:
    await asyncio.sleep(0.02)
    return {"status": "connecting", "doctor": target}


_ACTION_HANDLERS = {
    "call_ambulance": _call_ambulance,
    "notify_family": _notify_family,
    "navigate": _navigate,
    "share_patient_summary": _share_patient_summary,
    "connect_physician": _connect_physician,
}


class ExecutionAgent:
    """Calls MCP tools only after explicit human approval."""

    def __init__(self, mock_mode: bool = True):
        self.mock_mode = mock_mode

    async def execute_plan(self, plan: Dict[str, Any], approved: bool) -> Dict[str, Any]:
        if not approved:
            return {
                "plan_id": plan.get("plan_id"),
                "status": "pending_approval",
                "results": [],
            }

        start = time.time()
        results: List[Dict[str, Any]] = []
        for step in sorted(plan.get("steps", []), key=lambda s: s["order"]):
            handler = _ACTION_HANDLERS.get(step["action"])
            if handler is None:
                results.append({"order": step["order"], "action": step["action"], "status": "unsupported_action"})
                continue
            outcome = await handler(step["target"])
            results.append({"order": step["order"], "action": step["action"], "target": step["target"], **outcome})

        return {
            "plan_id": plan.get("plan_id"),
            "status": "executed",
            "results": results,
            "latency_ms": round((time.time() - start) * 1000, 2),
        }
