"""
mock_data/mock_db.py
Comprehensive in-memory mock database for HCIE MVP.

Replaces all external API calls (hospital DBs, patient EHRs, geocoding).
Structure mirrors the real data contracts in schemas/models.py.
Designed to be easily swapped with real DB connectors in production.
"""

from typing import Dict, List, Optional

# ==============================================================================
# 1. Hospital Mock Data
# ==============================================================================

HOSPITALS: Dict[str, dict] = {
    "H-001": {
        "hospital_id": "H-001",
        "name": "City General Hospital",
        "latitude": 10.015,
        "longitude": 76.340,
        "departments": [
            {"name": "Emergency",   "is_emergency": True,  "specialties": ["Trauma", "General"]},
            {"name": "Cardiology",  "is_emergency": False, "specialties": ["Interventional", "Electrophysiology"]},
            {"name": "ICU",         "is_emergency": True,  "specialties": ["General ICU"]},
        ],
        "trauma_level": "Level 2",
        "icu_available": True,
        "emergency_capacity": "moderate",
        "phone": "555-0100",
        "capabilities": ["cardiac_cath", "stroke_center", "trauma", "general_surgery"],
        "estimated_wait_min": 20,
    },
    "H-002": {
        "hospital_id": "H-002",
        "name": "St. Mary's Medical Center",
        "latitude": 10.025,
        "longitude": 76.350,
        "departments": [
            {"name": "Accident & Emergency", "is_emergency": True,  "specialties": ["Pediatric Emergency"]},
            {"name": "Pediatrics",           "is_emergency": False, "specialties": ["Neonatology", "PICU"]},
        ],
        "trauma_level": "Level 3",
        "icu_available": False,
        "emergency_capacity": "high",
        "phone": "555-0200",
        "capabilities": ["pediatric_emergency", "neonatology"],
        "estimated_wait_min": 10,
    },
    "H-003": {
        "hospital_id": "H-003",
        "name": "Advanced Neuro & Cardiac Institute",
        "latitude": 10.005,
        "longitude": 76.330,
        "departments": [
            {"name": "Emergency",  "is_emergency": True, "specialties": ["Neurology", "Cardiology"]},
            {"name": "Neuro-ICU",  "is_emergency": True, "specialties": ["Neuro-ICU", "Cardiac-ICU"]},
            {"name": "Cath Lab",   "is_emergency": True, "specialties": ["Interventional Cardiology"]},
        ],
        "trauma_level": "Level 1",
        "icu_available": True,
        "emergency_capacity": "low",
        "phone": "555-0300",
        "capabilities": ["cardiac_cath", "stroke_center", "trauma", "neurosurgery", "cardiac_surgery"],
        "estimated_wait_min": 45,
    },
    "H-004": {
        "hospital_id": "H-004",
        "name": "Community Health Clinic",
        "latitude": 10.030,
        "longitude": 76.360,
        "departments": [
            {"name": "Urgent Care", "is_emergency": False, "specialties": ["General Medicine"]},
        ],
        "trauma_level": "None",
        "icu_available": False,
        "emergency_capacity": "high",
        "phone": "555-0400",
        "capabilities": ["general_medicine", "first_aid"],
        "estimated_wait_min": 5,
    },
}


# ==============================================================================
# 2. Patient Mock Data
# ==============================================================================

PATIENTS: Dict[str, dict] = {
    "P-1001": {
        "patient_id": "P-1001",
        "name": "John Doe",
        "age": 45,
        "blood_group": "O+",
        "allergies": [
            {"substance": "Penicillin", "severity": "high", "reaction": "Anaphylaxis"}
        ],
        "medications": [
            {"name": "Lisinopril", "dosage": "10mg daily", "active": True},
            {"name": "Aspirin",    "dosage": "81mg daily",  "active": True},
        ],
        "chronic_conditions": ["Hypertension", "Type 2 Diabetes"],
        "contacts": [
            {"name": "Jane Doe",   "relationship": "Spouse",  "phone": "555-0198", "is_primary": True},
            {"name": "Tom Doe",    "relationship": "Son",      "phone": "555-0199", "is_primary": False},
        ],
        "consent": {"has_general_consent": True},
    },
    "P-1002": {
        "patient_id": "P-1002",
        "name": "Alice Smith",
        "age": 62,
        "blood_group": "A-",
        "allergies": [],
        "medications": [
            {"name": "Metformin", "dosage": "500mg twice daily", "active": True},
            {"name": "Atorvastatin", "dosage": "20mg daily",    "active": True},
        ],
        "chronic_conditions": ["Type 2 Diabetes", "Hyperlipidemia"],
        "contacts": [
            {"name": "Bob Smith",  "relationship": "Son",        "phone": "555-0142", "is_primary": True},
        ],
        "consent": {"has_general_consent": False},  # Requires emergency override
    },
    "P-1003": {
        "patient_id": "P-1003",
        "name": "Baby Kumar",
        "age": 2,
        "blood_group": "B+",
        "allergies": [
            {"substance": "Amoxicillin", "severity": "moderate", "reaction": "Rash"}
        ],
        "medications": [],
        "chronic_conditions": ["Asthma"],
        "contacts": [
            {"name": "Priya Kumar",  "relationship": "Mother", "phone": "555-0321", "is_primary": True},
            {"name": "Raj Kumar",    "relationship": "Father", "phone": "555-0322", "is_primary": False},
        ],
        "consent": {"has_general_consent": True},
    },
}


# ==============================================================================
# 3. Doctor Mock Data
# ==============================================================================

DOCTORS: Dict[str, dict] = {
    "D-001": {
        "doctor_id":   "D-001",
        "name":        "Dr. Anjali Menon",
        "specialty":   "Cardiologist",
        "hospital_id": "H-001",
        "available":   True,
        "phone":       "555-1001",
    },
    "D-002": {
        "doctor_id":   "D-002",
        "name":        "Dr. Ravi Thomas",
        "specialty":   "Emergency Medicine",
        "hospital_id": "H-001",
        "available":   True,
        "phone":       "555-1002",
    },
    "D-003": {
        "doctor_id":   "D-003",
        "name":        "Dr. Sneha Pillai",
        "specialty":   "Pediatrician",
        "hospital_id": "H-002",
        "available":   True,
        "phone":       "555-1003",
    },
    "D-004": {
        "doctor_id":   "D-004",
        "name":        "Dr. Arjun Nair",
        "specialty":   "Neurologist",
        "hospital_id": "H-003",
        "available":   False,
        "phone":       "555-1004",
    },
    "D-005": {
        "doctor_id":   "D-005",
        "name":        "Dr. Deepa Krishnan",
        "specialty":   "Trauma Surgeon",
        "hospital_id": "H-003",
        "available":   True,
        "phone":       "555-1005",
    },
}


# ==============================================================================
# 4. Emergency Type → Specialty / Capability Mappings
# ==============================================================================

EMERGENCY_CAPABILITY_MAP: Dict[str, List[str]] = {
    "cardiac":     ["cardiac_cath", "cardiac_surgery", "stroke_center"],
    "stroke":      ["stroke_center", "neurosurgery", "neuro_icu"],
    "trauma":      ["trauma", "general_surgery"],
    "pediatric":   ["pediatric_emergency", "neonatology", "picu"],
    "respiratory": ["icu", "pulmonology"],
    "poisoning":   ["general_medicine", "icu"],
    "psychiatric": ["psychiatry", "general_medicine"],
    "obstetric":   ["obstetrics", "neonatology"],
    "general":     ["general_medicine", "emergency"],
    "unknown":     ["emergency", "general_medicine"],
}

EMERGENCY_SPECIALTY_MAP: Dict[str, List[str]] = {
    "cardiac":     ["Cardiologist", "Emergency Medicine"],
    "stroke":      ["Neurologist", "Emergency Medicine"],
    "trauma":      ["Trauma Surgeon", "Emergency Medicine"],
    "pediatric":   ["Pediatrician", "Emergency Medicine"],
    "respiratory": ["Pulmonologist", "Emergency Medicine"],
    "poisoning":   ["Emergency Medicine"],
    "psychiatric": ["Psychiatrist", "Emergency Medicine"],
    "obstetric":   ["Obstetrician", "Emergency Medicine"],
    "general":     ["Emergency Medicine"],
    "unknown":     ["Emergency Medicine"],
}


# ==============================================================================
# 5. Local Emergency Numbers
# ==============================================================================

LOCAL_EMERGENCY_NUMBERS: Dict[str, str] = {
    "ambulance":    "108",
    "police":       "100",
    "fire":         "101",
    "disaster":     "1077",
    "women_helpline": "1091",
    "poison_control": "1800-116-117",
}


# ==============================================================================
# 6. Query Helpers
# ==============================================================================

def get_hospital(hospital_id: str) -> Optional[dict]:
    return HOSPITALS.get(hospital_id)

def get_all_hospitals() -> List[dict]:
    return list(HOSPITALS.values())

def get_patient(patient_id: str) -> Optional[dict]:
    return PATIENTS.get(patient_id)

def get_all_patients() -> List[dict]:
    return list(PATIENTS.values())

def get_doctor(doctor_id: str) -> Optional[dict]:
    return DOCTORS.get(doctor_id)

def get_doctors_by_specialty(specialty: str) -> List[dict]:
    return [d for d in DOCTORS.values() if specialty.lower() in d["specialty"].lower()]

def get_available_doctors() -> List[dict]:
    return [d for d in DOCTORS.values() if d["available"]]

def get_capabilities_for_emergency(emergency_type: str) -> List[str]:
    return EMERGENCY_CAPABILITY_MAP.get(emergency_type.lower(), EMERGENCY_CAPABILITY_MAP["general"])

def get_specialties_for_emergency(emergency_type: str) -> List[str]:
    return EMERGENCY_SPECIALTY_MAP.get(emergency_type.lower(), EMERGENCY_SPECIALTY_MAP["general"])
