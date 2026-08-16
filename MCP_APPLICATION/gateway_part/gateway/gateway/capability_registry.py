"""
gateway/capability_registry.py
The Capability Registry for the HCIE MCP Gateway.

This module maintains a catalog of business capabilities available within HCIE.
It answers "What can the system do?" independent of implementation details.
It manages capability metadata, dependencies, versions, and resolution logic,
providing the Gateway with the necessary business context for routing, caching,
and approval gating.
"""

import logging
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import yaml
import structlog
from pydantic import BaseModel, Field, ValidationError

logger = structlog.get_logger()

# ==============================================================================
# 1. Enums & Core Data Models
# ==============================================================================

class CapabilityStatus(str, Enum):
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    EXPERIMENTAL = "experimental"
    DISABLED = "disabled"

class CapabilityCategory(str, Enum):
    PATIENT = "patient"
    HOSPITAL = "hospital"
    DOCTOR = "doctor"
    EMERGENCY = "emergency"
    MAPS = "maps"
    COMMUNICATION = "communication"
    NOTIFICATION = "notification"
    ANALYTICS = "analytics"
    PLANNING = "planning"

class CapabilityPriority(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

class CapabilityDefinition(BaseModel):
    """
    Metadata definition for a business capability.
    Contains no implementation details, endpoints, or execution logic.
    """
    capability_id: str = Field(..., description="Unique identifier, e.g., 'hospital.search'")
    name: str = Field(..., description="Human-readable name")
    description: str = Field(..., description="Business-level description of the capability")
    category: CapabilityCategory
    version: str = Field(default="1.0.0")
    priority: CapabilityPriority = Field(default=CapabilityPriority.MEDIUM)
    
    # Dependencies are other capability_ids that must be resolved first
    dependencies: List[str] = Field(default_factory=list)
    
    # Supported tools are tool names registered in the Tool Registry
    supported_tools: List[str] = Field(default_factory=list)
    
    status: CapabilityStatus = Field(default=CapabilityStatus.ACTIVE)
    
    # Keywords help the router map natural language intents to this capability
    keywords: List[str] = Field(default_factory=list)
    
    # --- Gateway-Level Orchestration Metadata ---
    requires_approval: bool = Field(
        default=False, 
        description="If True, the Gateway will enforce the Human-in-the-Loop Approval Gate for this capability."
    )
    default_cache_ttl_seconds: int = Field(
        default=300, 
        description="Default TTL for the Cache Manager if this capability involves discovery."
    )
    
    metadata: Dict[str, Any] = Field(default_factory=dict)

# ==============================================================================
# 2. Dependency Resolver & Graph Logic
# ==============================================================================

class DependencyResolver:
    """
    Lightweight graph-based resolver for capability dependencies.
    Detects cycles and computes transitive dependencies.
    """
    def __init__(self, capabilities: Dict[str, CapabilityDefinition]):
        self.capabilities = capabilities

    def get_all_dependencies(self, capability_id: str) -> List[str]:
        """
        Returns a topologically sorted list of all transitive dependencies 
        required to execute the given capability.
        """
        visited: Set[str] = set()
        temp_mark: Set[str] = set()
        result: List[str] = []

        def dfs(cap_id: str):
            if cap_id in temp_mark:
                raise ValueError(f"Cyclic dependency detected involving capability: {cap_id}")
            if cap_id in visited:
                return
            
            temp_mark.add(cap_id)
            cap_def = self.capabilities.get(cap_id)
            if cap_def:
                for dep in cap_def.dependencies:
                    dfs(dep)
            
            temp_mark.remove(cap_id)
            visited.add(cap_id)
            result.append(cap_id)

        dfs(capability_id)
        # The target capability is the last one added; we return everything before it
        return result[:-1]

    def validate_graph(self) -> bool:
        """Validates the entire capability graph for cycles or missing dependencies."""
        for cap_id in self.capabilities:
            try:
                self.get_all_dependencies(cap_id)
            except ValueError as e:
                logger.error("capability_graph_invalid", error=str(e))
                return False
        return True

# ==============================================================================
# 3. Capability Registry
# ==============================================================================

class CapabilityRegistry:
    """
    Central registry for business capabilities.
    Manages registration, resolution, and dependency tracking.
    """
    def __init__(self):
        self._capabilities: Dict[str, CapabilityDefinition] = {}
        # Reverse index: tool_name -> List[capability_id]
        self._tool_to_capability_index: Dict[str, List[str]] = {} 
        self._resolver: Optional[DependencyResolver] = None

    def register(self, capability: CapabilityDefinition) -> None:
        """Registers a new capability or updates an existing one."""
        if capability.capability_id in self._capabilities:
            logger.warning("capability_overwritten", id=capability.capability_id)
        
        self._capabilities[capability.capability_id] = capability
        
        # Update reverse index for tool mapping
        for tool_name in capability.supported_tools:
            if tool_name not in self._tool_to_capability_index:
                self._tool_to_capability_index[tool_name] = []
            if capability.capability_id not in self._tool_to_capability_index[tool_name]:
                self._tool_to_capability_index[tool_name].append(capability.capability_id)
                
        self._resolver = None  # Invalidate dependency cache
        logger.info("capability_registered", id=capability.capability_id, name=capability.name)

    def unregister(self, capability_id: str) -> None:
        """Removes a capability from the registry."""
        if capability_id in self._capabilities:
            cap = self._capabilities.pop(capability_id)
            # Clean up reverse index
            for tool_name in cap.supported_tools:
                if tool_name in self._tool_to_capability_index:
                    if capability_id in self._tool_to_capability_index[tool_name]:
                        self._tool_to_capability_index[tool_name].remove(capability_id)
            self._resolver = None
            logger.info("capability_unregistered", id=capability_id)

    def get(self, capability_id: str) -> Optional[CapabilityDefinition]:
        """Retrieves a specific capability by its ID."""
        return self._capabilities.get(capability_id)

    def get_capabilities_for_tool(self, tool_name: str) -> List[CapabilityDefinition]:
        """
        Reverse lookup: Finds which business capabilities are supported by a specific MCP tool.
        Useful for the Gateway to apply business rules (like approval gates) to technical tool calls.
        """
        cap_ids = self._tool_to_capability_index.get(tool_name, [])
        return [self._capabilities[cap_id] for cap_id in cap_ids if cap_id in self._capabilities]

    def resolve(self, intent_or_name: str) -> Optional[CapabilityDefinition]:
        """
        Resolves a natural language intent or capability name to a CapabilityDefinition.
        Prioritizes ACTIVE capabilities and sorts by priority.
        """
        intent_lower = intent_or_name.lower()
        matches: List[CapabilityDefinition] = []

        for cap in self._capabilities.values():
            if cap.status != CapabilityStatus.ACTIVE:
                continue
            
            # Exact match on ID or Name
            if cap.capability_id.lower() == intent_lower or cap.name.lower() == intent_lower:
                matches.insert(0, cap) # Exact matches go to the front
                continue
                
            # Keyword match
            if any(keyword.lower() in intent_lower for keyword in cap.keywords):
                matches.append(cap)

        if not matches:
            logger.warning("capability_resolution_failed", intent=intent_or_name)
            return None

        # Sort matches by priority (CRITICAL > HIGH > MEDIUM > LOW)
        priority_order = {
            CapabilityPriority.CRITICAL: 0,
            CapabilityPriority.HIGH: 1,
            CapabilityPriority.MEDIUM: 2,
            CapabilityPriority.LOW: 3
        }
        matches.sort(key=lambda c: priority_order.get(c.priority, 99))
        
        return matches[0]

    def list_capabilities(
        self, 
        category: Optional[CapabilityCategory] = None,
        status: Optional[CapabilityStatus] = None
    ) -> List[CapabilityDefinition]:
        """Lists capabilities, optionally filtered by category or status."""
        result = list(self._capabilities.values())
        if category:
            result = [c for c in result if c.category == category]
        if status:
            result = [c for c in result if c.status == status]
        return result

    def get_dependencies(self, capability_id: str) -> List[str]:
        """Returns all transitive dependencies for a capability."""
        resolver = self._get_resolver()
        try:
            return resolver.get_all_dependencies(capability_id)
        except ValueError as e:
            logger.error("dependency_resolution_failed", capability=capability_id, error=str(e))
            return []

    def validate(self, capability: CapabilityDefinition) -> bool:
        """Validates a capability definition against registry rules."""
        # Check if dependencies exist
        for dep in capability.dependencies:
            if dep not in self._capabilities:
                logger.warning("capability_missing_dependency", id=capability.capability_id, dep=dep)
                # We don't return False here to allow out-of-order loading, but we log it.
        return True

    def load_from_config(self, file_path: str) -> None:
        """
        Loads capabilities from a YAML configuration file.
        Implements Graceful Degradation: If the file is missing or invalid, 
        it logs a warning and allows the Gateway to continue starting.
        """
        path = Path(file_path)
        if not path.exists():
            logger.warning(
                "capability_config_not_found", 
                path=file_path, 
                msg="Continuing with empty/default registry. Gateway will not resolve business intents."
            )
            return

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            
            if not data or "capabilities" not in data:
                logger.warning("capability_config_empty", path=file_path)
                return

            capabilities_data = data.get("capabilities", [])
            loaded_count = 0
            for item in capabilities_data:
                try:
                    cap_def = CapabilityDefinition(**item)
                    self.validate(cap_def)
                    self.register(cap_def)
                    loaded_count += 1
                except ValidationError as e:
                    logger.error("capability_validation_failed", data=item, error=str(e))
            
            logger.info("capability_config_loaded", path=file_path, count=loaded_count)
            
            # Validate the entire graph after loading
            if not self._get_resolver().validate_graph():
                logger.error("capability_graph_contains_cycles_or_errors")
                
        except yaml.YAMLError as e:
            logger.error("capability_config_yaml_error", path=file_path, error=str(e))
        except Exception as e:
            logger.exception("capability_config_load_failed", path=file_path, error=str(e))

    def _get_resolver(self) -> DependencyResolver:
        """Lazy initialization of the dependency resolver."""
        if self._resolver is None:
            self._resolver = DependencyResolver(self._capabilities)
        return self._resolver

# ==============================================================================
# 4. Global Instance
# ==============================================================================
# Note: In a production FastAPI app, this would typically be initialized in the 
# `lifespan` context manager and attached to `app.state`. For local-first MVP 
# and ease of testing, a global singleton is provided.
capability_registry = CapabilityRegistry()