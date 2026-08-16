"""
HCIE MCP Payloads Schema
Defines the Unified MCP Communication Contract (UMCC) - the standardized, 
transport-independent communication boundary between the HCIE internal engine 
and external MCP-compatible servers.

Design Principles:
- Single Responsibility: define communication contracts only.
- Protocol Independence: represent messages independently of HTTP, SSE, or transport.
- Strong Typing: use enums and validated models for all message fields.
- Validation First: verify payload integrity before transmission.
- Loose Coupling: isolate HCIE internals from external MCP server implementations.
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator


# =============================================================================
# Enumerations
# =============================================================================

class MCPMethod(str, Enum):
    """Standardized MCP and JSON-RPC method names."""
    INITIALIZE = "initialize"
    INITIALIZED = "notifications/initialized"
    PING = "ping"
    TOOLS_LIST = "tools/list"
    TOOLS_CALL = "tools/call"
    RESOURCES_LIST = "resources/list"
    PROMPTS_LIST = "prompts/list"

class ErrorCode(int, Enum):
    """Standardized JSON-RPC and custom HCIE error codes."""
    PARSE_ERROR = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS = -32602
    INTERNAL_ERROR = -32603
    # Custom HCIE/MCP codes
    TOOL_EXECUTION_ERROR = -32001
    APPROVAL_REQUIRED = -32002
    TIMEOUT_ERROR = -32003
    RATE_LIMIT_EXCEEDED = -32004


# =============================================================================
# Metadata & Content Models
# =============================================================================

class Metadata(BaseModel):
    """Shared metadata for distributed tracing and session continuity."""
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    correlation_id: Optional[str] = None

class ContentBlock(BaseModel):
    """Represents a single block of content in a tool result (e.g., text, image)."""
    type: str = Field(..., description="Type of content, e.g., 'text', 'image', 'resource'")
    text: Optional[str] = None
    data: Optional[str] = None
    mime_type: Optional[str] = None

class ToolCall(BaseModel):
    """Represents a tool invocation payload."""
    name: str = Field(..., min_length=1, description="The name of the tool to invoke")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Arguments for the tool")

class ToolResult(BaseModel):
    """Represents the output of a tool execution."""
    content: List[ContentBlock] = Field(default_factory=list)
    is_error: bool = False

class ErrorResponse(BaseModel):
    """Represents a structured protocol error."""
    code: ErrorCode
    message: str
    data: Optional[Any] = None


# =============================================================================
# Core MCP Envelopes
# =============================================================================

class MCPRequest(BaseModel):
    """The top-level JSON-RPC 2.0 request envelope."""
    jsonrpc: str = "2.0"
    id: Optional[Union[str, int]] = Field(default_factory=lambda: str(uuid.uuid4()))
    method: str
    params: Optional[Dict[str, Any]] = None
    metadata: Optional[Metadata] = None

    @field_validator("method")
    @classmethod
    def validate_method(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Method name cannot be empty")
        return v.strip()

class MCPResponse(BaseModel):
    """The top-level JSON-RPC 2.0 response envelope."""
    jsonrpc: str = "2.0"
    id: Optional[Union[str, int]] = None
    result: Optional[Any] = None
    error: Optional[ErrorResponse] = None
    metadata: Optional[Metadata] = None

    @model_validator(mode="after")
    def check_result_or_error(self) -> "MCPResponse":
        """Ensures the response contains exactly one of 'result' or 'error'."""
        if self.result is None and self.error is None:
            raise ValueError("MCPResponse must contain either 'result' or 'error'")
        if self.result is not None and self.error is not None:
            raise ValueError("MCPResponse cannot contain both 'result' and 'error'")
        return self


# =============================================================================
# Capability Discovery Payloads
# =============================================================================

class CapabilityRequest(BaseModel):
    """Payload for requesting server capabilities (maps to initialize/tools/list)."""
    client_info: Optional[Dict[str, Any]] = None
    requested_capabilities: Optional[Dict[str, Any]] = None

class CapabilityResponse(BaseModel):
    """Payload detailing server capabilities, supported tools, and server info."""
    server_info: Dict[str, Any] = Field(default_factory=dict)
    capabilities: Dict[str, Any] = Field(default_factory=dict)
    tools: List[Dict[str, Any]] = Field(default_factory=list)