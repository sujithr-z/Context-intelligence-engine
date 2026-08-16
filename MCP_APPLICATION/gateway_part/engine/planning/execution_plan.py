"""
engine/planning/execution_plan.py
PlanBuilder: constructs a concrete ExecutionPlan from intent + discovery results.

Maps EmergencyGoals → PlanTasks → DAG execution order.
"""

import uuid
from typing import Dict, List, Optional

from schemas.models import (
    EmergencyIntent, DiscoveryResult, ExecutionPlanModel,
    PlanTask, TaskPriority, TaskStatus, EmergencyGoal, UrgencyLevel,
)
from engine.planning.task_graph import TaskGraph


# Goal → Task template factory
def _make_task(
    name: str,
    tool: str,
    params: Dict,
    priority: TaskPriority = TaskPriority.MEDIUM,
    depends_on: Optional[List[str]] = None,
    requires_approval: bool = False,
) -> PlanTask:
    return PlanTask(
        task_id=str(uuid.uuid4()),
        name=name,
        tool=tool,
        params=params,
        priority=priority,
        depends_on=depends_on or [],
        requires_approval=requires_approval,
    )


class PlanBuilder:
    """
    Builds an execution plan from intent + discovery data.
    Each EmergencyGoal is translated to one or more PlanTasks.
    The TaskGraph ensures correct dependency ordering.
    """

    def build(
        self,
        intent: EmergencyIntent,
        discovery: DiscoveryResult,
    ) -> ExecutionPlanModel:
        """
        Build an ExecutionPlanModel from intent + discovery results.

        Returns:
            ExecutionPlanModel with tasks ordered by dependency + priority
        """
        tasks: List[PlanTask] = []
        graph = TaskGraph()
        patient_task_id = None
        hospital_task_id = None

        urgency = intent.urgency
        is_critical = urgency == UrgencyLevel.CRITICAL

        for goal in intent.goals:
            if goal == EmergencyGoal.GET_PATIENT_INFO and intent.patient_id:
                t = _make_task(
                    name="Fetch Patient Context",
                    tool="get_patient_summary",
                    params={"patient_id": intent.patient_id, "is_emergency": True},
                    priority=TaskPriority.CRITICAL,
                )
                tasks.append(t)
                patient_task_id = t.task_id

            elif goal == EmergencyGoal.FIND_HOSPITAL:
                loc = intent.location or {}
                top_hospital = discovery.hospitals[0] if discovery.hospitals else None
                t = _make_task(
                    name="Find Best Hospital",
                    tool="search_hospitals",
                    params={
                        "location_lat": loc.get("lat", 10.015),
                        "location_lon": loc.get("lon", 76.340),
                        "required_capability": intent.emergency_type.value,
                        "is_emergency": is_critical,
                    },
                    priority=TaskPriority.CRITICAL if is_critical else TaskPriority.HIGH,
                    depends_on=[patient_task_id] if patient_task_id else [],
                )
                tasks.append(t)
                hospital_task_id = t.task_id

            elif goal == EmergencyGoal.DISPATCH_AMBULANCE:
                phone = "108"  # Default ambulance number
                if discovery.hospitals:
                    phone = discovery.hospitals[0].phone
                t = _make_task(
                    name="Dispatch Ambulance",
                    tool="dispatch_ambulance",
                    params={"phone": phone, "location": intent.location},
                    priority=TaskPriority.CRITICAL,
                    depends_on=[hospital_task_id] if hospital_task_id else [],
                    requires_approval=True,
                )
                tasks.append(t)

            elif goal == EmergencyGoal.NOTIFY_CONTACTS:
                contacts = discovery.contacts
                primary = next((c for c in contacts if c.is_primary), None)
                t = _make_task(
                    name="Notify Emergency Contacts",
                    tool="notify_contacts",
                    params={
                        "patient_id": intent.patient_id,
                        "primary_contact_phone": primary.phone if primary else None,
                    },
                    priority=TaskPriority.HIGH,
                    depends_on=[patient_task_id] if patient_task_id else [],
                )
                tasks.append(t)

            elif goal == EmergencyGoal.GET_DOCTOR:
                t = _make_task(
                    name="Find Specialist Doctor",
                    tool="find_doctor",
                    params={
                        "emergency_type": intent.emergency_type.value,
                        "hospital_id": discovery.hospitals[0].hospital_id if discovery.hospitals else None,
                    },
                    priority=TaskPriority.HIGH,
                    depends_on=[hospital_task_id] if hospital_task_id else [],
                )
                tasks.append(t)

            elif goal == EmergencyGoal.GET_LOCATION:
                t = _make_task(
                    name="Resolve Location",
                    tool="get_location",
                    params={"location": intent.location},
                    priority=TaskPriority.MEDIUM,
                )
                tasks.append(t)

            elif goal == EmergencyGoal.COORDINATE_CARE:
                t = _make_task(
                    name="Coordinate Care",
                    tool="coordinate_care",
                    params={
                        "patient_id": intent.patient_id,
                        "hospital_id": discovery.hospitals[0].hospital_id if discovery.hospitals else None,
                        "emergency_type": intent.emergency_type.value,
                    },
                    priority=TaskPriority.MEDIUM,
                    depends_on=[hospital_task_id] if hospital_task_id else [],
                )
                tasks.append(t)

        # Build graph and get ordered tasks
        for task in tasks:
            graph.add_task(task)
        for task in tasks:
            for dep_id in task.depends_on:
                graph.add_dependency(dep_id, task.task_id)

        try:
            ordered_tasks = graph.get_execution_order()
        except Exception:
            # Fall back to original order if cycle detected
            ordered_tasks = tasks

        return ExecutionPlanModel(
            session_id=intent.session_id,
            intent=intent,
            tasks=ordered_tasks,
            metadata={
                "goal_count": len(intent.goals),
                "task_count": len(ordered_tasks),
                "requires_approval": any(t.requires_approval for t in ordered_tasks),
            },
        )
