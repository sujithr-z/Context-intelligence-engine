"""
engine/validation/explanation_generator.py
Builds concise, user-facing explanations for emergency intents.
"""

from typing import List, Optional

from schemas.models import EmergencyGoal, EmergencyType, UrgencyLevel


def _goal_label(goal: EmergencyGoal) -> str:
    labels = {
        EmergencyGoal.FIND_HOSPITAL: "find the nearest hospital",
        EmergencyGoal.DISPATCH_AMBULANCE: "dispatch an ambulance",
        EmergencyGoal.NOTIFY_CONTACTS: "notify emergency contacts",
        EmergencyGoal.GET_PATIENT_INFO: "retrieve patient information",
        EmergencyGoal.GET_DOCTOR: "contact a specialist",
        EmergencyGoal.GET_LOCATION: "share location details",
        EmergencyGoal.COORDINATE_CARE: "coordinate care",
    }
    return labels.get(goal, goal.value.replace("_", " "))


def generate_explanation(
    raw_input: str,
    emergency_type: EmergencyType,
    urgency: UrgencyLevel,
    goals: Optional[List[EmergencyGoal]] = None,
    patient_id: Optional[str] = None,
) -> str:
    """Create a short explanation suitable for logs, UI, or downstream orchestration."""
    normalized_type = (emergency_type or EmergencyType.UNKNOWN).value
    normalized_urgency = (urgency or UrgencyLevel.MEDIUM).value
    summary = (
        f"Detected a {normalized_type} emergency with {normalized_urgency} urgency."
    )

    if raw_input:
        preview = " ".join(raw_input.split())[:120]
        summary += f" Input: {preview}"

    if patient_id:
        summary += f" Patient identifier: {patient_id}."

    if goals:
        actions = ", ".join(_goal_label(goal) for goal in goals[:4])
        summary += f" Suggested next actions: {actions}."
    else:
        summary += " Suggested next actions: contact emergency services."

    return summary.strip()
