"""
HCIE v0.3.1 - Hospital Resource Discovery MCP Server
====================================================
Exposes healthcare infrastructure (hospitals, departments, capabilities, availability) 
as standardized MCP capabilities. Strictly bounded to resource discovery; no patient data or diagnosis.
"""

import logging
import math
import json
from typing import List, Optional
from datetime import datetime

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

# Import local models (assuming they are in the same package or accessible)
# from .models import HospitalContext, Department, TraumaLevel

# ==============================================================================
# 1. Configuration & Logging (Structured Observability)
# ==============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
logger = logging.getLogger("hcie.hospital_server")

# ==============================================================================
# 2. Mock Repository (Local-First MVP, easily swappable for real APIs/DBs)
# ==============================================================================
class MockHospitalRepository:
    """In-memory data store for MVP. Replace with actual DB/API connector in v1."""
    def __init__(self):
        self.hospitals = {
            "H-001": {
                "name": "City General Hospital",
                "latitude": 10.015,
                "longitude": 76.340,
                "departments": [
                    {"name": "Emergency", "is_emergency": True, "specialties": ["Trauma", "General"]},
                    {"name": "Cardiology", "is_emergency": False, "specialties": ["Interventional", "Electrophysiology"]}
                ],
                "trauma_level": "Level 2",
                "icu_available": True,
                "emergency_capacity": "moderate",
                "phone": "555-0100",
                "capabilities": ["cardiac_cath", "stroke_center", "trauma"]
            },
            "H-002": {
                "name": "St. Mary's Medical Center",
                "latitude": 10.025,
                "longitude": 76.350,
                "departments": [
                    {"name": "Accident & Emergency", "is_emergency": True, "specialties": ["Pediatric Emergency"]}
                ],
                "trauma_level": "Level 3",
                "icu_available": False,
                "emergency_capacity": "high",
                "phone": "555-0200",
                "capabilities": ["pediatric_emergency"]
            },
            "H-003": {
                "name": "Advanced Neuro & Cardiac Institute",
                "latitude": 10.005,
                "longitude": 76.330,
                "departments": [
                    {"name": "Emergency", "is_emergency": True, "specialties": ["Neurology", "Cardiology"]},
                    {"name": "ICU", "is_emergency": True, "specialties": ["Neuro-ICU", "Cardiac-ICU"]}
                ],
                "trauma_level": "Level 1",
                "icu_available": True,
                "emergency_capacity": "low", # Busy, but highly capable
                "phone": "555-0300",
                "capabilities": ["cardiac_cath", "stroke_center", "trauma", "neurosurgery"]
            }
        }

    def get_all(self) -> List[dict]:
        return [{"hospital_id": hid, **data} for hid, data in self.hospitals.items()]

    def get_by_id(self, hospital_id: str) -> Optional[dict]:
        data = self.hospitals.get(hospital_id)
        if data:
            return {"hospital_id": hospital_id, **data}
        return None

repository = MockHospitalRepository()

# ==============================================================================
# 3. MCP Server Initialization
# ==============================================================================
mcp = FastMCP(
    name="HCIE-Hospital-Resource-Server",
    version="0.3.1",
    instructions="Provides normalized, ranked healthcare resource context. Does not diagnose or access patient records."
)

# ==============================================================================
# 4. Helper Functions: Normalization & Ranking Engine
# ==============================================================================
def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great circle distance in kilometers between two points on earth."""
    R = 6371.0  # Earth radius in km
    lat1_rad, lon1_rad = math.radians(lat1), math.radians(lon1)
    lat2_rad, lon2_rad = math.radians(lat2), math.radians(lon2)
    
    dlon = lon2_rad - lon1_rad
    dlat = lat2_rad - lat1_rad
    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(R * c, 2)

def normalize_department(raw_dept: dict) -> dict:
    """Normalizes heterogeneous department names (e.g., 'Accident & Emergency' -> 'Emergency')."""
    name = raw_dept.get("name", "").lower()
    if any(x in name for x in ["accident", "emergency", "er", "a&e"]):
        normalized_name = "Emergency"
    else:
        normalized_name = raw_dept.get("name", "Unknown").title()
        
    return {
        "name": normalized_name,
        "is_emergency": raw_dept.get("is_emergency", False),
        "specialties": raw_dept.get("specialties", [])
    }

def calculate_ranking_score(hospital: dict, query_lat: float, query_lon: float, required_capability: Optional[str], is_emergency: bool) -> float:
    """
    Multi-factor ranking engine.
    Weights: Distance (30%), Capability Match (40%), ICU/Emergency Availability (20%), Capacity (10%)
    """
    distance = haversine_distance(query_lat, query_lon, hospital["latitude"], hospital["longitude"])
    
    # 1. Distance Score (Inverse: closer is better, max 10km gets 1.0, >50km gets 0.0)
    distance_score = max(0.0, 1.0 - (distance / 50.0))
    
    # 2. Capability Match Score
    capability_score = 0.0
    if required_capability:
        if required_capability.lower() in [c.lower() for c in hospital.get("capabilities", [])]:
            capability_score = 1.0
        else:
            # Check departments for specialty match as fallback
            for dept in hospital.get("departments", []):
                if any(required_capability.lower() in spec.lower() for spec in dept.get("specialties", [])):
                    capability_score = 0.8
                    break
    else:
        capability_score = 0.5 # Neutral if no specific capability requested
        
    # 3. Emergency Readiness Score
    readiness_score = 0.0
    if is_emergency:
        if hospital.get("icu_available"): readiness_score += 0.6
        if hospital.get("trauma_level") in ["Level 1", "Level 2"]: readiness_score += 0.4
    else:
        readiness_score = 0.5 # Neutral for non-emergency
        
    # 4. Capacity Score
    capacity_map = {"high": 1.0, "moderate": 0.6, "low": 0.3, "full": 0.0}
    capacity_score = capacity_map.get(hospital.get("emergency_capacity", "moderate"), 0.5)
    
    # Weighted Sum
    final_score = (0.30 * distance_score) + (0.40 * capability_score) + (0.20 * readiness_score) + (0.10 * capacity_score)
    return round(final_score, 3)

# ==============================================================================
# 5. MCP Tools (Actions)
# ==============================================================================
@mcp.tool()
def search_hospitals(
    location_lat: float = Field(..., description="Latitude of the incident/patient location"),
    location_lon: float = Field(..., description="Longitude of the incident/patient location"),
    required_capability: Optional[str] = Field(None, description="Optional specific capability needed (e.g., 'cardiac_cath', 'trauma', 'pediatric')"),
    is_emergency: bool = Field(False, description="True if this is a life-threatening emergency requiring prioritized readiness")
) -> List[dict]:
    """
    Discovers and ranks healthcare facilities based on location, capabilities, and emergency readiness.
    Returns a structured, ranked list of HospitalContext objects.
    """
    try:
        logger.info(f"Tool invoked: search_hospitals (lat={location_lat}, lon={location_lon}, cap={required_capability}, emerg={is_emergency})")
        
        results = []
        for hosp in repository.get_all():
            distance = haversine_distance(location_lat, location_lon, hosp["latitude"], hosp["longitude"])
            score = calculate_ranking_score(hosp, location_lat, location_lon, required_capability, is_emergency)
            
            # Build normalized context
            context = {
                "hospital_id": hosp["hospital_id"],
                "name": hosp["name"],
                "latitude": hosp["latitude"],
                "longitude": hosp["longitude"],
                "distance_km": distance,
                "departments": [normalize_department(d) for d in hosp.get("departments", [])],
                "trauma_level": hosp.get("trauma_level", "None"),
                "icu_available": hosp.get("icu_available", False),
                "emergency_capacity": hosp.get("emergency_capacity", "moderate"),
                "phone": hosp.get("phone", "N/A"),
                "capabilities": hosp.get("capabilities", []),
                "estimated_wait_min": 15 if hosp.get("emergency_capacity") == "high" else 45,
                "ranking_score": score,
                "last_updated": datetime.utcnow().isoformat()
            }
            results.append(context)
            
        # Sort by ranking score descending
        results.sort(key=lambda x: x["ranking_score"], reverse=True)
        return results
        
    except Exception as e:
        logger.exception(f"Unexpected error in search_hospitals")
        raise RuntimeError("Internal server error while searching hospitals.")

@mcp.tool()
def get_hospital_details(hospital_id: str) -> dict:
    """Retrieves detailed, normalized context for a specific hospital by its ID."""
    hosp = repository.get_by_id(hospital_id)
    if not hosp:
        raise ValueError(f"Hospital with ID {hospital_id} not found.")
    
    return {
        "hospital_id": hosp["hospital_id"],
        "name": hosp["name"],
        "departments": [normalize_department(d) for d in hosp.get("departments", [])],
        "trauma_level": hosp.get("trauma_level", "None"),
        "icu_available": hosp.get("icu_available", False),
        "phone": hosp.get("phone", "N/A"),
        "capabilities": hosp.get("capabilities", [])
    }

# ==============================================================================
# 6. MCP Resources (Read-Only Data)
# ==============================================================================
@mcp.resource("hospital://directory")
def resource_hospital_directory() -> str:
    """
    Read-only resource providing the full directory of available hospitals.
    Ideal for long-TTL caching by the HCIE Gateway.
    """
    logger.info("Resource accessed: hospital://directory")
    return json.dumps(repository.get_all(), indent=2)

@mcp.resource("hospital://capabilities")
def resource_hospital_capabilities() -> str:
    """Read-only resource listing all standardized capabilities supported by the network."""
    all_caps = set()
    for hosp in repository.get_all():
        all_caps.update(hosp.get("capabilities", []))
        for dept in hosp.get("departments", []):
            all_caps.update(dept.get("specialties", []))
    return json.dumps(sorted(list(all_caps)), indent=2)

# ==============================================================================
# 7. MCP Prompts (Conversation Templates)
# ==============================================================================
@mcp.prompt()
def emergency_referral_summary(hospital_contexts_json: str, patient_situation: str) -> str:
    """
    Generates a structured prompt template for the LLM to summarize hospital options 
    for a specific patient situation, emphasizing orchestration over diagnosis.
    """
    return f"""
    You are an emergency orchestration assistant. 
    Patient Situation: {patient_situation}
    
    Below is the ranked, normalized context of available healthcare facilities:
    {hospital_contexts_json}
    
    Task: 
    1. Identify the top 1-2 most suitable facilities based on the situation and the 'ranking_score'.
    2. Explicitly state WHY they were chosen (e.g., "Hospital X is chosen because it is the closest Level 1 Trauma Center with available ICU beds").
    3. Provide the emergency contact phone number for the chosen facility.
    
    Constraints:
    - DO NOT diagnose the patient.
    - DO NOT recommend specific medications or treatments.
    - Focus strictly on logistical orchestration and resource matching.
    """

# ==============================================================================
# 8. Server Execution Entry Point
# ==============================================================================
if __name__ == "__main__":
    import uvicorn
    # Expose via Streamable HTTP for networked microservices (HCIE Gateway integration)
    app = mcp.streamable_http_app()
    logger.info("Starting Hospital Resource MCP Server on http://127.0.0.1:8002/mcp")
    uvicorn.run(app, host="127.0.0.1", port=8002)