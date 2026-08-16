"""
engine/generation/plan_optimizer.py
Adaptive Context-Aware Plan Optimizer (ACPO) for the HCIE System.

This module takes an initial execution plan produced by the Plan Builder and 
optimizes it for latency, cost, and resource efficiency without changing the 
intended outcome. It leverages runtime context such as tool metadata, provider 
health, cache state, and session constraints.
"""

import time
import uuid
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Set, Protocol
from pydantic import BaseModel, Field
import structlog

logger = structlog.get_logger()

# ==============================================================================
# 1. Core Data Models
# ==============================================================================

class PlanStep(BaseModel):
    """Represents a single step in the execution plan."""
    step_id: str
    capability_id: str
    tool_name: str
    dependencies: List[str] = Field(default_factory=list)
    estimated_duration_ms: int = 0
    estimated_cost: float = 0.0
    requires_approval: bool = False
    is_cached: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)

class OptimizedPlan(BaseModel):
    """The optimized execution plan, wrapping the original with improvements."""
    plan_id: str
    original_plan_id: str
    
    steps: Dict[str, PlanStep]
    parallel_groups: List[List[str]]
    
    original_estimated_duration_ms: int
    optimized_estimated_duration_ms: int
    estimated_total_cost: float
    critical_path: List[str]
    optimization_score: float
    
    applied_strategies: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

# ==============================================================================
# 2. Optimization Strategies (Strategy Pattern)
# ==============================================================================

class OptimizationStrategy(ABC):
    """Base class for pluggable optimization strategies."""
    @abstractmethod
    def apply(self, plan: OptimizedPlan, context: Dict[str, Any]) -> OptimizedPlan:
        pass

class ParallelizationStrategy(OptimizationStrategy):
    """Identifies independent steps and groups them for concurrent execution."""
    def apply(self, plan: OptimizedPlan, context: Dict[str, Any]) -> OptimizedPlan:
        # Group steps by their dependency depth
        resolved: Set[str] = set()
        groups = []
        
        while len(resolved) < len(plan.steps):
            current_group = []
            for step_id, step in plan.steps.items():
                if step_id in resolved:
                    continue
                # If all dependencies are resolved, this step can run in parallel
                if all(dep in resolved for dep in step.dependencies):
                    current_group.append(step_id)
            
            if not current_group:
                # Fallback to prevent infinite loop in case of circular dependencies
                current_group = [s for s in plan.steps if s not in resolved]
                
            groups.append(current_group)
            resolved.update(current_group)
            
        plan.parallel_groups = groups
        plan.applied_strategies.append("parallelization")
        return plan

class RedundancyEliminationStrategy(OptimizationStrategy):
    """Removes duplicate steps with identical capabilities and tools."""
    def apply(self, plan: OptimizedPlan, context: Dict[str, Any]) -> OptimizedPlan:
        seen_tools = {}
        steps_to_remove = []
        
        for step_id, step in plan.steps.items():
            # Create a signature for the step (capability + tool)
            signature = f"{step.capability_id}:{step.tool_name}"
            if signature in seen_tools:
                steps_to_remove.append(step_id)
                # Update dependencies of other steps to point to the original
                original_id = seen_tools[signature]
                for other_id, other_step in plan.steps.items():
                    if step_id in other_step.dependencies:
                        other_step.dependencies.remove(step_id)
                        if original_id not in other_step.dependencies:
                            other_step.dependencies.append(original_id)
            else:
                seen_tools[signature] = step_id
                
        for step_id in steps_to_remove:
            del plan.steps[step_id]
            
        if steps_to_remove:
            plan.applied_strategies.append("redundancy_elimination")
        return plan

class CacheAwarenessStrategy(OptimizationStrategy):
    """Checks cache state and bypasses execution for cached results."""
    def apply(self, plan: OptimizedPlan, context: Dict[str, Any]) -> OptimizedPlan:
        cache_manager = context.get("cache_manager")
        if not cache_manager:
            return plan
            
        for step_id, step in plan.steps.items():
            if step.is_cacheable and step.cache_key:
                # In a real async environment, this would be an async check
                # For the optimizer, we assume synchronous metadata check or pre-fetched state
                if cache_manager.has_key(step.cache_key): 
                    step.is_cached = True
                    step.estimated_duration_ms = 0  # Cache hit is near-instant
                    step.estimated_cost = 0.0
                    
        plan.applied_strategies.append("cache_awareness")
        return plan

# ==============================================================================
# 3. Plan Optimizer (ACPO)
# ==============================================================================

class PlanOptimizer:
    """
    Adaptive Context-Aware Plan Optimizer.
    Takes an initial plan and applies a pipeline of optimization strategies.
    """
    def __init__(self):
        self.strategies: List[OptimizationStrategy] = [
            RedundancyEliminationStrategy(),
            CacheAwarenessStrategy(),
            ParallelizationStrategy()
        ]

    def optimize(self, initial_plan: OptimizedPlan, context: Dict[str, Any]) -> OptimizedPlan:
        """Main entry point for the optimization pipeline."""
        start_time = time.time()
        logger.info("optimizer_start", plan_id=initial_plan.plan_id)
        
        original_duration = initial_plan.original_estimated_duration_ms
        
        # Apply strategies sequentially
        for strategy in self.strategies:
            initial_plan = strategy.apply(initial_plan, context)
            
        # Post-optimization metrics calculation
        initial_plan.optimized_estimated_duration_ms = self._calculate_parallel_duration(initial_plan)
        initial_plan.estimated_total_cost = self._calculate_total_cost(initial_plan)
        initial_plan.critical_path = self._find_critical_path(initial_plan)
        initial_plan.optimization_score = self._calculate_score(original_duration, initial_plan.optimized_estimated_duration_ms)
        
        # Validate correctness
        if not self._validate_plan(initial_plan):
            logger.error("optimizer_validation_failed", plan_id=initial_plan.plan_id)
            raise ValueError("Optimization resulted in an invalid plan.")
            
        optimization_time = (time.time() - start_time) * 1000
        logger.info(
            "optimizer_complete", 
            plan_id=initial_plan.plan_id,
            original_ms=original_duration,
            optimized_ms=initial_plan.optimized_estimated_duration_ms,
            score=initial_plan.optimization_score,
            strategies=initial_plan.applied_strategies,
            optimization_time_ms=round(optimization_time, 2)
        )
        
        return initial_plan

    def _calculate_parallel_duration(self, plan: OptimizedPlan) -> int:
        """Calculates total duration based on parallel groups (sum of max duration per group)."""
        total_ms = 0
        for group in plan.parallel_groups:
            group_max = max((plan.steps[sid].estimated_duration_ms for sid in group), default=0)
            total_ms += group_max
        return total_ms

    def _calculate_total_cost(self, plan: OptimizedPlan) -> float:
        """Sums the estimated cost of all non-cached steps."""
        return sum(step.estimated_cost for step in plan.steps.values() if not step.is_cached)

    def _find_critical_path(self, plan: OptimizedPlan) -> List[str]:
        """Finds the longest path through the DAG (Critical Path)."""
        # Simplified critical path: find the step with the maximum cumulative duration
        # In a full implementation, this would use dynamic programming on the DAG
        longest_path = []
        max_duration = 0
        
        for step_id, step in plan.steps.items():
            if step.estimated_duration_ms > max_duration:
                max_duration = step.estimated_duration_ms
                longest_path = [step_id]
                
        return longest_path

    def _calculate_score(self, original_ms: int, optimized_ms: int) -> float:
        """Calculates optimization efficiency score (0.0 to 1.0)."""
        if original_ms == 0:
            return 1.0
        improvement = (original_ms - optimized_ms) / original_ms
        return max(0.0, min(1.0, improvement))

    def _validate_plan(self, plan: OptimizedPlan) -> bool:
        """Ensures the optimized plan preserves correctness and dependencies."""
        # 1. Check that all original capabilities are still present
        # (Assuming initial_plan had a list of required capabilities in metadata)
        required_caps = plan.metadata.get("required_capabilities", [])
        present_caps = {step.capability_id for step in plan.steps.values()}
        if not all(cap in present_caps for cap in required_caps):
            return False
            
        # 2. Check that approval flags are preserved
        if plan.metadata.get("requires_overall_approval", False):
            if not any(step.requires_approval for step in plan.steps.values()):
                return False
                
        # 3. Check for orphaned dependencies
        step_ids = set(plan.steps.keys())
        for step in plan.steps.values():
            if not all(dep in step_ids for dep in step.dependencies):
                return False
                
        return True