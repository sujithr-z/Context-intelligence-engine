"""
gateway/tool_registry.py
The Technical Contract Catalog for the HCIE MCP Gateway.

This module maintains the exact execution contracts, JSON schemas, 
timeout/retry policies, and permission metadata for all MCP tools.
It is strictly decoupled from business capabilities (handled by capability_registry.py)
and service discovery (handled by registry.py).
"""

import asyncio
import logging
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
import structlog
from pydantic import BaseModel, Field, ValidationError

logger = structlog.get_logger()

# ==============================================================================
# 1. Enums & Execution Constraints
# ==============================================================================

class ToolClassification(str, Enum):
    """Defines the operational nature of the tool."""
    DISCOVERY = "discovery"  # Read-only, safe to cache, fan-out friendly
    EXECUTION = "execution"  # State-changing, requires approval gate, no caching
    SYSTEM = "system"        # Internal gateway management tools

class Cacheability(str, Enum):
    """Defines the caching strategy for the Router/Cache modules."""
    CACHEABLE = "cacheable"              # Global cache (e.g., hospital directories)
    SESSION_SCOPED = "session_scoped"    # Cache only within a specific emergency session
    NON_CACHEABLE = "non_cacheable"      # Never cache (e.g., real-time vitals, execution)

class ExecutionPolicy(BaseModel):
    """Operational constraints enforced by the Router and Cache."""
    timeout_ms: int = Field(default=5000, ge=100, le=60000, description="Max execution time")
    max_retries: int = Field(default=0, ge=0, le=5, description="Transient failure retries")
    is_parallel_safe: bool = Field(default=True, description="Safe for asyncio.gather fan-out")
    cacheability: Cacheability = Field(default=Cacheability.NON_CACHEABLE)
    default_cache_ttl_seconds: int = Field(default=300, ge=0, description="TTL if cacheable")

class PermissionMetadata(BaseModel):
    """Security constraints enforced by the Auth (CAAE) module."""
    # Using strings to avoid circular imports with auth.py, but strictly validated.
    required_roles: List[str] = Field(default_factory=list, description="e.g., ['PARAMEDIC', 'CLINICIAN']")
    required_scopes: List[str] = Field(default_factory=list, description="e.g., ['read:patient_phi']")
    min_data_sensitivity_tier: int = Field(default=1, ge=1, le=4, description="1=Public, 4=Admin")
    requires_explicit_consent: bool = Field(default=False, description="Requires patient consent flag")

# ==============================================================================
# 2. Schema & Tool Definition Models
# ==============================================================================

class ToolSchema(BaseModel):
    """Wrapper for JSON Schema definitions to ensure validity and alias handling."""
    schema_type: str = Field(default="object", alias="type")
    properties: Dict[str, Any] = Field(default_factory=dict)
    required: List[str] = Field(default_factory=list)
    additional_properties: bool = Field(default=False, alias="additionalProperties")
    
    # Pydantic V2 config to allow both 'type' and 'schema_type' during parsing
    model_config = {"populate_by_name": True}

class ToolDefinition(BaseModel):
    """The master technical contract for a single MCP tool."""
    tool_id: str = Field(..., description="Unique internal ID (e.g., 'hosp_search_001')")
    name: str = Field(..., description="The exact MCP method name (e.g., 'search_hospitals')")
    description: str = Field(..., description="Human-readable description for LLM/Agent context")
    classification: ToolClassification
    
    input_schema: ToolSchema = Field(default_factory=lambda: ToolSchema(type="object"))
    output_schema: ToolSchema = Field(default_factory=lambda: ToolSchema(type="object"))
    
    execution_policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)
    permission_metadata: PermissionMetadata = Field(default_factory=PermissionMetadata)
    
    tags: List[str] = Field(default_factory=list, description="e.g., ['Emergency', 'PHI']")
    deprecated: bool = Field(default=False)
    deprecation_message: Optional[str] = None

# ==============================================================================
# 3. Tool Registry Implementation
# ==============================================================================

class ToolRegistry:
    """
    Centralized, async-safe registry for MCP tool contracts.
    Provides fast lookups for the Router, Cache, and Auth modules.
    """
    def __init__(self):
        self._tools: Dict[str, ToolDefinition] = {}
        self._lock = asyncio.Lock()  # Prevents race conditions during dynamic registration

    async def register_tool(self, tool: ToolDefinition) -> None:
        """Registers a new tool contract or updates an existing one."""
        async with self._lock:
            if tool.name in self._tools:
                logger.warning("tool_overwritten", tool_name=tool.name)
            
            self._tools[tool.name] = tool
            logger.info(
                "tool_registered", 
                tool_name=tool.name, 
                classification=tool.classification,
                cacheability=tool.execution_policy.cacheability
            )

    def get_tool(self, name: str) -> Optional[ToolDefinition]:
        """Retrieves a tool definition by its exact MCP method name."""
        tool = self._tools.get(name)
        if tool and tool.deprecated:
            logger.warning("accessing_deprecated_tool", tool_name=name, msg=tool.deprecation_message)
        return tool

    def list_tools(
        self, 
        classification: Optional[ToolClassification] = None,
        include_deprecated: bool = False
    ) -> List[ToolDefinition]:
        """Lists tools, optionally filtered by classification."""
        tools = list(self._tools.values())
        
        if classification:
            tools = [t for t in tools if t.classification == classification]
        if not include_deprecated:
            tools = [t for t in tools if not t.deprecated]
            
        return tools

    async def load_from_config(self, file_path: str) -> None:
        """
        Loads tool definitions from a YAML configuration file.
        Implements Graceful Degradation: Fails safely if file is missing.
        """
        path = Path(file_path)
        if not path.exists():
            logger.warning(
                "tool_config_not_found", 
                path=file_path, 
                msg="Continuing with empty tool registry. Tools must be registered dynamically."
            )
            return

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            
            tools_data = data.get("tools", [])
            loaded_count = 0
            
            for item in tools_data:
                try:
                    tool_def = ToolDefinition(**item)
                    await self.register_tool(tool_def)
                    loaded_count += 1
                except ValidationError as e:
                    logger.error("tool_validation_failed", tool_data=item, error=str(e))
            
            logger.info("tool_config_loaded", path=file_path, count=loaded_count)
            
        except yaml.YAMLError as e:
            logger.error("tool_config_yaml_error", path=file_path, error=str(e))
        except Exception as e:
            logger.exception("tool_config_load_failed", path=file_path, error=str(e))

# ==============================================================================
# 4. Global Instance
# ==============================================================================
# Instantiated once and shared across Gateway, Router, and Auth modules.
tool_registry = ToolRegistry()