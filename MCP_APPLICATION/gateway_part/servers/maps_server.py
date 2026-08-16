"""
HCIE v0.3.1 - Maps & Routing MCP Server
========================================
Exposes location context (geocoding, distance, ETA estimation) as
standardized MCP capabilities. Strictly bounded to location/routing
logistics; no patient data or hospital ranking logic.

NOTE: This file was an empty stub (0 bytes) in the original project.
It has been implemented from scratch, following the same structural
pattern (Mock repository -> FastMCP init -> tools/resources/prompts ->
uvicorn entry point) already used by hospital_server.py and
patient_context_server.py in this package, using the same Kochi mock
coordinate set already referenced by those servers.
"""

import logging
import math
from typing import Optional
from datetime import datetime

from mcp.server.fastmcp import FastMCP
from pydantic import Field

# ==============================================================================
# 1. Configuration & Logging (Structured Observability)
# ==============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
logger = logging.getLogger("hcie.maps_server")

# ==============================================================================
# 2. Mock Repository (Local-First MVP, easily swappable for a real geocoding API)
# ==============================================================================
class MockGeocodeRepository:
    """In-memory place lookup for MVP. Replace with Google Maps/Mapbox/OSM in v1."""
    def __init__(self):
        # name -> (latitude, longitude, normalized_address)
        self.places = {
            "kakkanad": (10.0136, 76.3321, "Kakkanad, Kochi, Kerala"),
            "ernakulam": (9.9816, 76.2999, "Ernakulam, Kochi, Kerala"),
            "thrippunithura": (9.9477, 76.3529, "Thrippunithura, Kochi, Kerala"),
            "aluva": (10.1004, 76.3570, "Aluva, Kochi, Kerala"),
            "edapally": (10.0219, 76.3047, "Edapally, Kochi, Kerala"),
            "fort kochi": (9.9651, 76.2423, "Fort Kochi, Kochi, Kerala"),
            "palarivattom": (9.9896, 76.3088, "Palarivattom, Kochi, Kerala"),
        }
        self.default_lat = 10.0159
        self.default_lon = 76.3390

    def lookup(self, query: str):
        query_lower = query.lower().strip()
        for key, value in self.places.items():
            if key in query_lower:
                return value
        return None

    def get_all(self) -> dict:
        return {
            name: {"latitude": lat, "longitude": lon, "address": addr}
            for name, (lat, lon, addr) in self.places.items()
        }

repository = MockGeocodeRepository()

# ==============================================================================
# 3. MCP Server Initialization
# ==============================================================================
mcp = FastMCP(
    name="HCIE-Maps-Routing-Server",
    instructions="Provides normalized geocoding and ETA/routing context. Does not select hospitals or providers."
)

# ==============================================================================
# 4. Helper Functions: Geodesy & ETA Estimation
# ==============================================================================
def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great circle distance in kilometers between two points on earth."""
    R = 6371.0  # Earth radius in km
    lat1_rad, lon1_rad = math.radians(lat1), math.radians(lon1)
    lat2_rad, lon2_rad = math.radians(lat2), math.radians(lon2)

    dlon = lon2_rad - lon1_rad
    dlat = lat2_rad - lat1_rad
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(R * c, 2)


def estimate_eta_minutes(distance_km: float, is_emergency: bool = True) -> int:
    """Estimate travel time in minutes (assume 30 km/h urban speed, 60 km/h for emergency/ambulance)."""
    speed_kmh = 60 if is_emergency else 30
    return max(1, round((distance_km / speed_kmh) * 60))


# ==============================================================================
# 5. MCP Tools (Actions)
# ==============================================================================
@mcp.tool()
def geocode_address(
    address: str = Field(..., description="Free-text address or place name to resolve (e.g. 'Edapally, Kochi')")
) -> dict:
    """
    Resolves a free-text address or place name into coordinates.
    Falls back to a default central Kochi location if the place is unrecognized.
    """
    try:
        logger.info(f"Tool invoked: geocode_address (address={address!r})")
        result = repository.lookup(address)
        if result:
            lat, lon, normalized_address = result
            resolved = True
        else:
            lat, lon = repository.default_lat, repository.default_lon
            normalized_address = f"Unknown (fallback to default: {lat},{lon})"
            resolved = False

        return {
            "query": address,
            "latitude": lat,
            "longitude": lon,
            "address": normalized_address,
            "city": "Kochi",
            "resolved": resolved,
            "last_updated": datetime.utcnow().isoformat()
        }
    except Exception:
        logger.exception("Unexpected error in geocode_address")
        raise RuntimeError("Internal server error while geocoding address.")


@mcp.tool()
def calculate_route(
    origin_lat: float = Field(..., description="Latitude of the origin (e.g. incident/patient location)"),
    origin_lon: float = Field(..., description="Longitude of the origin"),
    destination_lat: float = Field(..., description="Latitude of the destination (e.g. hospital)"),
    destination_lon: float = Field(..., description="Longitude of the destination"),
    is_emergency: bool = Field(False, description="True to use emergency/ambulance travel speed for ETA")
) -> dict:
    """
    Calculates straight-line distance and estimated travel time between two points.
    """
    try:
        logger.info(
            f"Tool invoked: calculate_route (origin=({origin_lat},{origin_lon}), "
            f"dest=({destination_lat},{destination_lon}), emerg={is_emergency})"
        )
        distance_km = haversine_distance(origin_lat, origin_lon, destination_lat, destination_lon)
        eta_minutes = estimate_eta_minutes(distance_km, is_emergency)

        return {
            "origin": {"latitude": origin_lat, "longitude": origin_lon},
            "destination": {"latitude": destination_lat, "longitude": destination_lon},
            "distance_km": distance_km,
            "eta_minutes": eta_minutes,
            "mode": "ambulance" if is_emergency else "driving",
            "last_updated": datetime.utcnow().isoformat()
        }
    except Exception:
        logger.exception("Unexpected error in calculate_route")
        raise RuntimeError("Internal server error while calculating route.")


@mcp.tool()
def resolve_location(
    address: Optional[str] = Field(None, description="Free-text address, used if lat/lon are not supplied"),
    latitude: Optional[float] = Field(None, description="Known latitude, if already available"),
    longitude: Optional[float] = Field(None, description="Known longitude, if already available"),
    destination_lat: Optional[float] = Field(None, description="Optional destination latitude to compute distance/ETA to"),
    destination_lon: Optional[float] = Field(None, description="Optional destination longitude to compute distance/ETA to"),
    is_emergency: bool = Field(True, description="Affects ETA calculation when a destination is supplied")
) -> dict:
    """
    Combined convenience tool: resolves a location from either explicit
    coordinates or a free-text address, and optionally computes distance/ETA
    to a destination in a single call.
    """
    try:
        logger.info(f"Tool invoked: resolve_location (address={address!r}, lat={latitude}, lon={longitude})")

        if latitude is None or longitude is None:
            if address:
                result = repository.lookup(address)
                if result:
                    latitude, longitude, resolved_address = result
                else:
                    latitude, longitude = repository.default_lat, repository.default_lon
                    resolved_address = f"Unknown (fallback: {latitude},{longitude})"
            else:
                latitude, longitude = repository.default_lat, repository.default_lon
                resolved_address = f"Default location ({latitude},{longitude})"
        else:
            resolved_address = address or f"{latitude},{longitude}"

        distance_km = None
        eta_minutes = None
        if destination_lat is not None and destination_lon is not None:
            distance_km = haversine_distance(latitude, longitude, destination_lat, destination_lon)
            eta_minutes = estimate_eta_minutes(distance_km, is_emergency)

        return {
            "latitude": latitude,
            "longitude": longitude,
            "address": resolved_address,
            "city": "Kochi",
            "distance_km": distance_km,
            "eta_minutes": eta_minutes,
        }
    except Exception:
        logger.exception("Unexpected error in resolve_location")
        raise RuntimeError("Internal server error while resolving location.")


# ==============================================================================
# 6. MCP Resources (Read-Only Data)
# ==============================================================================
@mcp.resource("maps://known-places")
def resource_known_places() -> str:
    """Read-only resource listing all place names this server can geocode without a fallback."""
    import json
    logger.info("Resource accessed: maps://known-places")
    return json.dumps(repository.get_all(), indent=2)


# ==============================================================================
# 7. MCP Prompts (Conversation Templates)
# ==============================================================================
@mcp.prompt()
def eta_summary_prompt(route_json: str, patient_situation: str) -> str:
    """
    Generates a structured prompt template for the LLM to summarize routing
    logistics (distance/ETA) for a specific patient situation.
    """
    return f"""
    You are an emergency logistics assistant.
    Patient Situation: {patient_situation}

    Below is the calculated route context:
    {route_json}

    Task:
    1. State the distance and estimated time of arrival in plain language.
    2. Flag if the ETA seems unusually long for the stated urgency.

    Constraints:
    - DO NOT diagnose the patient.
    - DO NOT select or recommend a specific hospital; that is another server's responsibility.
    - Focus strictly on location/routing logistics.
    """


# ==============================================================================
# 8. Server Execution Entry Point
# ==============================================================================
if __name__ == "__main__":
    import uvicorn
    app = mcp.streamable_http_app()
    logger.info("Starting Maps & Routing MCP Server on http://127.0.0.1:8004/mcp")
    uvicorn.run(app, host="127.0.0.1", port=8004)
