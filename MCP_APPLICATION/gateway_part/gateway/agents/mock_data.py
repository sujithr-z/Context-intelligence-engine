"""
agents/mock_data.py
Mock, JSON-shaped healthcare data backing the discovery agents.

Per the HCIE blueprint (Section 2, "Explicitly out of scope"): all patient,
hospital, and doctor data here is mock data for demo/dev purposes only. This
is never a source of clinical truth.
"""

from __future__ import annotations
from typing import Any, Dict, List

PATIENTS: Dict[str, Dict[str, Any]] = {
    "john": {
        "patient_id": "P-1001",
        "name": "John",
        "age": 54,
        "blood_group": "O+",
        "allergies": [{"substance": "Penicillin", "severity": "high"}],
        "chronic_conditions": ["heart_disease", "hypertension"],
        "consent_status": {"has_general_consent": True},
    },
    "default": {
        "patient_id": "P-0000",
        "name": "Unknown Patient",
        "age": None,
        "blood_group": "unknown",
        "allergies": [],
        "chronic_conditions": [],
        "consent_status": {"has_general_consent": False},
    },
}

EMERGENCY_CONTACTS: Dict[str, List[Dict[str, Any]]] = {
    "john": [
        {"contact_id": "jane_doe", "name": "Jane Doe", "relationship": "Spouse",
         "phone": "555-0198", "is_primary": True},
    ],
    "default": [
        {"contact_id": "unknown_contact", "name": "Unregistered Contact",
         "relationship": "unknown", "phone": None, "is_primary": True},
    ],
}

HOSPITALS: List[Dict[str, Any]] = [
    {
        "hospital_id": "hospital_a", "name": "Hospital A",
        "departments": ["ICU", "Cardiology"],
        "distance_km": 2.0, "rating": 4.6, "ambulance_available": True,
        "freshness": 0.95,
    },
    {
        "hospital_id": "hospital_b", "name": "Hospital B",
        "departments": ["General Medicine", "Cardiology"],
        "distance_km": 2.8, "rating": 4.1, "ambulance_available": False,
        "freshness": 0.80,
    },
    {
        "hospital_id": "hospital_c", "name": "St. Mary's Medical Center",
        "departments": ["ICU", "Trauma"],
        "distance_km": 4.2, "rating": 4.0, "ambulance_available": True,
        "freshness": 0.70,
    },
]

DOCTORS: Dict[str, List[Dict[str, Any]]] = {
    "hospital_a": [
        {"doctor_id": "dr_nair", "name": "Dr. Nair", "specialty": "Cardiology", "available": True},
        {"doctor_id": "dr_menon", "name": "Dr. Menon", "specialty": "ICU", "available": True},
    ],
    "hospital_b": [
        {"doctor_id": "dr_kumar", "name": "Dr. Kumar", "specialty": "Cardiology", "available": False},
    ],
    "hospital_c": [
        {"doctor_id": "dr_george", "name": "Dr. George", "specialty": "Trauma", "available": True},
    ],
}

# Department relevance for a given symptom cluster — stands in for the real
# embedding-search step (Section 6.4) with a small, explicit lookup.
SYMPTOM_DEPARTMENT_MAP: Dict[str, List[str]] = {
    "chest_pain": ["Cardiology", "ICU"],
    "difficulty_breathing": ["ICU", "Cardiology", "General Medicine"],
    "unconscious": ["ICU", "Trauma"],
    "sweating": ["Cardiology"],
    "bleeding": ["Trauma", "General Medicine"],
    "fracture": ["Trauma"],
    "high_fever": ["General Medicine"],
}
