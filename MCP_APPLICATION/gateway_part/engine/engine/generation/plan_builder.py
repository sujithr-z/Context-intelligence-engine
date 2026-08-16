"""
engine/generation/plan_builder.py
Context-Aware Planning Engine (CAPE) for the HCIE System.

This module transforms a user intent and system context into an optimized 
ExecutionPlan (Directed Acyclic Graph). It is a pure reasoning component 
that performs no execution, routing, or network calls.
"""

import uuid
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, Field
import structlog

logger = structlog.get_logger()

# ==============================================================================
# 1. Core Data Models
# ==============================================================================

class PlanStep(BaseModel):
    """Represents a single action/capability node in the execution DAG."""
    step_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    capability_id: str
    tool_name: str
    
    # DAG & Execution Metadata
    dependencies: List[str] = Field(default_factory=list)  # List of step_ids
    estimated_duration_ms: int = 500
    requires_approval: bool = False
    priority: int = 1  # Higher = more important
    
    metadata: Dict[str, Any] = Field(default_factory=dict)

class ExecutionPlan(BaseModel):
    """The final optimized execution plan (DAG) returned to the dispatcher."""
    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    steps: Dict[str, PlanStep] = Field(default_factory=dict)
    
    # Parallel execution waves (e.g., [[step1, step2], [step3]])
    parallel_groups: List[List[str]] = Field(default_factory=list)
    
    total_estimated_duration_ms: int = 0
    requires_overall_approval: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)

class PlanningContext(BaseModel):
    """The input context provided to the Plan Builder."""
    intent: Dict[str, Any]  # Parsed intent, goals, and parameters
    
    # Injected Contexts (Using Any to avoid strict circular imports in this snippet)
    auth_context: Optional[Any] = None
    session_context: Optional[Any] = None
    
    # Registry Data
    available_capabilities: List[Any] = Field(default_factory=list)
    available_tools: List[Any] = Field(default_factory=list)

# ==============================================================================
# 2. Context-Aware Planning Engine (CAPE)
# ==============================================================================

class PlanBuilder:
    """
    The reasoning core of HCIE. Analyzes intent, resolves dependencies, 
    and constructs an optimized DAG for the dispatcher.
    """
    
    def __init__(self):
        self.logger = structlog.get_logger()

    def build_plan(self, context: PlanningContext) -> ExecutionPlan:
        """Main entry point: Transforms PlanningContext into an ExecutionPlan."""
        self.logger.info("cape_start", intent=context.intent.get("goal", "unknown"))
        start_time = time.time()
        
        # 1. Analyze Intent & Select Candidate Capabilities
        selected_caps = self._analyze_intent(context.intent, context.available_capabilities)
        if not selected_caps:
            self.logger.warning("cape_no_capabilities_selected")
            return ExecutionPlan(metadata={"error": "No matching capabilities found"})

        # 2. Build DAG & Identify Parallel Groups (Topological Sort)
        parallel_groups, step_map = self._build_dag_and_parallel_groups(selected_caps)
        
        # 3. Enrich Steps with Tool Metadata (Approvals, Durations)
        self._enrich_steps(step_map, context.available_tools)
        
        # 4. Estimate Total Cost & Finalize Plan
        total_duration = self._estimate_cost(parallel_groups, step_map)
        requires_approval = any(step.requires_approval for step in step_map.values())
        
        plan = ExecutionPlan(
            steps=step_map,
            parallel_groups=parallel_groups,
            total_estimated_duration_ms=total_duration,
            requires_overall_approval=requires_approval,
            metadata={
                "planning_time_ms": round((time.time() - start_time) * 1000, 2),
                "total_steps": len(step_map),
                "total_waves": len(parallel_groups)
            }
        )
        
        self.logger.info(
            "cape_complete", 
            plan_id=plan.plan_id, 
            waves=len(plan.parallel_groups), 
            requires_approval=plan.requires_overall_approval
        )
        return plan

    # --------------------------------------------------------------------------
    # Internal Planning Algorithms
    # --------------------------------------------------------------------------

    def _analyze_intent(
        self, 
        intent: Dict[str, Any], 
        capabilities: List[Any]
    ) -> List[Any]:
        """
        Selects relevant capabilities based on the intent.
        (In a production system, this could use an LLM or semantic search).
        """
        selected = []
        target_caps = intent.get("target_capabilities", [])
        keywords = intent.get("keywords", [])
        
        for cap in capabilities:
            # Explicit selection
            if cap.capability_id in target_caps:
                selected.append(cap)
            # Keyword / Semantic matching
            elif any(
                kw.lower() in cap.name.lower() or kw.lower() in cap.description.lower() 
                for kw in keywords
            ):
                selected.append(cap)
                
        return selected

    def _build_dag_and_parallel_groups(
        self, 
        capabilities: List[Any]
    ) -> Tuple[List[List[str]], Dict[str, PlanStep]]:
        """
        Resolves dependencies and groups capabilities into parallel execution waves
        using a level-by-level topological sort.
        """
        cap_map = {cap.capability_id: cap for cap in capabilities}
        step_map: Dict[str, PlanStep] = {}
        cap_to_step_id: Dict[str, str] = {}
        
        # 1. Create initial PlanStep nodes
        for cap in capabilities:
            step = PlanStep(
                capability_id=cap.capability_id,
                tool_name=cap.supported_tools[0] if cap.supported_tools else "unknown",
                priority=getattr(cap.priority, "value", 1) if hasattr(cap.priority, "value") else 1
            )
            step_map[step.step_id] = step
            cap_to_step_id[cap.capability_id] = step.step_id

        # 2. Topological Sort to find parallel waves
        resolved_caps: Set[str] = set()
        waves: List[List[str]] = []
        
        max_iter = len(capabilities) + 1
        iter_count = 0
        
        while len(resolved_caps) < len(capabilities) and iter_count < max_iter:
            current_wave_step_ids = []
            
            for cap_id, cap in cap_map.items():
                if cap_id in resolved_caps:
                    continue
                
                # Check if all capability dependencies are resolved
                deps = getattr(cap, "dependencies", [])
                if all(d in resolved_caps for d in deps):
                    step_id = cap_to_step_id[cap_id]
                    current_wave_step_ids.append(step_id)
            
            if not current_wave_step_ids:
                # Circular or missing dependency detected; force remaining into final wave
                remaining = [cap_to_step_id[c] for c in cap_map if c not in resolved_caps]
                if remaining:
                    current_wave_step_ids = remaining
                else:
                    break
                    
            waves.append(current_wave_step_ids)
            resolved_caps.update([cap_id for cap_id, sid in cap_to_step_id.items() if sid in current_wave_step_ids])
            iter_count += 1

        # 3. Map capability dependencies to actual step_ids
        for cap_id, cap in cap_map.items():
            step_id = cap_to_step_id[cap_id]
            step = step_map[step_id]
            step.dependencies = [
                cap_to_step_id[dep_id] 
                for dep_id in getattr(cap, "dependencies", []) 
                if dep_id in cap_to_step_id
            ]
            
        return waves, step_map

    def _enrich_steps(self, step_map: Dict[str, PlanStep], tools: List[Any]):
        """
        Pulls metadata from the ToolRegistry to estimate duration 
        and determine if human approval is required.
        """
        tool_map = {t.name: t for t in tools}
        
        for step in step_map.values():
            tool = tool_map.get(step.tool_name)
            if tool:
                # Estimate duration (e.g., 50% of timeout as a baseline estimate)
                step.estimated_duration_ms = getattr(tool, "timeout_ms", 1000) // 2
                
                # Check if tool requires approval (e.g., EXECUTION classification)
                classification = getattr(tool, "classification", "discovery")
                if classification == "execution" or getattr(tool, "requires_approval", False):
                    step.requires_approval = True

    def _estimate_cost(
        self, 
        waves: List[List[str]], 
        step_map: Dict[str, PlanStep]
    ) -> int:
        """
        Calculates the total estimated duration.
        Steps in the same wave run in parallel, so the wave duration 
        is the MAX of its steps. Total duration is the SUM of all waves.
        """
        total_ms = 0
        for wave in waves:
            wave_max = max(
                (step_map[step_id].estimated_duration_ms for step_id in wave), 
                default=0
            )
            total_ms += wave_max
        return total_ms