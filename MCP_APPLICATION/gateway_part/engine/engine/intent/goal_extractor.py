"""
engine/intent/goal_extractor.py
Extracts actionable goals from the classified emergency intent.
Maps emergency type + text signals to a prioritized list of EmergencyGoal.
"""

from typing import Dict, List, Optional
from schemas.models import EmergencyGoal, EmergencyType, UrgencyLevel


# Emergency type → default goals (ordered by priority)
_TYPE_GOAL_MAP: Dict[EmergencyType, List[EmergencyGoal]] = {
    EmergencyType.CARDIAC:     [EmergencyGoal.FIND_HOSPITAL, EmergencyGoal.DISPATCH_AMBULANCE,
                                 EmergencyGoal.NOTIFY_CONTACTS, EmergencyGoal.GET_DOCTOR],
    EmergencyType.STROKE:      [EmergencyGoal.FIND_HOSPITAL, EmergencyGoal.DISPATCH_AMBULANCE,
                                 EmergencyGoal.NOTIFY_CONTACTS, EmergencyGoal.GET_DOCTOR],
    EmergencyType.TRAUMA:      [EmergencyGoal.DISPATCH_AMBULANCE, EmergencyGoal.FIND_HOSPITAL,
                                 EmergencyGoal.NOTIFY_CONTACTS],
    EmergencyType.PEDIATRIC:   [EmergencyGoal.FIND_HOSPITAL, EmergencyGoal.DISPATCH_AMBULANCE,
                                 EmergencyGoal.NOTIFY_CONTACTS, EmergencyGoal.GET_DOCTOR],
    EmergencyType.RESPIRATORY: [EmergencyGoal.DISPATCH_AMBULANCE, EmergencyGoal.FIND_HOSPITAL,
                                 EmergencyGoal.NOTIFY_CONTACTS],
    EmergencyType.POISONING:   [EmergencyGoal.DISPATCH_AMBULANCE, EmergencyGoal.FIND_HOSPITAL,
                                 EmergencyGoal.NOTIFY_CONTACTS],
    EmergencyType.PSYCHIATRIC: [EmergencyGoal.FIND_HOSPITAL, EmergencyGoal.NOTIFY_CONTACTS,
                                 EmergencyGoal.GET_DOCTOR],
    EmergencyType.OBSTETRIC:   [EmergencyGoal.DISPATCH_AMBULANCE, EmergencyGoal.FIND_HOSPITAL,
                                 EmergencyGoal.NOTIFY_CONTACTS],
    EmergencyType.GENERAL:     [EmergencyGoal.FIND_HOSPITAL, EmergencyGoal.DISPATCH_AMBULANCE,
                                 EmergencyGoal.NOTIFY_CONTACTS],
    EmergencyType.UNKNOWN:     [EmergencyGoal.FIND_HOSPITAL],
}

# Additional goal signals from raw text
_GOAL_SIGNALS: Dict[str, EmergencyGoal] = {
    "hospital":      EmergencyGoal.FIND_HOSPITAL,
    "nearest":       EmergencyGoal.FIND_HOSPITAL,
    "ambulance":     EmergencyGoal.DISPATCH_AMBULANCE,
    "call 108":      EmergencyGoal.DISPATCH_AMBULANCE,
    "dispatch":      EmergencyGoal.DISPATCH_AMBULANCE,
    "notify":        EmergencyGoal.NOTIFY_CONTACTS,
    "contact":       EmergencyGoal.NOTIFY_CONTACTS,
    "family":        EmergencyGoal.NOTIFY_CONTACTS,
    "doctor":        EmergencyGoal.GET_DOCTOR,
    "specialist":    EmergencyGoal.GET_DOCTOR,
    "location":      EmergencyGoal.GET_LOCATION,
    "directions":    EmergencyGoal.GET_LOCATION,
    "coordinate":    EmergencyGoal.COORDINATE_CARE,
}


def extract_goals(
    raw_input: str,
    emergency_type: EmergencyType,
    urgency: UrgencyLevel,
    patient_id: Optional[str] = None,
) -> List[EmergencyGoal]:
    """
    Extracts and prioritizes actionable goals.

    Args:
        raw_input:      Raw user text
        emergency_type: Classified emergency type
        urgency:        Classified urgency level
        patient_id:     If provided, adds GET_PATIENT_INFO goal

    Returns:
        Ordered list of EmergencyGoal (highest priority first)
    """
    text = raw_input.lower()

    # Start with type-based defaults
    goals: List[EmergencyGoal] = list(_TYPE_GOAL_MAP.get(emergency_type, _TYPE_GOAL_MAP[EmergencyType.GENERAL]))

    # Add signals from text
    for signal, goal in _GOAL_SIGNALS.items():
        if signal in text and goal not in goals:
            goals.insert(0, goal)  # Signal-detected goals go to front

    # Patient info goal if patient_id is available
    if patient_id and EmergencyGoal.GET_PATIENT_INFO not in goals:
        goals.insert(1, EmergencyGoal.GET_PATIENT_INFO)

    # Critical urgency: always dispatch ambulance first
    if urgency == UrgencyLevel.CRITICAL and EmergencyGoal.DISPATCH_AMBULANCE not in goals:
        goals.insert(0, EmergencyGoal.DISPATCH_AMBULANCE)

    # Deduplicate while preserving order
    seen = set()
    unique_goals = []
    for g in goals:
        if g not in seen:
            seen.add(g)
            unique_goals.append(g)

    return unique_goals
