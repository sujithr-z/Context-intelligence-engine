"""
gateway/registry.py
The Service Registry for the HCIE MCP Gateway.

This module handles Service Discovery for the backend MCP Servers.
It tracks server endpoints, health status, latency, and maps specific 
tools to the servers that host them. The Router uses this registry 
to resolve where to send network requests.
"""
import logging
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

try:
    import structlog
except ImportError:  # pragma: no cover - exercised when structlog is absent
    class _NullLogger:
        def __getattr__(self, _name):
            def _noop(*args, **kwargs):
                return None
            return _noop

    class _StructlogCompat:
        @staticmethod
        def get_logger(*args, **kwargs):
            return _NullLogger()

    structlog = _StructlogCompat()

from pydantic import BaseModel, Field, ValidationError

logger = structlog.get_logger()

# ==============================================================================
# 1. Enums & Core Data Models
# ==============================================================================

class ServerStatus(str, Enum):
    """Health status of an MCP Server."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    UNKNOWN = "unknown"

class ServerDescriptor(BaseModel):
    """
    Metadata and network location for a backend MCP Server.
    """
    id: str = Field(..., description="Unique identifier for the server instance")
    name: str = Field(..., description="Human-readable name (e.g., 'Hospital MCP Server')")
    endpoint: str = Field(..., description="Base URL or connection string (e.g., 'http://localhost:8002/mcp')")
    version: str = Field(default="1.0.0", description="Server software version")
    
    # Health & Telemetry
    status: ServerStatus = Field(default=ServerStatus.UNKNOWN, description="Current health status")
    last_seen: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    latency_ms: float = Field(default=0.0, description="Average response latency in ms")
    
    # Routing
    supported_tools: List[str] = Field(
        default_factory=list, 
        description="List of tool names this server is capable of executing"
    )
    
    metadata: Dict[str, Any] = Field(default_factory=dict)

# ==============================================================================
# 2. Service Registry
# ==============================================================================

class ServiceRegistry:
    """
    Central registry for MCP Server discovery and health tracking.
    Maintains an index of tools to servers for O(1) routing resolution.
    """
    def __init__(self):
        self._servers: Dict[str, ServerDescriptor] = {}
        # Reverse index: tool_name -> server_id
        self._tool_to_server_index: Dict[str, str] = {} 

    def register_server(self, server: ServerDescriptor) -> None:
        """Registers a new MCP Server or updates an existing one."""
        if server.id in self._servers:
            logger.warning("server_overwritten", server_id=server.id)
            # Clean up old tool mappings if overwriting
            self._unmap_server_tools(server.id)

        self._servers[server.id] = server
        
        # Map tools to this server
        for tool_name in server.supported_tools:
            if tool_name in self._tool_to_server_index:
                logger.warning(
                    "tool_mapping_conflict", 
                    tool=tool_name, 
                    existing_server=self._tool_to_server_index[tool_name],
                    new_server=server.id
                )
            self._tool_to_server_index[tool_name] = server.id
            
        logger.info("server_registered", server_id=server.id, name=server.name, tools=len(server.supported_tools))

    def unregister_server(self, server_id: str) -> None:
        """Removes a server from the registry."""
        if server_id in self._servers:
            self._unmap_server_tools(server_id)
            del self._servers[server_id]
            logger.info("server_unregistered", server_id=server_id)

    def _unmap_server_tools(self, server_id: str) -> None:
        """Helper to remove tool mappings for a specific server."""
        server = self._servers.get(server_id)
        if server:
            for tool_name in server.supported_tools:
                if self._tool_to_server_index.get(tool_name) == server_id:
                    del self._tool_to_server_index[tool_name]

    def get_server(self, server_id: str) -> Optional[ServerDescriptor]:
        """Retrieves a specific server by its ID."""
        return self._servers.get(server_id)

    def get_server_for_tool(self, tool_name: str) -> Optional[ServerDescriptor]:
        """
        Resolves a tool name to the MCP Server that hosts it.
        Returns None if the tool is unknown or the server is OFFLINE.
        """
        server_id = self._tool_to_server_index.get(tool_name)
        if not server_id:
            return None
            
        server = self._servers.get(server_id)
        if server and server.status == ServerStatus.OFFLINE:
            logger.warning("server_offline_for_tool", tool=tool_name, server_id=server_id)
            return None
            
        return server

    def update_health(self, server_id: str, status: ServerStatus, latency_ms: float) -> None:
        """Updates the health metrics of a specific server (e.g., from a background health check)."""
        server = self._servers.get(server_id)
        if server:
            server.status = status
            server.latency_ms = latency_ms
            server.last_seen = datetime.now(timezone.utc)
            logger.debug("server_health_updated", server_id=server_id, status=status, latency_ms=latency_ms)

    def get_all_healthy_servers(self) -> List[ServerDescriptor]:
        """Returns a list of all servers currently marked as HEALTHY."""
        return [s for s in self._servers.values() if s.status == ServerStatus.HEALTHY]

    def get_all_servers(self) -> List[ServerDescriptor]:
        """Returns a snapshot of all registered servers."""
        return list(self._servers.values())

    def load_from_config(self, file_path: str) -> None:
        """
        Loads server configurations from a YAML file.
        Implements graceful degradation if the file is missing or malformed.
        """
        path = Path(file_path)
        if not path.exists():
            logger.warning("registry_config_not_found", path=file_path)
            return

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            
            servers_data = data.get("servers", [])
            loaded_count = 0
            for item in servers_data:
                try:
                    server_def = ServerDescriptor(**item)
                    self.register_server(server_def)
                    loaded_count += 1
                except ValidationError as e:
                    logger.error("server_validation_failed", data=item, error=str(e))
            
            logger.info("registry_config_loaded", path=file_path, servers_loaded=loaded_count)
            
        except yaml.YAMLError as e:
            logger.error("registry_config_yaml_error", path=file_path, error=str(e))
        except Exception as e:
            logger.exception("registry_config_load_failed", error=str(e))

# ==============================================================================
# 3. Global Instance
# ==============================================================================
service_registry = ServiceRegistry()