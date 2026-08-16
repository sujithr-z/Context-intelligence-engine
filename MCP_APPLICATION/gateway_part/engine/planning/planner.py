"""
engine/planning/planner.py
Main planner orchestrator.

Coordinates: Intent → Discovery Results → Plan Construction.
The Planner is called by the ChiefAgent after discovery is complete.
"""

import logging
from typing import Optional

from schemas.models import (
    EmergencyIntent, DiscoveryResult, ExecutionPlanModel, UrgencyLevel
)
from engine.planning.execution_plan import PlanBuilder

logger = logging.getLogger("hcie.planner")


class Planner:
    """
    Builds and validates an execution plan from intent + discovery data.
    """

    def __init__(self):
        self.builder = PlanBuilder()

    def build_plan(
        self,
        intent: EmergencyIntent,
        discovery: DiscoveryResult,
    ) -> ExecutionPlanModel:
        """
        Build a complete execution plan.

        Args:
            intent:    Parsed emergency intent
            discovery: Aggregated discovery results

        Returns:
            ExecutionPlanModel ready for validation and execution
        """
        logger.info(
            f"Building plan | type={intent.emergency_type.value} "
            f"urgency={intent.urgency.value} goals={[g.value for g in intent.goals]}"
        )

        plan = self.builder.build(intent=intent, discovery=discovery)

        # Adjust task priorities for critical emergencies
        if intent.urgency == UrgencyLevel.CRITICAL:
            for task in plan.tasks:
                # Escalate all HIGH → CRITICAL for critical emergencies
                from schemas.models import TaskPriority
                if task.priority == TaskPriority.HIGH:
                    task.priority = TaskPriority.CRITICAL

        logger.info(
            f"Plan built | plan_id={plan.plan_id} tasks={len(plan.tasks)} "
            f"requires_approval={plan.metadata.get('requires_approval', False)}"
        )
        return plan

    def describe_plan(self, plan: ExecutionPlanModel) -> str:
        """Generate a human-readable one-line plan summary."""
        task_names = [t.name for t in plan.tasks[:5]]
        extra = f" (+{len(plan.tasks)-5} more)" if len(plan.tasks) > 5 else ""
        return f"Plan {plan.plan_id[:8]}: {' → '.join(task_names)}{extra}"
