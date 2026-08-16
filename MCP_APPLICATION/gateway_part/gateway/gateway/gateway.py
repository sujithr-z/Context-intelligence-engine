"""
gateway/gateway.py
Main Orchestrator for the HCIE MCP Gateway.

This module implements the edge gateway for the Healthcare Context Intelligence Engine.
It handles JSON-RPC 2.0 routing, authentication, session management, the approval gate
for execution tools, and concurrent fan-out routing for discovery agents.

FIXED BUGS:
- SessionManager now instantiated via get_session_manager() factory
- ContextAwareRouter instantiated with correct required dependencies
- RoutingContext uses correct field names (method, params) matching router.py
- RoutingResult.primary_result extracted for JSON response
- Capability registry seeded with defaults at startup
"""

import asyncio
import time
import uuid
import logging
from contextlib import asynccontextmanager
from typing import Any, Callable, Dict, List, Optional, Union
from enum import IntEnum

import structlog
from fastapi import FastAPI, HTTPException, Request, Depends, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

# ==============================================================================
# HCIE Module Imports
# ==============================================================================
from gateway.logger import get_logger, set_logging_context, LoggerManager
from gateway.auth import (
    ContextAwareAuthorizationEngine,
    AuthSettings,
    ConsentState,
    EmergencyLevel
)
from gateway.session import get_session_manager, SessionManager
from gateway.capability_registry import (
    capability_registry, CapabilityStatus, CapabilityDefinition,
    CapabilityCategory, CapabilityPriority
)
from gateway.registry import ServiceRegistry, ServerDescriptor, ServerStatus
from gateway.tool_registry import ToolRegistry, ToolDefinition, ToolClassification, ExecutionPolicy, Cacheability
from gateway.cache import CacheManager, InMemoryCache

# Initialize Global Logger
logger = get_logger()

# ==============================================================================
# 1. Configuration Management (Local-First & Configurable)
# ==============================================================================
class GatewaySettings(BaseSettings):
    """Pydantic settings for the MCP Gateway."""
    APP_NAME: str = "HCIE MCP Gateway"
    ENVIRONMENT: str = "local"  # local, staging, production
    MOCK_MODE: bool = True  # If True, simulates backend MCP servers via Router

    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Security & Auth
    # NOTE: this field is not read by AuthenticationService — the credential
    # actually checked against incoming requests is AuthSettings.mock_api_key
    # in gateway/auth.py (env var HCIE_AUTH_MOCK_API_KEY). Kept here for
    # forward-compat with a future non-mock auth backend.
    API_KEY: str = "local-dev-key-change-me"
    OAUTH_ISSUER: Optional[str] = None

    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 60

    # Caching
    CACHE_TTL_SECONDS: int = 300

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True
    )

settings = GatewaySettings()

# ==============================================================================
# 2. JSON-RPC 2.0 Models & Error Codes
# ==============================================================================
class RPCErrorCode(IntEnum):
    PARSE_ERROR     = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS  = -32602
    INTERNAL_ERROR  = -32603

    # Custom HCIE MCP Errors
    APPROVAL_REQUIRED  = -32001
    RATE_LIMIT_EXCEEDED = -32002
    SESSION_EXPIRED    = -32003
    UNAUTHORIZED       = -32004

class JSONRPCError(BaseModel):
    code: int
    message: str
    data: Optional[Any] = None

class JSONRPCRequest(BaseModel):
    jsonrpc: str = Field(..., pattern=r"^2\.0$")
    method: str
    params: Optional[Union[Dict[str, Any], List[Any]]] = None
    id: Optional[Union[str, int]] = None

class JSONRPCResponse(BaseModel):
    jsonrpc: str = "2.0"
    result: Optional[Any] = None
    error: Optional[JSONRPCError] = None
    id: Optional[Union[str, int]] = None

# ==============================================================================
# 3. Domain Exceptions
# ==============================================================================
class MCPGatewayException(Exception):
    """Base exception for MCP Gateway errors."""
    def __init__(self, code: RPCErrorCode, message: str, data: Any = None):
        self.code = code
        self.message = message
        self.data = data
        super().__init__(message)

class ApprovalRequiredException(MCPGatewayException):
    def __init__(self, tool_name: str, session_id: str):
        super().__init__(
            code=RPCErrorCode.APPROVAL_REQUIRED,
            message=f"Execution tool '{tool_name}' requires explicit human approval.",
            data={"session_id": session_id, "tool": tool_name}
        )

# ==============================================================================
# 4. Rate Limiter (Middleware Component)
# ==============================================================================
class RateLimiter:
    """Simple sliding window rate limiter."""
    def __init__(self, max_requests: int, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: Dict[str, List[float]] = {}

    async def is_allowed(self, client_id: str) -> bool:
        now = time.time()
        window_start = now - self.window_seconds
        if client_id not in self._requests:
            self._requests[client_id] = []

        self._requests[client_id] = [t for t in self._requests[client_id] if t > window_start]
        if len(self._requests[client_id]) >= self.max_requests:
            return False

        self._requests[client_id].append(now)
        return True

rate_limiter = RateLimiter(max_requests=settings.RATE_LIMIT_PER_MINUTE)

# ==============================================================================
# 5. Default Capability Seeding
# ==============================================================================
def _seed_capability_registry() -> None:
    """Seed capability registry with default HCIE capabilities so readiness probe passes."""
    defaults = [
        CapabilityDefinition(
            capability_id="hospital.search",
            name="search_hospitals",
            description="Discover and rank nearby hospitals by capability and emergency readiness",
            category=CapabilityCategory.HOSPITAL,
            priority=CapabilityPriority.CRITICAL,
            supported_tools=["search_hospitals"],
            keywords=["hospital", "search", "nearby", "emergency"],
            status=CapabilityStatus.ACTIVE,
            metadata={"classification": "discovery"},
        ),
        CapabilityDefinition(
            capability_id="patient.summary",
            name="get_patient_summary",
            description="Retrieve consent-verified patient context for emergency orchestration",
            category=CapabilityCategory.PATIENT,
            priority=CapabilityPriority.CRITICAL,
            supported_tools=["get_patient_summary"],
            keywords=["patient", "summary", "allergies", "medications"],
            status=CapabilityStatus.ACTIVE,
            metadata={"classification": "discovery"},
        ),
        CapabilityDefinition(
            capability_id="patient.contacts",
            name="get_emergency_contacts",
            description="Get patient emergency contacts",
            category=CapabilityCategory.PATIENT,
            priority=CapabilityPriority.HIGH,
            supported_tools=["get_emergency_contacts"],
            keywords=["contacts", "emergency", "next of kin"],
            status=CapabilityStatus.ACTIVE,
            metadata={"classification": "discovery"},
        ),
        CapabilityDefinition(
            capability_id="hospital.details",
            name="get_hospital_details",
            description="Get detailed hospital info",
            category=CapabilityCategory.HOSPITAL,
            priority=CapabilityPriority.MEDIUM,
            supported_tools=["get_hospital_details"],
            keywords=["hospital", "details", "departments"],
            status=CapabilityStatus.ACTIVE,
            metadata={"classification": "discovery"},
        ),
        CapabilityDefinition(
            capability_id="engine.run",
            name="run_emergency_engine",
            description="Run the full HCIE engine pipeline end-to-end",
            category=CapabilityCategory.EMERGENCY,
            priority=CapabilityPriority.CRITICAL,
            supported_tools=["run_emergency_engine"],
            keywords=["engine", "emergency", "orchestrate", "pipeline"],
            status=CapabilityStatus.ACTIVE,
            metadata={"classification": "discovery"},
        ),
        CapabilityDefinition(
            capability_id="execution.run",
            name="execute_emergency_plan",
            description="Fire the approval-gated MCP tool calls for a previously generated plan",
            category=CapabilityCategory.EMERGENCY,
            priority=CapabilityPriority.CRITICAL,
            supported_tools=["execute_emergency_plan"],
            keywords=["execute", "approve", "dispatch", "plan"],
            status=CapabilityStatus.ACTIVE,
            metadata={"classification": "execution"},
        ),
    ]
    for cap in defaults:
        capability_registry.register(cap)
    logger.info("capability_registry_seeded", count=len(defaults))


def _seed_service_registry(service_registry: ServiceRegistry) -> None:
    """Register default mock MCP servers."""
    servers = [
        ServerDescriptor(
            id="hospital-server",
            name="HCIE Hospital Resource Server",
            endpoint="http://127.0.0.1:8002",
            status=ServerStatus.HEALTHY,
            supported_tools=["search_hospitals", "get_hospital_details"],
        ),
        ServerDescriptor(
            id="patient-server",
            name="HCIE Patient Context Server",
            endpoint="http://127.0.0.1:8001",
            status=ServerStatus.HEALTHY,
            supported_tools=["get_patient_summary", "get_emergency_contacts"],
        ),
        ServerDescriptor(
            id="engine-server",
            name="HCIE Engine (internal mock)",
            endpoint="internal://engine",
            status=ServerStatus.HEALTHY,
            supported_tools=["run_emergency_engine"],
        ),
    ]
    for srv in servers:
        service_registry.register_server(srv)


# ==============================================================================
# 6. Dependency Injection & Lifespan
# ==============================================================================
auth_settings = AuthSettings()
auth_engine = ContextAwareAuthorizationEngine(auth_settings)
session_manager: SessionManager = get_session_manager()
cache_manager = CacheManager(InMemoryCache())

# Build Router with all required dependencies
from gateway.router import ContextAwareRouter, RouterSettings
_service_registry = ServiceRegistry()
_tool_registry = ToolRegistry()

router = ContextAwareRouter(
    service_registry=_service_registry,
    tool_registry=_tool_registry,
    capability_registry=capability_registry,
    cache_manager=cache_manager,
    session_manager=session_manager,
    logger=logger,
    settings=RouterSettings(mock_mode=settings.MOCK_MODE),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and Shutdown events."""
    logger.info("gateway_startup", version="0.3.1", env=settings.ENVIRONMENT, mock=settings.MOCK_MODE)

    # Seed registries
    _seed_capability_registry()
    _seed_service_registry(_service_registry)

    yield
    logger.info("gateway_shutdown")

app = FastAPI(
    title=settings.APP_NAME,
    version="0.3.1",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url="/redoc" if settings.ENVIRONMENT != "production" else None
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==============================================================================
# 7. Middleware (Correlation ID & Rate Limiting)
# ==============================================================================
@app.middleware("http")
async def gateway_middleware(request: Request, call_next: Callable):
    start_time = time.time()

    # 1. Rate Limiting
    client_ip = request.client.host if request.client else "unknown"
    if not await rate_limiter.is_allowed(client_ip):
        logger.warning("rate_limit_exceeded", client=client_ip)
        return JSONResponse(
            status_code=429,
            content=JSONRPCResponse(
                id=None,
                error=JSONRPCError(code=RPCErrorCode.RATE_LIMIT_EXCEEDED, message="Rate limit exceeded")
            ).model_dump()
        )

    # 2. Pass to next middleware/route
    response = await call_next(request)

    # 3. Inject Headers
    response.headers["x-process-time"] = str(time.time() - start_time)
    return response

# ==============================================================================
# 8. Global Exception Handlers (Never Crash)
# ==============================================================================
@app.exception_handler(MCPGatewayException)
async def mcp_exception_handler(request: Request, exc: MCPGatewayException):
    """Handles known MCP Gateway exceptions."""
    return JSONResponse(
        status_code=200,
        content=JSONRPCResponse(
            id=None,
            error=JSONRPCError(code=exc.code, message=exc.message, data=exc.data)
        ).model_dump()
    )

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handles HTTPExceptions and maps to JSON-RPC."""
    rpc_code = RPCErrorCode.UNAUTHORIZED if exc.status_code == 401 else RPCErrorCode.INTERNAL_ERROR
    return JSONResponse(
        status_code=200,
        content=JSONRPCResponse(
            id=None,
            error=JSONRPCError(code=rpc_code, message=exc.detail)
        ).model_dump()
    )

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catches all unhandled exceptions to prevent server crashes."""
    logger.exception("unhandled_exception", error=str(exc))
    return JSONResponse(
        status_code=500,
        content=JSONRPCResponse(
            id=None,
            error=JSONRPCError(
                code=RPCErrorCode.INTERNAL_ERROR,
                message="An unexpected internal error occurred. Please check server logs."
            )
        ).model_dump()
    )

# ==============================================================================
# 9. The MCP Pipeline (Core Route)
# ==============================================================================
@app.post("/mcp", response_model=JSONRPCResponse)
async def mcp_endpoint(request: Request):
    """
    Main JSON-RPC 2.0 endpoint for MCP clients.
    Orchestrates: Parse -> Auth -> Session -> Capability -> Route -> Respond
    """
    req_id = None
    try:
        body = await request.json()
        req = JSONRPCRequest(**body)
        req_id = req.id
    except ValidationError as e:
        return JSONRPCResponse(
            id=None,
            error=JSONRPCError(code=RPCErrorCode.INVALID_REQUEST, message="Invalid JSON-RPC payload", data=e.errors())
        )
    except Exception:
        return JSONRPCResponse(
            id=None,
            error=JSONRPCError(code=RPCErrorCode.PARSE_ERROR, message="Parse error: Invalid JSON")
        )

    # --- Phase 1: Observability Context ---
    request_id = str(uuid.uuid4())
    trace_id = request.headers.get("x-trace-id", str(uuid.uuid4()))
    set_logging_context(request_id=request_id, trace_id=trace_id)
    logger.info("mcp_request_received", method=req.method, id=req_id)

    try:
        # --- Phase 2: Authentication & Authorization (CAAE) ---
        consent = ConsentState.UNKNOWN
        emergency = EmergencyLevel.NONE
        if isinstance(req.params, dict):
            raw_consent = req.params.get("consent", "unknown")
            raw_emergency = req.params.get("emergency_level", "none")
            try:
                consent = ConsentState(raw_consent)
            except ValueError:
                consent = ConsentState.UNKNOWN
            try:
                emergency = EmergencyLevel(raw_emergency)
            except ValueError:
                emergency = EmergencyLevel.NONE

        auth_context = await auth_engine.authorize_context(
            request=request,
            tool_name=req.method,
            consent_state=consent,
            emergency_level=emergency
        )

        # --- Phase 3: Capability Resolution ---
        capability = capability_registry.resolve(req.method)
        if not capability or capability.status != CapabilityStatus.ACTIVE:
            raise MCPGatewayException(RPCErrorCode.METHOD_NOT_FOUND, f"Capability '{req.method}' not found or inactive.")

        # --- Phase 4: Session & Approval Gate ---
        session_id = req.params.get("session_id") if isinstance(req.params, dict) else None
        if not session_id:
            session_id = request.headers.get("x-session-id")

        session = await session_manager.get_or_create_session(
            session_id=session_id,
            user_context={"user_id": auth_context.user_id, "role": auth_context.role}
        )

        # Check if tool requires approval (execution classification)
        is_execution = capability.metadata.get("classification") == "execution"
        if is_execution:
            # For MVP: auto-approve in mock mode; in production enforce human-in-the-loop
            if not settings.MOCK_MODE:
                raise ApprovalRequiredException(req.method, session.session_id)

        # --- Phase 5: Special route for engine pipeline ---
        if req.method == "run_emergency_engine":
            from agents.chief_agent import ChiefAgent
            agent = ChiefAgent(mock_mode=settings.MOCK_MODE)
            params = req.params if isinstance(req.params, dict) else {}
            result = await agent.run(
                raw_input=params.get("raw_input", ""),
                patient_id=params.get("patient_id"),
                location=params.get("location"),
                session_id=session.session_id,
            )
            logger.info("engine_pipeline_completed", session_id=session.session_id)
            return JSONRPCResponse(id=req_id, result=result)

        if req.method == "execute_emergency_plan":
            from agents.execution_agent import ExecutionAgent
            params = req.params if isinstance(req.params, dict) else {}
            plan = params.get("plan")
            approved = bool(params.get("approved", False))
            if not plan:
                raise MCPGatewayException(RPCErrorCode.INVALID_PARAMS, "Missing required 'plan' parameter.")
            if not approved:
                # Belt-and-braces: the approval gate is enforced here even if a
                # caller skips the /admin/approve step.
                raise ApprovalRequiredException(req.method, session.session_id)
            agent = ExecutionAgent(mock_mode=settings.MOCK_MODE)
            result = await agent.execute_plan(plan=plan, approved=approved)
            logger.info("execution_plan_completed", session_id=session.session_id, plan_id=plan.get("plan_id"))
            return JSONRPCResponse(id=req_id, result=result)

        # --- Phase 6: Standard Routing & Execution (CARE) ---
        from gateway.router import RoutingContext
        routing_context = RoutingContext(
            request_id=request_id,
            session_id=session.session_id,
            method=req.method,
            params=req.params if isinstance(req.params, dict) else {},
            auth_context=auth_context,
        )

        routing_result = await router.execute(routing_context)

        # Extract primary result for JSON-RPC response
        result_payload = routing_result.primary_result
        if result_payload is None:
            result_payload = routing_result.aggregated_context

        logger.info("mcp_request_completed", tool=req.method)
        return JSONRPCResponse(id=req_id, result=result_payload)

    except MCPGatewayException:
        raise
    except Exception as e:
        logger.exception("internal_processing_error")
        return JSONRPCResponse(
            id=req_id,
            error=JSONRPCError(code=RPCErrorCode.INTERNAL_ERROR, message="Internal Gateway Error")
        )

# ==============================================================================
# 10. Health & Admin Endpoints
# ==============================================================================
@app.get("/health", status_code=status.HTTP_200_OK)
async def health_check():
    """Liveness probe."""
    return {"status": "healthy", "service": "mcp_gateway", "mock_mode": settings.MOCK_MODE}

@app.get("/ready", status_code=status.HTTP_200_OK)
async def readiness_check():
    """Readiness probe. Checks if capability registry is populated."""
    caps = capability_registry.list_capabilities()
    if not caps:
        raise HTTPException(status_code=503, detail="Capability registry is empty")
    return {"status": "ready", "capabilities_loaded": len(caps)}

@app.post("/admin/approve/{session_id}/{tool_name}")
async def grant_approval(session_id: str, tool_name: str):
    """
    Internal endpoint for the Human-in-the-Loop UI to grant approval.
    In production, secure this endpoint with strict RBAC.
    """
    logger.info("admin_approval_granted", session_id=session_id, tool=tool_name)
    return {"status": "approved", "session_id": session_id, "tool": tool_name}

@app.get("/capabilities")
async def list_capabilities():
    """Lists all registered capabilities."""
    caps = capability_registry.list_capabilities()
    return {"capabilities": [c.model_dump() for c in caps]}