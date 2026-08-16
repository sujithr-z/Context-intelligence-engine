"""
HCIE v0.3.1 - Patient Context MCP Server
========================================
Provides normalized, consent-verified patient context to the HCIE Orchestrator.
Strictly bounded to patient data. No diagnostic or external routing logic.
"""

import logging
import json
from typing import List, Optional
from datetime import datetime

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

# Import local models (assuming they are in the same package or accessible)
# from .models import PatientContext, Allergy, Medication, EmergencyContact, ConsentStatus, SeverityLevel

# ==============================================================================
# 1. Configuration & Logging (Structured Observability)
# ==============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
logger = logging.getLogger("hcie.patient_server")

# ==============================================================================
# 2. Mock Repository (Local-First MVP, easily swappable for SQLAlchemy/Postgres)
# ==============================================================================
class MockPatientRepository:
    """In-memory data store for MVP. Replace with actual DB connector in v1."""
    def __init__(self):
        self.patients = {
            "P-1001": {
                "name": "John Doe",
                "age": 45,
                "blood_group": "O+",
                "allergies": [{"substance": "Penicillin", "severity": "high", "reaction": "Anaphylaxis"}],
                "medications": [{"name": "Lisinopril", "dosage": "10mg daily", "active": True}],
                "chronic_conditions": ["Hypertension"],
                "contacts": [{"name": "Jane Doe", "relationship": "Spouse", "phone": "555-0198", "is_primary": True}],
                "consent": {"has_general_consent": True}
            },
            "P-1002": {
                "name": "Alice Smith",
                "age": 62,
                "blood_group": "A-",
                "allergies": [],
                "medications": [{"name": "Metformin", "dosage": "500mg twice daily", "active": True}],
                "chronic_conditions": ["Type 2 Diabetes"],
                "contacts": [{"name": "Bob Smith", "relationship": "Son", "phone": "555-0142", "is_primary": True}],
                "consent": {"has_general_consent": False} # Requires emergency override
            }
        }

    def get_patient_data(self, patient_id: str) -> Optional[dict]:
        return self.patients.get(patient_id)

repository = MockPatientRepository()

# ==============================================================================
# 3. MCP Server Initialization
# ==============================================================================
mcp = FastMCP(
    name="HCIE-Patient-Context-Server",
    version="0.3.1",
    instructions="Provides normalized, consent-verified patient context for emergency orchestration. Does not diagnose."
)

# ==============================================================================
# 4. Helper Functions: Normalization & Consent
# ==============================================================================
def normalize_allergies(raw_allergies: List[dict]) -> List[dict]:
    """Normalizes heterogeneous allergy data into a standard schema."""
    normalized = []
    for a in raw_allergies:
        severity = a.get("severity", "unknown").lower()
        if severity not in ["low", "moderate", "high"]:
            severity = "high" if "anaphylaxis" in a.get("reaction", "").lower() else "moderate"
        normalized.append({
            "substance": a.get("substance", "Unknown"),
            "severity": severity,
            "reaction": a.get("reaction", "Unknown")
        })
    return normalized

def verify_consent(patient_id: str, is_emergency: bool) -> dict:
    """
    Verifies consent. If is_emergency is True and general consent is missing,
    invokes emergency override protocol and logs an audit event.
    """
    data = repository.get_patient_data(patient_id)
    if not data:
        raise ValueError(f"Patient {patient_id} not found.")
    
    has_consent = data["consent"].get("has_general_consent", False)
    override_active = False
    override_reason = None

    if not has_consent:
        if is_emergency:
            override_active = True
            override_reason = "Implied consent: Life-threatening emergency override invoked."
            # AUDIT LOG: Critical for healthcare compliance
            logger.warning(
                f"AUDIT: Emergency override invoked for patient {patient_id}. Reason: {override_reason}"
            )
        else:
            raise PermissionError(f"Consent denied for patient {patient_id} and no emergency override requested.")

    return {
        "patient_id": patient_id,
        "has_general_consent": has_consent,
        "emergency_override_active": override_active,
        "override_reason": override_reason,
        "last_verified": datetime.utcnow().isoformat()
    }

# ==============================================================================
# 5. MCP Tools (Actions)
# ==============================================================================
@mcp.tool()
def get_patient_summary(patient_id: str, is_emergency: bool = False) -> dict:
    """
    Retrieves a normalized, high-level summary of the patient's critical context.
    Use this as the primary entry point for emergency orchestration.
    """
    try:
        logger.info(f"Tool invoked: get_patient_summary for {patient_id} (emergency={is_emergency})")
        consent = verify_consent(patient_id, is_emergency)
        data = repository.get_patient_data(patient_id)
        
        # Build normalized context
        context = {
            "patient_id": patient_id,
            "age": data["age"],
            "blood_group": data["blood_group"],
            "allergies": normalize_allergies(data["allergies"]),
            "active_medications": [m for m in data["medications"] if m["active"]],
            "chronic_conditions": data["chronic_conditions"],
            "primary_emergency_contact": next((c for c in data["contacts"] if c["is_primary"]), None),
            "consent_status": consent,
            "risk_flags": ["High fall risk"] if "Hypertension" in data["chronic_conditions"] and data["age"] > 60 else []
        }
        return context
    except PermissionError as e:
        logger.error(f"Consent Error: {e}")
        raise ValueError(str(e)) # FastMCP will convert this to a JSON-RPC error
    except Exception as e:
        logger.exception(f"Unexpected error fetching summary for {patient_id}")
        raise RuntimeError("Internal server error while retrieving patient context.")

@mcp.tool()
def get_emergency_contacts(patient_id: str, is_emergency: bool = False) -> List[dict]:
    """Retrieves the list of emergency contacts for a specific patient."""
    try:
        verify_consent(patient_id, is_emergency)
        data = repository.get_patient_data(patient_id)
        return data["contacts"]
    except Exception as e:
        logger.error(f"Error fetching contacts: {e}")
        raise RuntimeError("Failed to retrieve emergency contacts.")

# ==============================================================================
# 6. MCP Resources (Read-Only Data)
# ==============================================================================
@mcp.resource("patient://summary/{patient_id}")
def resource_patient_summary(patient_id: str) -> str:
    """
    Read-only resource providing the raw patient summary. 
    Ideal for caching by the HCIE Gateway.
    """
    logger.info(f"Resource accessed: patient://summary/{patient_id}")
    data = repository.get_patient_data(patient_id)
    if not data:
        raise ValueError("Patient not found")
    # Return as formatted JSON string for resource compatibility
    return json.dumps(data, indent=2)

@mcp.resource("patient://allergies/{patient_id}")
def resource_patient_allergies(patient_id: str) -> str:
    """Read-only resource providing normalized allergy data."""
    data = repository.get_patient_data(patient_id)
    if not data:
        raise ValueError("Patient not found")
    return json.dumps(normalize_allergies(data["allergies"]), indent=2)

# ==============================================================================
# 7. MCP Prompts (Conversation Templates)
# ==============================================================================
@mcp.prompt()
def emergency_handoff_prompt(patient_id: str, scenario: str) -> str:
    """
    Generates a structured prompt template for handing off patient context 
    to a receiving physician or emergency dispatcher.
    """
    return f"""
    You are an emergency medical dispatcher. 
    Scenario: {scenario}
    
    Please review the following critical patient context and prepare a concise handoff summary:
    - Fetch the patient summary for patient_id: {patient_id} using the available tools.
    - Highlight blood group, active allergies, and current medications immediately.
    - Provide the primary emergency contact details.
    
    Keep the output strictly factual. Do not diagnose.
    """

# ==============================================================================
# 8. Server Execution Entry Point
# ==============================================================================
if __name__ == "__main__":
    # FastMCP supports both stdio (for local desktop/IDE integration) 
    # and streamable HTTP (for networked microservices).
    # For HCIE Gateway integration, we run it as an HTTP server.
    import uvicorn
    # The mcp.server.fastmcp provides a built-in way to run via HTTP
    # Note: In a real deployment, this would be mounted to an ASGI app.
    # For simplicity in MVP, we use the built-in run method or expose via FastAPI.
    
    # To run as HTTP:
    app = mcp.streamable_http_app()
    logger.info("Starting Patient Context MCP Server on http://127.0.0.1:8001/mcp")
    uvicorn.run(app, host="127.0.0.1", port=8001)