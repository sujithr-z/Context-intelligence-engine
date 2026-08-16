"""
engine/discovery/doctor_discovery_agent.py
Finds available doctors by specialty matching the emergency type.
"""

import asyncio
from typing import List

from schemas.models import DoctorContext, EmergencyType
from mock_data.mock_db import get_available_doctors, get_specialties_for_emergency


class DoctorDiscoveryAgent:
    """Finds available doctors matched to the emergency specialty."""

    async def discover(
        self,
        emergency_type: EmergencyType = EmergencyType.GENERAL,
        hospital_id: str = None,
        max_results: int = 3,
    ) -> List[DoctorContext]:
        """
        Discover available doctors for the given emergency type.

        Args:
            emergency_type: The classified emergency type
            hospital_id:    Optional — filter by hospital
            max_results:    Max doctors to return

        Returns:
            Ranked list of DoctorContext (exact specialty match first)
        """
        await asyncio.sleep(0)

        needed_specialties = get_specialties_for_emergency(emergency_type.value)
        all_available = get_available_doctors()

        if hospital_id:
            all_available = [d for d in all_available if d.get("hospital_id") == hospital_id]

        scored = []
        for doc in all_available:
            specialty = doc.get("specialty", "")
            score = 0.0
            for i, needed in enumerate(needed_specialties):
                if needed.lower() in specialty.lower():
                    # Earlier in the needed list = higher weight
                    score = 1.0 - i * 0.15
                    break
            scored.append((score, doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for score, doc in scored[:max_results]:
            results.append(DoctorContext(
                doctor_id=doc["doctor_id"],
                name=doc["name"],
                specialty=doc["specialty"],
                hospital_id=doc.get("hospital_id"),
                available=doc.get("available", True),
                phone=doc.get("phone"),
                ranking_score=round(score, 3),
            ))

        return results
