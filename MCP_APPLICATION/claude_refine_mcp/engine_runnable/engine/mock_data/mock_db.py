"""
mock_data/mock_db.py
In-memory mock database used by the discovery agents when MOCK_MODE is
active (no network/EHR calls). Data is scoped around Kochi, Kerala to
match the coordinates already hard-coded in
engine/discovery/maps_discovery_agent.py.
"""

from typing import Dict, List, Optional

# ==============================================================================
# Local emergency numbers (India)
# ==============================================================================

LOCAL_EMERGENCY_NUMBERS: Dict[str, str] = {
    "ambulance": "108",
    "police": "100",
    "fire": "101",
    "national_emergency": "112",
    "women_helpline": "1091",
}

# ==============================================================================
# Hospitals
# ==============================================================================

_HOSPITALS: List[dict] = [
    {
        "hospital_id": "H-001",
        "name": "Amrita Institute of Medical Sciences",
        "latitude": 10.0447,
        "longitude": 76.2911,
        "departments": [
            {"name": "Emergency", "is_emergency": True, "specialties": ["trauma", "cardiology"]},
            {"name": "Cardiology", "is_emergency": False, "specialties": ["cardiology"]},
            {"name": "Neurology", "is_emergency": False, "specialties": ["stroke", "neurosurgery"]},
        ],
        "trauma_level": "Level 1",
        "icu_available": True,
        "emergency_capacity": "high",
        "phone": "+91-484-2801234",
        "capabilities": ["cardiac_cath", "cardiac_surgery", "stroke_center", "neurosurgery", "trauma", "icu"],
        "estimated_wait_min": 10,
    },
    {
        "hospital_id": "H-002",
        "name": "Lakeshore Hospital",
        "latitude": 9.9743,
        "longitude": 76.3221,
        "departments": [
            {"name": "Emergency", "is_emergency": True, "specialties": ["general_medicine"]},
            {"name": "Gastroenterology", "is_emergency": False, "specialties": ["gastroenterology"]},
        ],
        "trauma_level": "Level 2",
        "icu_available": True,
        "emergency_capacity": "moderate",
        "phone": "+91-484-2701032",
        "capabilities": ["general_medicine", "icu", "general_surgery", "emergency"],
        "estimated_wait_min": 20,
    },
    {
        "hospital_id": "H-003",
        "name": "Rajagiri Hospital",
        "latitude": 10.0180,
        "longitude": 76.3477,
        "departments": [
            {"name": "Accident & Emergency", "is_emergency": True, "specialties": ["trauma"]},
            {"name": "Pediatrics", "is_emergency": False, "specialties": ["pediatric_emergency", "neonatology"]},
            {"name": "Obstetrics", "is_emergency": False, "specialties": ["obstetrics"]},
        ],
        "trauma_level": "Level 2",
        "icu_available": True,
        "emergency_capacity": "high",
        "phone": "+91-484-2911950",
        "capabilities": ["trauma", "general_surgery", "pediatric_emergency", "neonatology", "obstetrics", "icu"],
        "estimated_wait_min": 15,
    },
    {
        "hospital_id": "H-004",
        "name": "Aster Medcity",
        "latitude": 10.0086,
        "longitude": 76.3081,
        "departments": [
            {"name": "Emergency", "is_emergency": True, "specialties": ["cardiology", "neurology"]},
            {"name": "Psychiatry", "is_emergency": False, "specialties": ["psychiatry"]},
        ],
        "trauma_level": "Level 1",
        "icu_available": True,
        "emergency_capacity": "high",
        "phone": "+91-484-6699999",
        "capabilities": [
            "cardiac_cath", "cardiac_surgery", "stroke_center", "neurosurgery",
            "psychiatry", "general_medicine", "icu", "emergency",
        ],
        "estimated_wait_min": 12,
    },
    {
        "hospital_id": "H-005",
        "name": "General Hospital Ernakulam",
        "latitude": 9.9847,
        "longitude": 76.2842,
        "departments": [
            {"name": "Emergency", "is_emergency": True, "specialties": ["general_medicine"]},
        ],
        "trauma_level": "Level 3",
        "icu_available": False,
        "emergency_capacity": "low",
        "phone": "+91-484-2360002",
        "capabilities": ["general_medicine", "emergency"],
        "estimated_wait_min": 45,
    },
]

# Emergency type -> hospital capability tags required
_CAPABILITY_MAP: Dict[str, List[str]] = {
    "cardiac": ["cardiac_cath", "cardiac_surgery"],
    "stroke": ["stroke_center", "neurosurgery"],
    "trauma": ["trauma", "general_surgery"],
    "pediatric": ["pediatric_emergency", "neonatology"],
    "respiratory": ["icu", "emergency"],
    "poisoning": ["general_medicine", "icu"],
    "psychiatric": ["psychiatry", "general_medicine"],
    "obstetric": ["obstetrics", "neonatology"],
    "general": ["emergency", "general_medicine"],
    "unknown": ["emergency", "general_medicine"],
}


def get_all_hospitals() -> List[dict]:
    """Returns the full mock hospital roster."""
    return _HOSPITALS


def get_capabilities_for_emergency(emergency_type: str) -> List[str]:
    """Returns required hospital capabilities for a given emergency type string."""
    return _CAPABILITY_MAP.get(emergency_type, _CAPABILITY_MAP["general"])


# ==============================================================================
# Doctors
# ==============================================================================

_DOCTORS: List[dict] = [
    {"doctor_id": "D-001", "name": "Dr. Anitha Menon", "specialty": "Cardiology", "hospital_id": "H-001", "available": True, "phone": "+91-9846000001"},
    {"doctor_id": "D-002", "name": "Dr. Suresh Nair", "specialty": "Neurology (Stroke)", "hospital_id": "H-001", "available": True, "phone": "+91-9846000002"},
    {"doctor_id": "D-003", "name": "Dr. Priya Varma", "specialty": "Trauma Surgery", "hospital_id": "H-003", "available": True, "phone": "+91-9846000003"},
    {"doctor_id": "D-004", "name": "Dr. Rahul Krishnan", "specialty": "Pediatric Emergency", "hospital_id": "H-003", "available": True, "phone": "+91-9846000004"},
    {"doctor_id": "D-005", "name": "Dr. Fathima Beevi", "specialty": "Psychiatry", "hospital_id": "H-004", "available": False, "phone": "+91-9846000005"},
    {"doctor_id": "D-006", "name": "Dr. George Mathew", "specialty": "General Medicine", "hospital_id": "H-002", "available": True, "phone": "+91-9846000006"},
    {"doctor_id": "D-007", "name": "Dr. Lakshmi Pillai", "specialty": "Obstetrics & Gynaecology", "hospital_id": "H-003", "available": True, "phone": "+91-9846000007"},
    {"doctor_id": "D-008", "name": "Dr. Vineeth Thomas", "specialty": "Cardiology", "hospital_id": "H-004", "available": True, "phone": "+91-9846000008"},
    {"doctor_id": "D-009", "name": "Dr. Nisha Joseph", "specialty": "Neurology (Stroke)", "hospital_id": "H-004", "available": True, "phone": "+91-9846000009"},
]

# Emergency type -> ordered list of desired specialty keywords (best match first)
_SPECIALTY_MAP: Dict[str, List[str]] = {
    "cardiac": ["Cardiology"],
    "stroke": ["Neurology", "Stroke"],
    "trauma": ["Trauma Surgery", "General Surgery"],
    "pediatric": ["Pediatric"],
    "respiratory": ["General Medicine", "Pulmonology"],
    "poisoning": ["General Medicine", "Toxicology"],
    "psychiatric": ["Psychiatry"],
    "obstetric": ["Obstetrics"],
    "general": ["General Medicine"],
    "unknown": ["General Medicine"],
}


def get_available_doctors() -> List[dict]:
    """Returns the full mock doctor roster."""
    return _DOCTORS


def get_specialties_for_emergency(emergency_type: str) -> List[str]:
    """Returns desired specialty keywords for a given emergency type string."""
    return _SPECIALTY_MAP.get(emergency_type, _SPECIALTY_MAP["general"])


# ==============================================================================
# Patients
# ==============================================================================

_PATIENTS: Dict[str, dict] = {
    "P-1001": {
        "name": "Ravi Kumar",
        "age": 67,
        "blood_group": "B+",
        "chronic_conditions": ["Hypertension", "Diabetes Type 2"],
        "allergies": [
            {"substance": "Penicillin", "severity": "high", "reaction": "anaphylaxis"},
        ],
        "medications": [
            {"name": "Metformin", "dosage": "500mg twice daily", "active": True},
            {"name": "Amlodipine", "dosage": "5mg once daily", "active": True},
        ],
        "contacts": [
            {"name": "Sita Kumar", "relationship": "spouse", "phone": "+91-9847001001", "is_primary": True},
            {"name": "Arjun Kumar", "relationship": "son", "phone": "+91-9847001002", "is_primary": False},
        ],
        "consent": {"has_general_consent": True},
    },
    "P-1002": {
        "name": "Meera Pillai",
        "age": 34,
        "blood_group": "O-",
        "chronic_conditions": ["Asthma"],
        "allergies": [],
        "medications": [
            {"name": "Salbutamol inhaler", "dosage": "as needed", "active": True},
        ],
        "contacts": [
            {"name": "Anil Pillai", "relationship": "spouse", "phone": "+91-9847002001", "is_primary": True},
        ],
        "consent": {"has_general_consent": False},
    },
    "P-1003": {
        "name": "Baby Fathima",
        "age": 2,
        "blood_group": "A+",
        "chronic_conditions": [],
        "allergies": [
            {"substance": "Peanuts", "severity": "moderate", "reaction": "hives"},
        ],
        "medications": [],
        "contacts": [
            {"name": "Noor Fathima", "relationship": "mother", "phone": "+91-9847003001", "is_primary": True},
            {"name": "Yusuf Ali", "relationship": "father", "phone": "+91-9847003002", "is_primary": False},
        ],
        "consent": {"has_general_consent": True},
    },
}


def get_patient(patient_id: Optional[str]) -> Optional[dict]:
    """Looks up a mock patient record by ID (e.g. 'P-1001')."""
    if not patient_id:
        return None
    return _PATIENTS.get(patient_id.upper())
