"""
engine/discovery/contact_discovery_agent.py
Resolves emergency contacts for a patient + local emergency numbers.
"""

import asyncio
from typing import Dict, List, Optional

from schemas.models import EmergencyContact
from mock_data.mock_db import get_patient, LOCAL_EMERGENCY_NUMBERS


class ContactDiscoveryAgent:
    """Discovers all emergency contacts for a given patient + local services."""

    async def discover(
        self,
        patient_id: Optional[str] = None,
        is_emergency: bool = False,
    ) -> Dict:
        """
        Retrieve emergency contacts.

        Args:
            patient_id:   Patient identifier
            is_emergency: If True, include local emergency service numbers

        Returns:
            Dict with keys: patient_contacts, emergency_services
        """
        await asyncio.sleep(0)

        patient_contacts: List[EmergencyContact] = []

        if patient_id:
            data = get_patient(patient_id)
            if data:
                has_consent = data.get("consent", {}).get("has_general_consent", False)
                if has_consent or is_emergency:
                    for c in data.get("contacts", []):
                        patient_contacts.append(EmergencyContact(
                            name=c.get("name", ""),
                            relationship=c.get("relationship", ""),
                            phone=c.get("phone", ""),
                            is_primary=c.get("is_primary", False),
                        ))

        # Sort: primary contacts first
        patient_contacts.sort(key=lambda c: not c.is_primary)

        emergency_services = LOCAL_EMERGENCY_NUMBERS if is_emergency else {
            "ambulance": LOCAL_EMERGENCY_NUMBERS["ambulance"]
        }

        return {
            "patient_contacts": [c.model_dump() for c in patient_contacts],
            "emergency_services": emergency_services,
            "primary_contact": patient_contacts[0].model_dump() if patient_contacts else None,
        }
