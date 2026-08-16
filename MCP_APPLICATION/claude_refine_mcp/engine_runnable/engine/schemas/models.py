"""
schemas/models.py
Core data models shared across the HCIE engine.

This module was reconstructed to satisfy the imports used throughout
`engine/*` (it was referenced everywhere but missing from the original
upload). Field names and enum values were inferred directly from how
each model is constructed and consumed in the engine modules.
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ==============================================================================
# Enums
# ==============================================================================

class EmergencyType(str, Enum):
    CARDIAC = "cardiac"
    STROKE = "stroke"
    TRAUMA = "trauma"
    PEDIATRIC = "pediatric"
    RESPIRATORY = "respiratory"
    POISONING = "poisoning"
    PSYCHIATRIC = "psychiatric"
    OBSTETRIC = "obstetric"
    GENERAL = "general"
    UNKNOWN = "unknown"


class UrgencyLevel(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class EmergencyGoal(str, Enum):
    FIND_HOSPITAL = "find_hospital"
    DISPATCH_AMBULANCE = "dispatch_ambulance"
    NOTIFY_CONTACTS = "notify_contacts"
    GET_DOCTOR = "get_doctor"
    GET_LOCATION = "get_location"
    COORDINATE_CARE = "coordinate_care"
    GET_PATIENT_INFO = "get_patient_info"


class TaskPriority(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


# ==============================================================================
# Intent
# ==============================================================================

class EmergencyIntent(BaseModel):
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    raw_input: str
    emergency_type: EmergencyType = EmergencyType.UNKNOWN
    urgency: UrgencyLevel = UrgencyLevel.MEDIUM
    goals: List[EmergencyGoal] = Field(default_factory=list)
    patient_id: Optional[str] = None
    location: Optional[Dict[str, float]] = None
    symptoms: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ==============================================================================
# Discovery / context models
# ==============================================================================

class Department(BaseModel):
    name: str
    is_emergency: bool = False
    specialties: List[str] = Field(default_factory=list)


class HospitalContext(BaseModel):
    hospital_id: str
    name: str
    latitude: float
    longitude: float
    distance_km: Optional[float] = None
    departments: List[Department] = Field(default_factory=list)
    trauma_level: str = "None"
    icu_available: bool = False
    emergency_capacity: str = "moderate"
    phone: str = "N/A"
    capabilities: List[str] = Field(default_factory=list)
    estimated_wait_min: int = 30
    ranking_score: float = 0.0


class DoctorContext(BaseModel):
    doctor_id: str
    name: str
    specialty: str
    hospital_id: Optional[str] = None
    available: bool = True
    phone: Optional[str] = None
    ranking_score: float = 0.0


class LocationContext(BaseModel):
    latitude: float
    longitude: float
    address: Optional[str] = None
    city: Optional[str] = None
    distance_km: Optional[float] = None
    eta_minutes: Optional[int] = None


class EmergencyContact(BaseModel):
    name: str
    relationship: str
    phone: str
    is_primary: bool = False


class Allergy(BaseModel):
    substance: str
    severity: str = "unknown"
    reaction: str = "unknown"


class Medication(BaseModel):
    name: str
    dosage: str = ""
    active: bool = True


class ConsentStatus(BaseModel):
    has_general_consent: bool = False
    emergency_override_active: bool = False
    override_reason: Optional[str] = None


class PatientContext(BaseModel):
    patient_id: str
    name: Optional[str] = None
    age: Optional[int] = None
    blood_group: Optional[str] = None
    allergies: List[Allergy] = Field(default_factory=list)
    active_medications: List[Medication] = Field(default_factory=list)
    chronic_conditions: List[str] = Field(default_factory=list)
    emergency_contacts: List[EmergencyContact] = Field(default_factory=list)
    consent_status: ConsentStatus = Field(default_factory=ConsentStatus)
    risk_flags: List[str] = Field(default_factory=list)


class DiscoveryResult(BaseModel):
    """Aggregated output of all discovery agents for a single session."""
    session_id: Optional[str] = None
    hospitals: List[HospitalContext] = Field(default_factory=list)
    doctors: List[DoctorContext] = Field(default_factory=list)
    contacts: List[EmergencyContact] = Field(default_factory=list)
    patient: Optional[PatientContext] = None
    location: Optional[LocationContext] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ==============================================================================
# Planning
# ==============================================================================

class PlanTask(BaseModel):
    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    tool: str
    params: Dict[str, Any] = Field(default_factory=dict)
    priority: TaskPriority = TaskPriority.MEDIUM
    depends_on: List[str] = Field(default_factory=list)
    requires_approval: bool = False
    status: TaskStatus = TaskStatus.PENDING


class ExecutionPlanModel(BaseModel):
    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    intent: Optional[EmergencyIntent] = None
    tasks: List[PlanTask] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = Field(default_factory=dict)
