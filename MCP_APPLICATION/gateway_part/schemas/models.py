"""
schemas/models.py
Core Pydantic models shared across the HCIE engine.

All layers (intent, discovery, planning, retrieval, content, generation, validation)
import from here to maintain a single source of truth.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ==============================================================================
# 1. Emergency Type Taxonomy
# ==============================================================================

class EmergencyType(str, Enum):
    CARDIAC      = "cardiac"
    TRAUMA       = "trauma"
    PEDIATRIC    = "pediatric"
    STROKE       = "stroke"
    RESPIRATORY  = "respiratory"
    POISONING    = "poisoning"
    PSYCHIATRIC  = "psychiatric"
    OBSTETRIC    = "obstetric"
    GENERAL      = "general"
    UNKNOWN      = "unknown"


class UrgencyLevel(str, Enum):
    CRITICAL   = "critical"    # Immediate, life-threatening
    HIGH       = "high"        # Serious, needs quick action
    MEDIUM     = "medium"      # Urgent but stable
    LOW        = "low"         # Non-urgent


# ==============================================================================
# 2. Intent Models
# ==============================================================================

class EmergencyGoal(str, Enum):
    FIND_HOSPITAL      = "find_hospital"
    DISPATCH_AMBULANCE = "dispatch_ambulance"
    NOTIFY_CONTACTS    = "notify_contacts"
    GET_PATIENT_INFO   = "get_patient_info"
    GET_DOCTOR         = "get_doctor"
    GET_LOCATION       = "get_location"
    COORDINATE_CARE    = "coordinate_care"


class EmergencyIntent(BaseModel):
    """Structured intent extracted from user input."""
    session_id:     str            = Field(default_factory=lambda: str(uuid.uuid4()))
    raw_input:      str            = ""
    emergency_type: EmergencyType  = EmergencyType.UNKNOWN
    urgency:        UrgencyLevel   = UrgencyLevel.MEDIUM
    goals:          List[EmergencyGoal] = Field(default_factory=list)
    patient_id:     Optional[str]  = None
    location:       Optional[Dict[str, float]] = None   # {"lat": ..., "lon": ...}
    symptoms:       List[str]      = Field(default_factory=list)
    metadata:       Dict[str, Any] = Field(default_factory=dict)
    created_at:     datetime       = Field(default_factory=lambda: datetime.now(timezone.utc))


# ==============================================================================
# 3. Patient Context Model
# ==============================================================================

class Allergy(BaseModel):
    substance: str
    severity:  str = "unknown"
    reaction:  str = "unknown"


class Medication(BaseModel):
    name:   str
    dosage: str
    active: bool = True


class EmergencyContact(BaseModel):
    name:         str
    relationship: str
    phone:        str
    is_primary:   bool = False


class ConsentStatus(BaseModel):
    has_general_consent:      bool = False
    emergency_override_active: bool = False
    override_reason:          Optional[str] = None
    last_verified:            Optional[str] = None


class PatientContext(BaseModel):
    patient_id:               str
    name:                     Optional[str] = None
    age:                      Optional[int] = None
    blood_group:              Optional[str] = None
    allergies:                List[Allergy]         = Field(default_factory=list)
    active_medications:       List[Medication]      = Field(default_factory=list)
    chronic_conditions:       List[str]             = Field(default_factory=list)
    emergency_contacts:       List[EmergencyContact] = Field(default_factory=list)
    consent_status:           Optional[ConsentStatus] = None
    risk_flags:               List[str]             = Field(default_factory=list)
    context_intelligence_score: float = 0.0


# ==============================================================================
# 4. Hospital / Doctor Models
# ==============================================================================

class Department(BaseModel):
    name:         str
    is_emergency: bool        = False
    specialties:  List[str]   = Field(default_factory=list)


class HospitalContext(BaseModel):
    hospital_id:          str
    name:                 str
    latitude:             float
    longitude:            float
    distance_km:          float           = 0.0
    departments:          List[Department] = Field(default_factory=list)
    trauma_level:         str             = "None"
    icu_available:        bool            = False
    emergency_capacity:   str             = "moderate"   # high / moderate / low / full
    phone:                str             = "N/A"
    capabilities:         List[str]       = Field(default_factory=list)
    estimated_wait_min:   int             = 30
    ranking_score:        float           = 0.0
    context_intelligence_score: float     = 0.0
    last_updated:         Optional[str]   = None


class DoctorContext(BaseModel):
    doctor_id:    str
    name:         str
    specialty:    str
    hospital_id:  Optional[str] = None
    available:    bool          = True
    phone:        Optional[str] = None
    ranking_score: float        = 0.0


# ==============================================================================
# 5. Location / Maps Model
# ==============================================================================

class LocationContext(BaseModel):
    latitude:      float
    longitude:     float
    address:       Optional[str] = None
    city:          Optional[str] = None
    distance_km:   Optional[float] = None
    eta_minutes:   Optional[int]   = None


# ==============================================================================
# 6. Discovery Result (aggregated output of all discovery agents)
# ==============================================================================

class DiscoveryResult(BaseModel):
    session_id:    str
    intent:        Optional[EmergencyIntent]   = None
    patient:       Optional[PatientContext]    = None
    hospitals:     List[HospitalContext]       = Field(default_factory=list)
    doctors:       List[DoctorContext]         = Field(default_factory=list)
    location:      Optional[LocationContext]   = None
    contacts:      List[EmergencyContact]      = Field(default_factory=list)
    errors:        Dict[str, str]              = Field(default_factory=dict)
    metadata:      Dict[str, Any]              = Field(default_factory=dict)


# ==============================================================================
# 7. Planning Models
# ==============================================================================

class TaskStatus(str, Enum):
    PENDING    = "pending"
    RUNNING    = "running"
    COMPLETED  = "completed"
    FAILED     = "failed"
    SKIPPED    = "skipped"


class TaskPriority(str, Enum):
    CRITICAL   = "critical"
    HIGH       = "high"
    MEDIUM     = "medium"
    LOW        = "low"


class PlanTask(BaseModel):
    task_id:      str = Field(default_factory=lambda: str(uuid.uuid4()))
    name:         str
    description:  str = ""
    tool:         str  # MCP tool name to call
    params:       Dict[str, Any] = Field(default_factory=dict)
    priority:     TaskPriority   = TaskPriority.MEDIUM
    status:       TaskStatus     = TaskStatus.PENDING
    depends_on:   List[str]      = Field(default_factory=list)  # task_ids
    result:       Optional[Any]  = None
    error:        Optional[str]  = None
    requires_approval: bool      = False


class ExecutionPlanModel(BaseModel):
    plan_id:      str            = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id:   str
    intent:       Optional[EmergencyIntent] = None
    tasks:        List[PlanTask] = Field(default_factory=list)
    created_at:   datetime       = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata:     Dict[str, Any] = Field(default_factory=dict)

    @property
    def pending_tasks(self) -> List[PlanTask]:
        return [t for t in self.tasks if t.status == TaskStatus.PENDING]

    @property
    def critical_tasks(self) -> List[PlanTask]:
        return [t for t in self.tasks if t.priority == TaskPriority.CRITICAL]


# ==============================================================================
# 8. Compact Context (token-efficient for LLM prompts)
# ==============================================================================

class CompactContext(BaseModel):
    """
    Token-efficient, flat representation of the full context.
    Passed to generation layer to avoid sending entire graph to LLM.
    Addresses the token-limit issue on cloud.
    """
    session_id:        str
    emergency_type:    str
    urgency:           str
    patient_summary:   Optional[str] = None   # "45M, O+, allergy:Penicillin, HTN"
    top_hospital:      Optional[str] = None   # "City General 2.1km L2 ICU:yes"
    top_hospitals_raw: List[Dict]    = Field(default_factory=list)
    top_doctor:        Optional[str] = None
    primary_contact:   Optional[str] = None
    plan_steps:        List[str]     = Field(default_factory=list)  # ["Call 555-0100", "Alert Jane Doe"]
    safety_flags:      List[str]     = Field(default_factory=list)
    explanation:       Optional[str] = None
    context_intelligence_score: float = 0.0


# ==============================================================================
# 9. Final Engine Response
# ==============================================================================

class EngineResponse(BaseModel):
    session_id:     str
    success:        bool
    emergency_type: str
    urgency:        str
    plan_id:        Optional[str]          = None
    compact_context: Optional[CompactContext] = None
    execution_trace: List[Dict[str, Any]]  = Field(default_factory=list)
    errors:         List[str]              = Field(default_factory=list)
    metadata:       Dict[str, Any]         = Field(default_factory=dict)
    created_at:     str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
