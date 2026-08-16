"""
engine/discovery/hospital_discovery_agent.py
Discovers and ranks hospitals based on location, emergency type, and capabilities.

In MOCK_MODE: uses mock_data/mock_db.py (no network calls).
In LIVE_MODE: calls the hospital MCP server via HTTP.
"""

import math
import asyncio
from typing import List, Optional

from schemas.models import HospitalContext, Department, EmergencyType
from mock_data.mock_db import get_all_hospitals, get_capabilities_for_emergency


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Haversine distance in km."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return round(R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def _normalize_department(raw: dict) -> Department:
    name = raw.get("name", "").lower()
    if any(x in name for x in ["accident", "emergency", "er", "a&e", "urgent"]):
        norm_name = "Emergency"
    else:
        norm_name = raw.get("name", "Unknown").title()
    return Department(
        name=norm_name,
        is_emergency=raw.get("is_emergency", False),
        specialties=raw.get("specialties", []),
    )


def _rank_score(
    hosp: dict,
    lat: float,
    lon: float,
    required_caps: List[str],
    is_emergency: bool,
) -> float:
    """
    Multi-factor ranking: Distance(30%) + Capability(40%) + ICU/Readiness(20%) + Capacity(10%)
    """
    dist = _haversine(lat, lon, hosp["latitude"], hosp["longitude"])
    dist_score = max(0.0, 1.0 - dist / 50.0)

    hosp_caps = [c.lower() for c in hosp.get("capabilities", [])]
    cap_score = 0.5
    if required_caps:
        matches = sum(1 for rc in required_caps if any(rc.lower() in hc for hc in hosp_caps))
        cap_score = min(1.0, matches / len(required_caps)) if required_caps else 0.5

    readiness = 0.5
    if is_emergency:
        readiness = 0.0
        if hosp.get("icu_available"):
            readiness += 0.6
        if hosp.get("trauma_level") in ("Level 1", "Level 2"):
            readiness += 0.4

    capacity_map = {"high": 1.0, "moderate": 0.6, "low": 0.3, "full": 0.0}
    cap_capacity = capacity_map.get(hosp.get("emergency_capacity", "moderate"), 0.5)

    return round(0.30 * dist_score + 0.40 * cap_score + 0.20 * readiness + 0.10 * cap_capacity, 3)


class HospitalDiscoveryAgent:
    """Discovers and ranks hospitals for a given emergency scenario."""

    async def discover(
        self,
        lat: float,
        lon: float,
        emergency_type: EmergencyType = EmergencyType.GENERAL,
        is_emergency: bool = True,
        max_results: int = 5,
    ) -> List[HospitalContext]:
        """
        Async discovery of ranked hospitals.

        Args:
            lat/lon:        Patient/incident location
            emergency_type: Classified emergency type
            is_emergency:   Whether this is a life-threatening emergency
            max_results:    Max hospitals to return

        Returns:
            Ranked list of HospitalContext (highest score first)
        """
        await asyncio.sleep(0)  # yield control (simulates async I/O)

        required_caps = get_capabilities_for_emergency(emergency_type.value)
        hospitals = get_all_hospitals()
        results = []

        for h in hospitals:
            dist = _haversine(lat, lon, h["latitude"], h["longitude"])
            score = _rank_score(h, lat, lon, required_caps, is_emergency)

            ctx = HospitalContext(
                hospital_id=h["hospital_id"],
                name=h["name"],
                latitude=h["latitude"],
                longitude=h["longitude"],
                distance_km=dist,
                departments=[_normalize_department(d) for d in h.get("departments", [])],
                trauma_level=h.get("trauma_level", "None"),
                icu_available=h.get("icu_available", False),
                emergency_capacity=h.get("emergency_capacity", "moderate"),
                phone=h.get("phone", "N/A"),
                capabilities=h.get("capabilities", []),
                estimated_wait_min=h.get("estimated_wait_min", 30),
                ranking_score=score,
            )
            results.append(ctx)

        results.sort(key=lambda x: x.ranking_score, reverse=True)
        return results[:max_results]
