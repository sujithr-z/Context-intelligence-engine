"""
HCIE Emergency Contact Context MCP Server (PACCS)
A privacy-aware, read-only MCP server that exposes authorized emergency contact 
context. It strictly separates context discovery from communication execution.

Design Principles:
- Single Responsibility: Expose contact context only.
- Privacy by Design: Rely on Gateway for auth; expose only authorized data.
- Stateless Execution: Process requests independently.
- Backend Independence: Mock JSON today, FHIR/EHR tomorrow.
"""

import logging
import time
from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

# ==============================================================================
# 0. Configuration & Logging (kept consistent with the other HCIE servers)
# ==============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
logger = logging.getLogger("hcie.emergency_contact_server")

# =============================================================================
# 1. Core Data Models
# =============================================================================

class EmergencyContact(BaseModel):
    """Canonical model for an emergency contact."""
    contact_id: str
    name: str
    relationship: str
    phone: Optional[str] = None
    email: Optional[str] = None
    priority: int
    preferred_contact_method: str
    availability_status: str = "unknown"

class EmergencyContactRequest(BaseModel):
    """Standardized MCP tool invocation envelope."""
    tool_name: str
    parameters: Dict[str, Any]

class ToolResponse(BaseModel):
    """Standardized MCP response envelope."""
    status: str  # "success" or "error"
    tool_name: str
    payload: Optional[Any] = None
    execution_time_ms: float
    metadata: Dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None

class ContactCapability(BaseModel):
    """Capability advertisement model for MCP discovery."""
    tool_name: str
    description: str
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]
    version: str = "1.0.0"

# =============================================================================
# 2. Mock Data Layer (Replaceable with FHIR/EHR backend)
# =============================================================================

MOCK_CONTACTS_DB = {
    "patient_123": [
        EmergencyContact(
            contact_id="c_101",
            name="Jane Doe",
            relationship="spouse",
            phone="+1-555-0101",
            email="jane.doe@example.com",
            priority=1,
            preferred_contact_method="phone",
            availability_status="available"
        ),
        EmergencyContact(
            contact_id="c_102",
            name="John Doe",
            relationship="child",
            phone="+1-555-0102",
            email="john.doe@example.com",
            priority=2,
            preferred_contact_method="sms",
            availability_status="unknown"
        )
    ],
    "patient_456": [
        EmergencyContact(
            contact_id="c_201",
            name="Alice Smith",
            relationship="parent",
            phone="+1-555-0201",
            priority=1,
            preferred_contact_method="phone",
            availability_status="available"
        )
    ]
}

# =============================================================================
# 3. Privacy-Aware Contact Context Server (PACCS)
# =============================================================================

class EmergencyContactServer:
    """
    The Emergency Contact Context MCP Server.
    Provides read-only, privacy-aware contact context to the HCIE orchestration engine.
    """

    def __init__(self):
        self.capabilities = self._register_capabilities()
        self.mock_db = MOCK_CONTACTS_DB

    def _register_capabilities(self) -> List[ContactCapability]:
        """Registers the available MCP tools and their schemas."""
        return [
            ContactCapability(
                tool_name="search_emergency_contacts",
                description="Retrieve all registered emergency contacts for a patient.",
                input_schema={
                    "type": "object",
                    "properties": {"patient_id": {"type": "string"}},
                    "required": ["patient_id"]
                },
                output_schema={"type": "array", "items": {"type": "object"}}
            ),
            ContactCapability(
                tool_name="get_primary_contact",
                description="Retrieve the highest-priority emergency contact for a patient.",
                input_schema={
                    "type": "object",
                    "properties": {"patient_id": {"type": "string"}},
                    "required": ["patient_id"]
                },
                output_schema={"type": "object"}
            ),
            ContactCapability(
                tool_name="get_contact_priority",
                description="Return the notification order of contacts for a patient.",
                input_schema={
                    "type": "object",
                    "properties": {"patient_id": {"type": "string"}},
                    "required": ["patient_id"]
                },
                output_schema={"type": "array", "items": {"type": "string"}}
            ),
            ContactCapability(
                tool_name="list_contact_capabilities",
                description="Expose supported MCP tools and their schemas.",
                input_schema={"type": "object", "properties": {}},
                output_schema={"type": "array", "items": {"type": "object"}}
            ),
            ContactCapability(
                tool_name="health_check",
                description="Verify server availability and operational status.",
                input_schema={"type": "object", "properties": {}},
                output_schema={"type": "object", "properties": {"status": {"type": "string"}}}
            )
        ]

    async def handle_request(self, request: EmergencyContactRequest) -> ToolResponse:
        """Main dispatcher for incoming MCP tool requests."""
        start_time = time.time()
        try:
            if request.tool_name == "search_emergency_contacts":
                payload = self._search_emergency_contacts(request.parameters)
            elif request.tool_name == "get_primary_contact":
                payload = self._get_primary_contact(request.parameters)
            elif request.tool_name == "get_contact_priority":
                payload = self._get_contact_priority(request.parameters)
            elif request.tool_name == "list_contact_capabilities":
                payload = self._list_contact_capabilities()
            elif request.tool_name == "health_check":
                payload = self._health_check()
            else:
                return ToolResponse(
                    status="error",
                    tool_name=request.tool_name,
                    execution_time_ms=(time.time() - start_time) * 1000,
                    error_message=f"Unknown tool: {request.tool_name}"
                )
            
            return ToolResponse(
                status="success",
                tool_name=request.tool_name,
                payload=payload,
                execution_time_ms=(time.time() - start_time) * 1000
            )
        except Exception as e:
            return ToolResponse(
                status="error",
                tool_name=request.tool_name,
                execution_time_ms=(time.time() - start_time) * 1000,
                error_message=f"Internal server error: {str(e)}"
            )

    # =========================================================================
    # Tool Implementations (Read-Only Context Discovery)
    # =========================================================================

    def _search_emergency_contacts(self, params: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Retrieve all registered emergency contacts for a patient."""
        patient_id = params.get("patient_id")
        contacts = self.mock_db.get(patient_id, [])
        return [c.model_dump() for c in contacts]

    def _get_primary_contact(self, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Retrieve the highest-priority emergency contact for a patient."""
        patient_id = params.get("patient_id")
        contacts = self.mock_db.get(patient_id, [])
        if not contacts:
            return None
        primary = min(contacts, key=lambda c: c.priority)
        return primary.model_dump()

    def _get_contact_priority(self, params: Dict[str, Any]) -> List[str]:
        """Return the notification order of contacts for a patient."""
        patient_id = params.get("patient_id")
        contacts = self.mock_db.get(patient_id, [])
        sorted_contacts = sorted(contacts, key=lambda c: c.priority)
        return [c.contact_id for c in sorted_contacts]

    def _list_contact_capabilities(self) -> List[Dict[str, Any]]:
        """Expose supported MCP tools and their schemas."""
        return [cap.model_dump() for cap in self.capabilities]

    def _health_check(self) -> Dict[str, Any]:
        """Verify server availability and operational status."""
        return {"status": "healthy", "server": "emergency_contact_server", "version": "1.0.0"}


# =============================================================================
# 4. MCP Server Wiring
# =============================================================================
# NOTE: The class above (EmergencyContactServer) implements the actual
# business logic, and its `handle_request` dispatcher was already
# request/response shaped for MCP-style invocation, but the file never
# instantiated a FastMCP app or exposed these methods as callable tools —
# so as originally written this module was importable but not runnable
# as a server. The block below is the missing wiring, following the same
# FastMCP + uvicorn pattern used by hospital_server.py and
# patient_context_server.py.

mcp = FastMCP(
    name="HCIE-Emergency-Contact-Server",
    instructions="Provides read-only, privacy-aware emergency contact context. Does not send messages or place calls."
)

_server = EmergencyContactServer()


@mcp.tool()
def search_emergency_contacts(patient_id: str) -> List[Dict[str, Any]]:
    """Retrieve all registered emergency contacts for a patient."""
    logger.info(f"Tool invoked: search_emergency_contacts (patient_id={patient_id})")
    return _server._search_emergency_contacts({"patient_id": patient_id})


@mcp.tool()
def get_primary_contact(patient_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve the highest-priority emergency contact for a patient."""
    logger.info(f"Tool invoked: get_primary_contact (patient_id={patient_id})")
    return _server._get_primary_contact({"patient_id": patient_id})


@mcp.tool()
def get_contact_priority(patient_id: str) -> List[str]:
    """Return the notification order (contact_ids, highest priority first) for a patient."""
    logger.info(f"Tool invoked: get_contact_priority (patient_id={patient_id})")
    return _server._get_contact_priority({"patient_id": patient_id})


@mcp.tool()
def list_contact_capabilities() -> List[Dict[str, Any]]:
    """Expose supported MCP tools and their schemas."""
    return _server._list_contact_capabilities()


@mcp.tool()
def health_check() -> Dict[str, Any]:
    """Verify server availability and operational status."""
    return _server._health_check()


# ==============================================================================
# 5. Server Execution Entry Point
# ==============================================================================
if __name__ == "__main__":
    import uvicorn
    app = mcp.streamable_http_app()
    logger.info("Starting Emergency Contact MCP Server on http://127.0.0.1:8003/mcp")
    uvicorn.run(app, host="127.0.0.1", port=8003)