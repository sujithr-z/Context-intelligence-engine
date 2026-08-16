"""
engine/discovery/maps_discovery_agent.py
Location context: geocoding, distance/ETA estimation.
Pure-Python implementation (no external API required in mock mode).
"""

import asyncio
import math
from typing import Optional, Tuple

from schemas.models import LocationContext


# Known location lookup (mock geocoding database)
_MOCK_GEOCODES = {
    "kakkanad": (10.0136, 76.3321, "Kakkanad, Kochi, Kerala"),
    "ernakulam": (9.9816, 76.2999, "Ernakulam, Kochi, Kerala"),
    "thrippunithura": (9.9477, 76.3529, "Thrippunithura, Kochi, Kerala"),
    "aluva": (10.1004, 76.3570, "Aluva, Kochi, Kerala"),
    "edapally": (10.0219, 76.3047, "Edapally, Kochi, Kerala"),
    "fort kochi": (9.9651, 76.2423, "Fort Kochi, Kochi, Kerala"),
    "palarivattom": (9.9896, 76.3088, "Palarivattom, Kochi, Kerala"),
}

# Default location (fallback: central Kochi)
DEFAULT_LAT = 10.0159
DEFAULT_LON = 76.3390


def _haversine(lat1, lon1, lat2, lon2) -> float:
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return round(R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def _estimate_eta(distance_km: float, is_emergency: bool = True) -> int:
    """Estimate ETA in minutes (assume 30 km/h urban speed, 60 km/h emergency)."""
    speed_kmh = 60 if is_emergency else 30
    return max(1, round((distance_km / speed_kmh) * 60))


def geocode(address: str) -> Optional[Tuple[float, float, str]]:
    """Mock geocoding: address string → (lat, lon, normalized_address)."""
    address_lower = address.lower().strip()
    for key, (lat, lon, addr) in _MOCK_GEOCODES.items():
        if key in address_lower:
            return lat, lon, addr
    return None


class MapsDiscoveryAgent:
    """Handles location context and geocoding."""

    async def discover(
        self,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        address: Optional[str] = None,
        destination_lat: Optional[float] = None,
        destination_lon: Optional[float] = None,
        is_emergency: bool = True,
    ) -> LocationContext:
        """
        Resolve location and estimate distance/ETA to destination.

        Args:
            lat/lon:         Source location (optional if address provided)
            address:         Text address to geocode (fallback if lat/lon missing)
            destination_lat/lon: Destination coordinates (e.g., hospital)
            is_emergency:    Affects ETA calculation

        Returns:
            LocationContext
        """
        await asyncio.sleep(0)

        # Resolve source coordinates
        resolved_address = None
        if lat is None or lon is None:
            if address:
                result = geocode(address)
                if result:
                    lat, lon, resolved_address = result
                else:
                    lat, lon = DEFAULT_LAT, DEFAULT_LON
                    resolved_address = f"Unknown (fallback: {lat},{lon})"
            else:
                lat, lon = DEFAULT_LAT, DEFAULT_LON
                resolved_address = f"Default location ({lat},{lon})"
        else:
            resolved_address = address or f"{lat},{lon}"

        distance_km = None
        eta = None
        if destination_lat is not None and destination_lon is not None:
            distance_km = _haversine(lat, lon, destination_lat, destination_lon)
            eta = _estimate_eta(distance_km, is_emergency)

        return LocationContext(
            latitude=lat,
            longitude=lon,
            address=resolved_address,
            city="Kochi",  # Mock city
            distance_km=distance_km,
            eta_minutes=eta,
        )
