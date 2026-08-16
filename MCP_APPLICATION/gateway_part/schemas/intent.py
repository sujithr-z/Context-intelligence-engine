"""
HCIE Intent Schema
Defines the Unified Intent Contract (UIC) - the canonical, validated, and 
structured representation of user intent that serves as the semantic foundation 
for the entire Healthcare Context Intelligence Engine.

Design Principles:
- Single Responsibility: Represent user intent and nothing else.
- Strong Typing: Use enums and typed fields instead of raw strings.
- Validation First: Reject or normalize malformed requests before orchestration.
- Framework Independence: Free of HTTP, database, or MCP implementation details.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


# =============================================================================
# Enumerations
# =============================================================================

class IntentType(str, Enum):
    """Categories of user intent."""
    EMERGENCY_ASSISTANCE = "emergency_assistance"
    RESOURCE_SEARCH = "resource_search"
    GENERAL_INQUIRY = "general_inquiry"
    INFORMATION_REQUEST = "information_request"


class PriorityLevel(str, Enum):
    """Urgency levels for the request."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ResourceType(str, Enum):
    """Types of healthcare resources that can be requested."""
    HOSPITAL = "hospital"
    DOCTOR = "doctor"
    PHARMACY = "pharmacy"
    AMBULANCE = "ambulance"
    CONTACT = "contact"
    MAPS = "maps"


# =============================================================================
# Unified Intent Contract (UIC)
# =============================================================================

class TaskIntent(BaseModel):
    """
    The canonical representation of a user's request.
    All downstream HCIE components consume this exact structure.
    """
    
    # Identity & Classification
    intent_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique identifier for the intent")
    intent_type: IntentType = Field(..., description="The classified category of the request")
    priority: PriorityLevel = Field(..., description="The urgency level of the request")
    description: str = Field(..., min_length=1, description="Normalized, non-empty description of the request")
    
    # Clinical Context
    patient_reference: Optional[str] = Field(default=None, description="Reference ID or name for the patient")
    symptoms: List[str] = Field(default_factory=list, description="Normalized, unique list of extracted symptoms")
    
    # Operational & Spatial Context
    location_text: Optional[str] = Field(default=None, description="Raw text representation of the location")
    location_coordinates: Optional[Dict[str, float]] = Field(default=None, description="Parsed latitude/longitude")
    
    # Orchestration Requirements
    required_resources: List[ResourceType] = Field(default_factory=list, description="Types of resources needed")
    required_capabilities: List[str] = Field(default_factory=list, description="Unique list of required MCP capabilities")
    
    # Quality & Metadata
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score of the intent extraction (0.0 to 1.0)")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Timestamp of intent creation")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional unstructured metadata")

    # =========================================================================
    # Field Validators (Normalization & Deduplication)
    # =========================================================================

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(cls, v: str) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Description must be a non-empty string.")
        return v.strip()

    @field_validator("symptoms", mode="before")
    @classmethod
    def normalize_symptoms(cls, v: Optional[List[str]]) -> List[str]:
        if not v:
            return []
        seen = set()
        normalized = []
        for symptom in v:
            if isinstance(symptom, str):
                s = symptom.strip().lower()
                if s and s not in seen:
                    seen.add(s)
                    normalized.append(s)
        return normalized

    @field_validator("required_capabilities", mode="before")
    @classmethod
    def normalize_capabilities(cls, v: Optional[List[str]]) -> List[str]:
        if not v:
            return []
        seen = set()
        normalized = []
        for cap in v:
            if isinstance(cap, str):
                c = cap.strip().lower()
                if c and c not in seen:
                    seen.add(c)
                    normalized.append(c)
        return normalized

    # =========================================================================
    # Model Validators (Business Consistency)
    # =========================================================================

    @model_validator(mode="after")
    def enforce_emergency_consistency(self) -> "TaskIntent":
        """
        Ensures that emergency intents have an appropriate priority level.
        Auto-corrects LOW/MEDIUM to HIGH if an emergency is detected to prevent 
        critical requests from being deprioritized by upstream extraction errors.
        """
        if self.intent_type == IntentType.EMERGENCY_ASSISTANCE:
            if self.priority in (PriorityLevel.LOW, PriorityLevel.MEDIUM):
                self.priority = PriorityLevel.HIGH
        return self