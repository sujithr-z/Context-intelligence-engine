"""
engine/discovery/patient_discovery_agent.py
Fetches and normalizes patient context from mock data (or EHR in production).
Enforces consent logic with emergency override support.
"""

import asyncio
from typing import Optional

from schemas.models import (
    PatientContext, Allergy, Medication, EmergencyContact, ConsentStatus
)
from mock_data.mock_db import get_patient


class PatientDiscoveryAgent:
    """Retrieves and normalizes patient context with consent enforcement."""

    async def discover(
        self,
        patient_id: str,
        is_emergency: bool = False,
    ) -> Optional[PatientContext]:
        """
        Fetch patient context.

        Args:
            patient_id:   Patient identifier (e.g., "P-1001")
            is_emergency: If True, applies emergency override when consent is missing

        Returns:
            PatientContext or None if patient not found
        """
        await asyncio.sleep(0)  # yield control

        data = get_patient(patient_id)
        if not data:
            return None

        # Consent resolution
        has_consent = data.get("consent", {}).get("has_general_consent", False)
        override_active = False
        override_reason = None

        if not has_consent:
            if is_emergency:
                override_active = True
                override_reason = "Implied consent: Life-threatening emergency override invoked."
            else:
                # Return minimal context only
                return PatientContext(
                    patient_id=patient_id,
                    consent_status=ConsentStatus(
                        has_general_consent=False,
                        emergency_override_active=False,
                    ),
                )

        # Build full context
        allergies = [
            Allergy(
                substance=a.get("substance", "Unknown"),
                severity=a.get("severity", "unknown"),
                reaction=a.get("reaction", "unknown"),
            )
            for a in data.get("allergies", [])
        ]

        medications = [
            Medication(
                name=m.get("name", "Unknown"),
                dosage=m.get("dosage", ""),
                active=m.get("active", True),
            )
            for m in data.get("medications", [])
            if m.get("active", True)
        ]

        contacts = [
            EmergencyContact(
                name=c.get("name", ""),
                relationship=c.get("relationship", ""),
                phone=c.get("phone", ""),
                is_primary=c.get("is_primary", False),
            )
            for c in data.get("contacts", [])
        ]

        # Risk flags
        risk_flags = []
        conditions = data.get("chronic_conditions", [])
        age = data.get("age", 0)
        if "Hypertension" in conditions and age > 60:
            risk_flags.append("High cardiovascular risk")
        if any(a.severity == "high" for a in allergies):
            risk_flags.append("High-risk allergy on file")
        if "Diabetes" in " ".join(conditions):
            risk_flags.append("Diabetic — monitor glucose")

        consent_status = ConsentStatus(
            has_general_consent=has_consent,
            emergency_override_active=override_active,
            override_reason=override_reason,
        )

        return PatientContext(
            patient_id=patient_id,
            name=data.get("name"),
            age=age,
            blood_group=data.get("blood_group"),
            allergies=allergies,
            active_medications=medications,
            chronic_conditions=conditions,
            emergency_contacts=contacts,
            consent_status=consent_status,
            risk_flags=risk_flags,
        )
