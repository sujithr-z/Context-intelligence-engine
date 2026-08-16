"""
HCIE Schema Validation Test Suite
Runs import + functional tests for all 5 schema modules.
Execute with:  python3 schemas/test_schemas.py
"""

import sys
import traceback
from datetime import datetime, timezone

# ── colour helpers ────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"
BOLD   = "\033[1m"

passed = 0
failed = 0


def ok(msg: str) -> None:
    global passed
    passed += 1
    print(f"  {GREEN}✓{RESET}  {msg}")


def fail(msg: str, err: Exception) -> None:
    global failed
    failed += 1
    print(f"  {RED}✗{RESET}  {msg}")
    print(f"     {RED}{type(err).__name__}: {err}{RESET}")


def section(title: str) -> None:
    print(f"\n{BOLD}{YELLOW}══ {title} ══{RESET}")


# =============================================================================
# 1. graph_node.py
# =============================================================================
section("graph_node.py – ContextGraph / GraphNode / GraphEdge")

try:
    from graph_node import (
        ContextGraph, GraphEdge, GraphNode, NodeMetadata,
        NodeType, Provenance, RelationshipType,
    )
    ok("Module imported successfully")
except Exception as e:
    fail("Import failed", e)
    sys.exit(1)

# 1a – Create two valid nodes
try:
    p = GraphNode(node_type=NodeType.PATIENT, label="John Doe")
    h = GraphNode(node_type=NodeType.HOSPITAL, label="City General Hospital")
    ok("GraphNode instances created (PATIENT, HOSPITAL)")
except Exception as e:
    fail("GraphNode creation", e)

# 1b – Create a valid edge between the two nodes
try:
    edge = GraphEdge(
        source_node_id=p.node_id,
        target_node_id=h.node_id,
        relationship_type=RelationshipType.NEAREST_TO,
    )
    ok("GraphEdge created (NEAREST_TO)")
except Exception as e:
    fail("GraphEdge creation", e)

# 1c – Build a valid ContextGraph
try:
    graph = ContextGraph(nodes=[p, h], edges=[edge])
    ok(f"ContextGraph created (graph_id={graph.graph_id[:8]}…)")
except Exception as e:
    fail("ContextGraph creation", e)

# 1d – Self-loop must be rejected
try:
    bad_edge = GraphEdge(
        source_node_id=p.node_id,
        target_node_id=p.node_id,
        relationship_type=RelationshipType.CONNECTED_TO,
    )
    ContextGraph(nodes=[p], edges=[bad_edge])
    fail("Self-loop should have raised ValueError", AssertionError("No error raised"))
except Exception:
    ok("Self-loop correctly rejected by validator")

# 1e – Dangling edge reference must be rejected
try:
    dangling = GraphEdge(
        source_node_id=p.node_id,
        target_node_id="non-existent-id",
        relationship_type=RelationshipType.TREATS,
    )
    ContextGraph(nodes=[p], edges=[dangling])
    fail("Dangling edge should have raised ValueError", AssertionError("No error raised"))
except Exception:
    ok("Dangling edge reference correctly rejected")

# 1f – Provenance with confidence bounds
try:
    prov = Provenance(source="ehr_system", confidence=0.92)
    assert 0.0 <= prov.confidence <= 1.0
    ok("Provenance model with confidence=0.92 validated")
except Exception as e:
    fail("Provenance validation", e)


# =============================================================================
# 2. intent.py
# =============================================================================
section("intent.py – TaskIntent / IntentType / PriorityLevel")

try:
    from intent import IntentType, PriorityLevel, ResourceType, TaskIntent
    ok("Module imported successfully")
except Exception as e:
    fail("Import failed", e)
    sys.exit(1)

# 2a – Valid emergency intent
try:
    intent = TaskIntent(
        intent_type=IntentType.EMERGENCY_ASSISTANCE,
        priority=PriorityLevel.CRITICAL,
        description="  Patient collapsed, need ambulance  ",
        symptoms=["chest pain", "shortness of breath", "chest pain"],  # duplicate
        required_resources=[ResourceType.AMBULANCE, ResourceType.HOSPITAL],
        required_capabilities=["dispatch_ambulance", "Dispatch_Ambulance"],  # dup+case
    )
    assert intent.description == "Patient collapsed, need ambulance", "strip failed"
    assert intent.symptoms.count("chest pain") == 1, "duplicate symptom not removed"
    assert intent.required_capabilities.count("dispatch_ambulance") == 1, "dup cap not removed"
    ok(f"TaskIntent created and normalised (id={intent.intent_id[:8]}…)")
except Exception as e:
    fail("TaskIntent creation / normalisation", e)

# 2b – Low-priority emergency auto-corrected to HIGH
try:
    i2 = TaskIntent(
        intent_type=IntentType.EMERGENCY_ASSISTANCE,
        priority=PriorityLevel.LOW,
        description="Emergency call",
    )
    assert i2.priority == PriorityLevel.HIGH, f"expected HIGH, got {i2.priority}"
    ok("Auto-correction LOW→HIGH for EMERGENCY_ASSISTANCE verified")
except Exception as e:
    fail("Priority auto-correction", e)

# 2c – Empty description must be rejected
try:
    TaskIntent(
        intent_type=IntentType.GENERAL_INQUIRY,
        priority=PriorityLevel.LOW,
        description="   ",
    )
    fail("Blank description should have raised", AssertionError("No error raised"))
except Exception:
    ok("Blank description correctly rejected")

# 2d – Confidence out of range must be rejected
try:
    TaskIntent(
        intent_type=IntentType.GENERAL_INQUIRY,
        priority=PriorityLevel.LOW,
        description="Valid description",
        confidence=1.5,
    )
    fail("Confidence > 1.0 should have raised", AssertionError("No error raised"))
except Exception:
    ok("Confidence > 1.0 correctly rejected")


# =============================================================================
# 3. mcp_payloads.py
# =============================================================================
section("mcp_payloads.py – MCPRequest / MCPResponse / ToolCall / ToolResult")

try:
    from mcp_payloads import (
        CapabilityRequest, CapabilityResponse, ContentBlock,
        ErrorCode, ErrorResponse, MCPMethod, MCPRequest, MCPResponse,
        Metadata, ToolCall, ToolResult,
    )
    ok("Module imported successfully")
except Exception as e:
    fail("Import failed", e)
    sys.exit(1)

# 3a – Valid MCPRequest
try:
    req = MCPRequest(method=MCPMethod.TOOLS_CALL, params={"tool": "find_hospital"})
    assert req.jsonrpc == "2.0"
    ok(f"MCPRequest created (id={str(req.id)[:8]}…)")
except Exception as e:
    fail("MCPRequest creation", e)

# 3b – Empty method must be rejected
try:
    MCPRequest(method="   ")
    fail("Empty method should have raised", AssertionError("No error raised"))
except Exception:
    ok("Empty method correctly rejected")

# 3c – Valid MCPResponse with result
try:
    resp = MCPResponse(id="req-1", result={"hospitals": []})
    ok("MCPResponse (result branch) created")
except Exception as e:
    fail("MCPResponse (result) creation", e)

# 3d – Valid MCPResponse with error
try:
    err_resp = MCPResponse(
        id="req-2",
        error=ErrorResponse(code=ErrorCode.INTERNAL_ERROR, message="Unexpected failure"),
    )
    ok("MCPResponse (error branch) created")
except Exception as e:
    fail("MCPResponse (error) creation", e)

# 3e – Both result AND error must be rejected
try:
    MCPResponse(
        id="req-3",
        result={"data": "x"},
        error=ErrorResponse(code=ErrorCode.PARSE_ERROR, message="oops"),
    )
    fail("Both result+error should have raised", AssertionError("No error raised"))
except Exception:
    ok("Both result+error correctly rejected")

# 3f – Neither result nor error must be rejected
try:
    MCPResponse(id="req-4")
    fail("Neither result nor error should have raised", AssertionError("No error raised"))
except Exception:
    ok("Neither result nor error correctly rejected")

# 3g – ToolCall and ToolResult
try:
    tc = ToolCall(name="find_nearest_hospital", arguments={"lat": 12.9, "lon": 77.6})
    tr = ToolResult(content=[ContentBlock(type="text", text="Apollo Hospital – 2km")])
    ok("ToolCall and ToolResult created")
except Exception as e:
    fail("ToolCall / ToolResult creation", e)


# =============================================================================
# 4. plan.py
# =============================================================================
section("plan.py – ExecutionPlan / PlanStep / RetryPolicy")

try:
    from plan import (
        ApprovalRequirement, ExecutionPlan, ExecutionStatus,
        PlanActionType, PlanStep, PriorityLevel as PlanPriority, RetryPolicy,
    )
    ok("Module imported successfully")
except Exception as e:
    fail("Import failed", e)
    sys.exit(1)

# 4a – Single-step plan
try:
    step1 = PlanStep(
        step_id="step-1",
        action_type=PlanActionType.DISCOVERY,
        target_tool="find_hospital",
        inputs={"query": "nearest ER"},
        retry_policy=RetryPolicy(max_retries=3, delay_ms=500, backoff_multiplier=2.0),
    )
    plan = ExecutionPlan(intent_id="intent-abc", steps=[step1])
    assert plan.status == ExecutionStatus.DRAFT
    ok(f"Single-step ExecutionPlan created (plan_id={plan.plan_id[:8]}…)")
except Exception as e:
    fail("Single-step plan", e)

# 4b – Multi-step plan with valid dependency chain
try:
    s1 = PlanStep(step_id="s1", action_type=PlanActionType.DISCOVERY,  target_tool="find_hospital")
    s2 = PlanStep(step_id="s2", action_type=PlanActionType.EXECUTION,  target_tool="dispatch_ambulance", depends_on=["s1"])
    s3 = PlanStep(step_id="s3", action_type=PlanActionType.NOTIFICATION, target_tool="notify_kin", depends_on=["s1"])
    plan2 = ExecutionPlan(intent_id="intent-xyz", steps=[s1, s2, s3])
    ok("Multi-step DAG plan created (s1→s2, s1→s3)")
except Exception as e:
    fail("Multi-step plan", e)

# 4c – Circular dependency must be rejected
try:
    ca = PlanStep(step_id="ca", action_type=PlanActionType.ANALYSIS, target_tool="tool-a", depends_on=["cb"])
    cb = PlanStep(step_id="cb", action_type=PlanActionType.ANALYSIS, target_tool="tool-b", depends_on=["ca"])
    ExecutionPlan(intent_id="intent-circ", steps=[ca, cb])
    fail("Circular dependency should have raised", AssertionError("No error raised"))
except Exception:
    ok("Circular dependency correctly detected and rejected")

# 4d – Unknown dependency reference must be rejected
try:
    sx = PlanStep(step_id="sx", action_type=PlanActionType.ROUTING, target_tool="route", depends_on=["ghost-step"])
    ExecutionPlan(intent_id="intent-ghost", steps=[sx])
    fail("Unknown dependency should have raised", AssertionError("No error raised"))
except Exception:
    ok("Unknown dependency reference correctly rejected")

# 4e – Duplicate step IDs must be rejected
try:
    d1 = PlanStep(step_id="dup", action_type=PlanActionType.DISCOVERY, target_tool="t1")
    d2 = PlanStep(step_id="dup", action_type=PlanActionType.DISCOVERY, target_tool="t2")
    ExecutionPlan(intent_id="intent-dup", steps=[d1, d2])
    fail("Duplicate step_id should have raised", AssertionError("No error raised"))
except Exception:
    ok("Duplicate step_id correctly rejected")

# 4f – Empty steps must be rejected (min_length=1)
try:
    ExecutionPlan(intent_id="intent-empty", steps=[])
    fail("Empty steps list should have raised", AssertionError("No error raised"))
except Exception:
    ok("Empty steps list correctly rejected")


# =============================================================================
# 5. retrieval_result.py
# =============================================================================
section("retrieval_result.py – RetrievalResult / RetrievedItem / Provenance")

try:
    from retrieval_result import (
        EntityType, Provenance as RProvenance, RankingMetadata,
        RetrievedItem, RetrievalResult,
    )
    ok("Module imported successfully")
except Exception as e:
    fail("Import failed", e)
    sys.exit(1)

# 5a – Single valid item in a result
try:
    prov = RProvenance(source_server="hospital_mcp", capability_invoked="find_nearest_hospital")
    rank = RankingMetadata(relevance_score=0.97, ranking_position=0, confidence=0.9)
    item = RetrievedItem(
        entity_type=EntityType.HOSPITAL,
        payload={"name": "Apollo Hospitals", "distance_km": 1.2},
        provenance=prov,
        ranking=rank,
    )
    result = RetrievalResult(
        source_agent="hospital_discovery_agent",
        entity_type=EntityType.HOSPITAL,
        items=[item],
    )
    ok(f"RetrievalResult created (result_id={result.result_id[:8]}…)")
except Exception as e:
    fail("RetrievalResult creation", e)

# 5b – Entity type mismatch must be rejected
try:
    prov2 = RProvenance(source_server="doctor_mcp", capability_invoked="find_doctor")
    mismatch = RetrievedItem(
        entity_type=EntityType.DOCTOR,   # <-- DOCTOR inside a HOSPITAL result
        payload={"name": "Dr. Rao"},
        provenance=prov2,
    )
    RetrievalResult(
        source_agent="hospital_agent",
        entity_type=EntityType.HOSPITAL,
        items=[mismatch],
    )
    fail("Entity type mismatch should have raised", AssertionError("No error raised"))
except Exception:
    ok("Entity type mismatch correctly rejected")

# 5c – Empty items list is fine (informational retrieval with zero results)
try:
    empty_result = RetrievalResult(
        source_agent="contact_agent",
        entity_type=EntityType.CONTACT,
    )
    assert empty_result.items == []
    ok("Empty items list accepted (valid zero-result response)")
except Exception as e:
    fail("Empty items retrieval", e)

# 5d – Relevance score out of range must be rejected
try:
    RankingMetadata(relevance_score=1.5, ranking_position=0, confidence=0.5)
    fail("relevance_score > 1.0 should have raised", AssertionError("No error raised"))
except Exception:
    ok("relevance_score > 1.0 correctly rejected")


# =============================================================================
# Summary
# =============================================================================
total = passed + failed
print(f"\n{'═'*50}")
if failed == 0:
    print(f"{BOLD}{GREEN}  ALL {total} TESTS PASSED  ✓{RESET}")
else:
    print(f"{BOLD}{RED}  {passed}/{total} PASSED — {failed} FAILED  ✗{RESET}")
print(f"{'═'*50}\n")

sys.exit(0 if failed == 0 else 1)
