"""
gateway/router.py
The Context-Aware Routing Engine (CARE) for the HCIE MCP Gateway.

FIXED BUGS:
- ToolMetadata renamed to ToolDefinition (correct class name)
- tool_registry.get() -> tool_registry.get_tool()
- ExecutionPolicy.is_cacheable -> check cacheability == Cacheability.CACHEABLE
- ExecutionPolicy.cache_ttl_seconds -> default_cache_ttl_seconds
- RoutingContext fields aligned: request_id, session_id, method, params, auth_context
"""

import asyncio
import time
from typing import Any, Dict, List, Optional
from enum import Enum

import httpx
from pydantic import BaseModel, Field

from gateway.registry import ServiceRegistry, ServerStatus
from gateway.tool_registry import ToolRegistry, ToolDefinition, ToolClassification, Cacheability
from gateway.capability_registry import CapabilityRegistry, CapabilityDefinition
from gateway.cache import CacheManager
from gateway.session import SessionManager
from gateway.logger import LoggerManager
from gateway.auth import AuthContext

# ==============================================================================
# 1. Configuration & Settings
# ==============================================================================

class RouterSettings(BaseModel):
    """Configuration for the Routing Engine."""
    mock_mode: bool = True
    default_timeout_ms: int = 5000
    max_concurrent_dispatches: int = 10
    http_retries: int = 2

# ==============================================================================
# 2. Data Contracts (Routing Context & Results)
# ==============================================================================

class RoutingContext(BaseModel):
    """Input contract passed from the Gateway to the Router."""
    request_id: str
    session_id: str
    method: str           # Tool name or Capability name
    params: Dict[str, Any] = Field(default_factory=dict)
    auth_context: AuthContext

class ToolExecutionResult(BaseModel):
    """Result of a single tool dispatch."""
    tool_name: str
    status: str           # "success", "error", "timeout", "cached", "mock"
    data: Optional[Any] = None
    error_message: Optional[str] = None
    latency_ms: float
    endpoint: Optional[str] = None

class RoutingResult(BaseModel):
    """Output contract returned to the Gateway."""
    request_id: str
    session_id: str
    primary_result: Optional[Any] = None
    aggregated_context: Dict[str, Any] = Field(default_factory=dict)
    execution_trace: List[ToolExecutionResult] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

# ==============================================================================
# 3. Context-Aware Routing Engine (CARE)
# ==============================================================================

class ContextAwareRouter:
    """
    The core routing engine. Handles dependency resolution, parallel dispatch,
    and graceful degradation for MCP tool calls.
    """
    def __init__(
        self,
        service_registry: ServiceRegistry,
        tool_registry: ToolRegistry,
        capability_registry: CapabilityRegistry,
        cache_manager: CacheManager,
        session_manager: SessionManager,
        logger: LoggerManager,
        settings: RouterSettings
    ):
        self.service_registry = service_registry
        self.tool_registry = tool_registry
        self.capability_registry = capability_registry
        self.cache_manager = cache_manager
        self.session_manager = session_manager
        self.logger = logger
        self.settings = settings
        self._http_client = httpx.AsyncClient(timeout=settings.default_timeout_ms / 1000.0)

    async def execute(self, context: RoutingContext) -> RoutingResult:
        """Main entry point for the routing pipeline."""
        start_time = time.time()
        trace: List[ToolExecutionResult] = []
        aggregated_context: Dict[str, Any] = {}

        self.logger.info("router_execution_start", method=context.method, session_id=context.session_id)

        try:
            # 1. Try Tool Registry first
            tool_def = self.tool_registry.get_tool(context.method)

            # 2. Check Cache (If applicable DISCOVERY tool)
            if tool_def and tool_def.classification == ToolClassification.DISCOVERY:
                is_cacheable = tool_def.execution_policy.cacheability == Cacheability.CACHEABLE
                if is_cacheable:
                    cache_key = self._generate_cache_key(context.method, context.params)
                    cached_data = await self.cache_manager.backend.get(cache_key)
                    if cached_data is not None:
                        self.logger.info("router_cache_hit", tool=context.method)
                        trace.append(ToolExecutionResult(
                            tool_name=context.method, status="cached",
                            data=cached_data, latency_ms=0.0
                        ))
                        return self._build_result(context, cached_data, trace, start_time)

            # 3. Resolve Capability (for fan-out or metadata)
            capability = self.capability_registry.resolve(context.method)

            # 4. Determine Execution Strategy
            if capability and len(capability.supported_tools) > 1:
                # Concurrent Fan-out for multi-tool capabilities
                results = await self._execute_concurrent(capability.supported_tools, context, trace)
                aggregated_context = results
                primary_result = results
            else:
                # Single Tool Execution (mock or real)
                result = await self._execute_method(context, trace, start_time)
                primary_result = result
                aggregated_context[context.method] = result

            # 5. Update Cache for cacheable DISCOVERY tools
            if tool_def and tool_def.classification == ToolClassification.DISCOVERY:
                is_cacheable = tool_def.execution_policy.cacheability == Cacheability.CACHEABLE
                if is_cacheable:
                    cache_key = self._generate_cache_key(context.method, context.params)
                    ttl = tool_def.execution_policy.default_cache_ttl_seconds
                    await self.cache_manager.backend.set(cache_key, primary_result, ttl)

            # 6. Record in Session History
            await self.session_manager.append_tool_history(context.session_id, {
                "tool": context.method,
                "status": "success",
                "trace_count": len(trace)
            })

            return self._build_result(context, primary_result, trace, start_time, aggregated_context)

        except Exception as e:
            self.logger.exception("router_execution_failed", method=context.method)
            trace.append(ToolExecutionResult(
                tool_name=context.method, status="error",
                error_message=str(e), latency_ms=(time.time() - start_time) * 1000
            ))
            return self._build_result(context, None, trace, start_time, error=str(e))

    async def _execute_method(
        self,
        context: RoutingContext,
        trace: List[ToolExecutionResult],
        start_time: float
    ) -> Any:
        """Execute a single method — mock or real dispatch."""
        tool_def = self.tool_registry.get_tool(context.method)

        if self.settings.mock_mode or tool_def is None:
            # Use built-in mock dispatch
            data = await self._mock_dispatch(context.method, context.params)
            latency = (time.time() - start_time) * 1000
            trace.append(ToolExecutionResult(
                tool_name=context.method, status="mock",
                data=data, latency_ms=latency
            ))
            return data

        # Real dispatch
        server = self.service_registry.get_server_for_tool(tool_def.name)
        if not server:
            data = await self._mock_dispatch(context.method, context.params)
            latency = (time.time() - start_time) * 1000
            trace.append(ToolExecutionResult(
                tool_name=context.method, status="mock",
                data=data, latency_ms=latency,
                endpoint="mock://internal"
            ))
            return data

        return await self._real_dispatch(server.endpoint, tool_def.name, context.params, context.auth_context)

    async def _execute_concurrent(
        self,
        tool_names: List[str],
        context: RoutingContext,
        trace: List[ToolExecutionResult]
    ) -> Dict[str, Any]:
        """Executes multiple tools concurrently using asyncio.gather."""
        tasks = []
        for name in tool_names:
            sub_ctx = RoutingContext(
                request_id=context.request_id,
                session_id=context.session_id,
                method=name,
                params=context.params,
                auth_context=context.auth_context,
            )
            tasks.append(self._execute_method(sub_ctx, trace, time.time()))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        aggregated = {}
        for name, res in zip(tool_names, results):
            if isinstance(res, Exception):
                aggregated[name] = {"error": str(res)}
            else:
                aggregated[name] = res
        return aggregated

    async def _real_dispatch(
        self,
        endpoint: str,
        tool_name: str,
        params: Dict[str, Any],
        auth_context: AuthContext
    ) -> Any:
        """Makes an actual async HTTP/JSON-RPC call to the MCP server."""
        payload = {
            "jsonrpc": "2.0",
            "method": tool_name,
            "params": params,
            "id": auth_context.request_id
        }
        headers = {
            "Authorization": f"Bearer {auth_context.session_id}",
            "X-Request-ID": auth_context.request_id,
            "X-Session-ID": auth_context.session_id
        }

        response = await self._http_client.post(f"{endpoint}/mcp", json=payload, headers=headers)
        response.raise_for_status()
        result = response.json()

        if "error" in result:
            raise RuntimeError(f"MCP Server Error: {result['error'].get('message')}")
        return result.get("result")

    async def _mock_dispatch(self, method: str, params: Dict[str, Any]) -> Any:
        """Simulates an MCP server response for local development."""
        await asyncio.sleep(0.02)  # Simulate network latency

        mock_data = {
            "search_hospitals": [
                {"hospital_id": "H-001", "name": "City General Hospital",  "distance_km": 2.1, "icu_available": True,  "ranking_score": 0.85},
                {"hospital_id": "H-003", "name": "Advanced Neuro & Cardiac", "distance_km": 3.5, "icu_available": True,  "ranking_score": 0.78},
                {"hospital_id": "H-002", "name": "St. Mary's Medical Center", "distance_km": 4.2, "icu_available": False, "ranking_score": 0.60},
            ],
            "get_patient_summary": {
                "patient_id": params.get("patient_id", "P-1001"),
                "age": 45, "blood_group": "O+",
                "allergies": [{"substance": "Penicillin", "severity": "high"}],
                "chronic_conditions": ["Hypertension"],
                "consent_status": {"has_general_consent": True},
            },
            "get_emergency_contacts": [
                {"name": "Jane Doe", "relationship": "Spouse", "phone": "555-0198", "is_primary": True}
            ],
            "get_hospital_details": {
                "hospital_id": params.get("hospital_id", "H-001"),
                "name": "City General Hospital",
                "trauma_level": "Level 2",
                "icu_available": True,
                "phone": "555-0100",
            },
        }
        return mock_data.get(method, {"mock": True, "tool": method, "params": params})

    def _generate_cache_key(self, method: str, params: Dict[str, Any]) -> str:
        """Generates a deterministic cache key."""
        import hashlib, json
        normalized = json.dumps(params, sort_keys=True)
        return hashlib.sha256(f"{method}:{normalized}".encode()).hexdigest()

    def _get_default_discovery_tools(self) -> List[str]:
        """Fallback list of tools for concurrent discovery."""
        return ["get_patient_summary", "search_hospitals", "get_emergency_contacts"]

    def _build_result(
        self,
        context: RoutingContext,
        primary_result: Any,
        trace: List[ToolExecutionResult],
        start_time: float,
        aggregated_context: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None
    ) -> RoutingResult:
        total_latency = (time.time() - start_time) * 1000
        return RoutingResult(
            request_id=context.request_id,
            session_id=context.session_id,
            primary_result=primary_result,
            aggregated_context=aggregated_context or {},
            execution_trace=trace,
            metadata={
                "total_latency_ms": round(total_latency, 2),
                "partial_failure": any(t.status in ["error", "timeout"] for t in trace),
                "error": error
            }
        )

    async def close(self):
        """Cleanup HTTP client."""
        await self._http_client.aclose()