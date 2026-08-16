"""
HCIE Execution Plan Schema
Defines the Declarative Healthcare Execution Plan (DHEP) - the structured 
decision contract between reasoning (Planner) and execution (Router/Gateway).

Design Principles:
- Single Responsibility: represent execution plans only.
- Execution Independence: define what should happen, not how.
- Strong Typing: use enums and validated models.
- Validation First: ensure structural correctness before execution.
- Framework Independence: free of transport or persistence concerns.
"""

import uuid
from collections import deque
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


# =============================================================================
# Enumerations
# =============================================================================

class ExecutionStatus(str, Enum):
    """Lifecycle states for a plan or individual step."""
    DRAFT = "draft"
    VALIDATED = "validated"
    APPROVED = "approved"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"

class PriorityLevel(str, Enum):
    """Urgency levels for the plan or step."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

class PlanActionType(str, Enum):
    """Categorization of the planned action."""
    DISCOVERY = "discovery"       # Retrieving context/data
    EXECUTION = "execution"       # Triggering a real-world effect
    NOTIFICATION = "notification" # Alerting a human
    ANALYSIS = "analysis"         # Processing or ranking data
    ROUTING = "routing"           # Navigation or logistics


# =============================================================================
# Nested Configuration Models
# =============================================================================

class RetryPolicy(BaseModel):
    """Fault-tolerance configuration for a step."""
    max_retries: int = Field(default=0, ge=0, description="Maximum number of retry attempts")
    delay_ms: int = Field(default=0, ge=0, description="Initial delay between retries")
    backoff_multiplier: float = Field(default=1.0, ge=1.0, description="Exponential backoff factor")

class ApprovalRequirement(BaseModel):
    """Human-in-the-loop configuration for a step."""
    requires_approval: bool = False
    approval_reason: Optional[str] = None
    approver_role: Optional[str] = None


# =============================================================================
# Core Plan Models
# =============================================================================

class PlanStep(BaseModel):
    """Represents a single orchestration action within the plan."""
    step_id: str = Field(..., description="Unique identifier for this step")
    action_type: PlanActionType
    target_tool: str = Field(..., description="The MCP tool/capability to invoke")
    inputs: Dict[str, Any] = Field(default_factory=dict, description="Parameters for the tool")
    depends_on: List[str] = Field(default_factory=list, description="List of prerequisite step_ids")
    priority: PriorityLevel = PriorityLevel.MEDIUM
    estimated_duration_ms: Optional[int] = Field(default=None, ge=0)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    approval_requirement: ApprovalRequirement = Field(default_factory=ApprovalRequirement)
    status: ExecutionStatus = ExecutionStatus.DRAFT

class PlanMetadata(BaseModel):
    """Contextual and provenance information for the plan."""
    planner_version: str = "1.0.0"
    context_graph_version: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reasoning_summary: Optional[str] = None

class ExecutionPlan(BaseModel):
    """
    The Declarative Healthcare Execution Plan (DHEP).
    The authoritative contract between reasoning and execution.
    """
    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    intent_id: str = Field(..., description="Reference to the originating TaskIntent")
    steps: List[PlanStep] = Field(..., min_length=1, description="Ordered list of orchestration steps")
    overall_priority: PriorityLevel = PriorityLevel.MEDIUM
    confidence_score: float = Field(default=1.0, ge=0.0, le=1.0)
    status: ExecutionStatus = ExecutionStatus.DRAFT
    metadata: PlanMetadata = Field(default_factory=PlanMetadata)

    # =========================================================================
    # Structural Validators
    # =========================================================================

    @model_validator(mode="after")
    def validate_plan_integrity(self) -> "ExecutionPlan":
        """
        Ensures the plan is structurally sound and executable:
        1. Step IDs are unique.
        2. Dependencies reference existing steps.
        3. No circular dependencies exist (DAG check).
        """
        # 1. Unique step IDs
        step_ids = [step.step_id for step in self.steps]
        if len(step_ids) != len(set(step_ids)):
            raise ValueError("Duplicate step_id found in ExecutionPlan.")
            
        # 2. Valid depends_on references
        id_set = set(step_ids)
        for step in self.steps:
            for dep in step.depends_on:
                if dep not in id_set:
                    raise ValueError(f"Step '{step.step_id}' depends on unknown step '{dep}'.")
                    
        # 3. No circular dependencies (Kahn's Algorithm)
        adj = {step_id: [] for step_id in step_ids}
        in_degree = {step_id: 0 for step_id in step_ids}
        
        for step in self.steps:
            for dep in step.depends_on:
                adj[dep].append(step.step_id)
                in_degree[step.step_id] += 1
                
        queue = deque([sid for sid, deg in in_degree.items() if deg == 0])
        visited = 0
        
        while queue:
            node = queue.popleft()
            visited += 1
            for neighbor in adj[node]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)
                    
        if visited != len(step_ids):
            raise ValueError("Circular dependency detected in ExecutionPlan. Plan is not a valid DAG.")
            
        return self