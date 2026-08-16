"""
main.py
End-to-end demo of the HCIE (Healthcare Context Intelligence Engine) pipeline:

    raw text --> IntentParser --> [discovery agents run concurrently]
              --> DiscoveryResult --> Planner --> ExecutionPlanModel

Run:
    python3 main.py
    python3 main.py "Patient P-1001 has crushing chest pain and is sweating, lat 10.02 lon 76.30"
"""

import asyncio
import sys

from engine.intent.intent_parser import parse_intent
from engine.discovery.hospital_discovery_agent import HospitalDiscoveryAgent
from engine.discovery.doctor_discovery_agent import DoctorDiscoveryAgent
from engine.discovery.maps_discovery_agent import MapsDiscoveryAgent
from engine.discovery.contact_discovery_agent import ContactDiscoveryAgent
from engine.discovery.patient_discovery_agent import PatientDiscoveryAgent
from engine.planning.planner import Planner
from engine.validation.explanation_generator import generate_explanation

from schemas.models import DiscoveryResult, EmergencyContact


DEFAULT_INPUT = (
    "Patient P-1001 has crushing chest pain radiating to left arm, sweating heavily, "
    "lat 10.02 lon 76.30. Need the nearest hospital and a cardiologist urgently."
)


async def run_discovery(intent) -> DiscoveryResult:
    """Fan out to all discovery agents concurrently, then aggregate results."""
    lat = (intent.location or {}).get("lat", 10.015)
    lon = (intent.location or {}).get("lon", 76.340)
    is_critical = intent.urgency.value == "critical"

    hospital_agent = HospitalDiscoveryAgent()
    doctor_agent = DoctorDiscoveryAgent()
    maps_agent = MapsDiscoveryAgent()
    contact_agent = ContactDiscoveryAgent()
    patient_agent = PatientDiscoveryAgent()

    hospitals_task = hospital_agent.discover(
        lat=lat, lon=lon, emergency_type=intent.emergency_type, is_emergency=is_critical
    )
    doctors_task = doctor_agent.discover(emergency_type=intent.emergency_type)
    location_task = maps_agent.discover(lat=lat, lon=lon, is_emergency=is_critical)
    contacts_task = contact_agent.discover(patient_id=intent.patient_id, is_emergency=is_critical)
    patient_task = (
        patient_agent.discover(patient_id=intent.patient_id, is_emergency=is_critical)
        if intent.patient_id
        else asyncio.sleep(0, result=None)
    )

    hospitals, doctors, location, contact_bundle, patient = await asyncio.gather(
        hospitals_task, doctors_task, location_task, contacts_task, patient_task
    )

    # Point doctor discovery at the top-ranked hospital, and re-run for a
    # tighter match once we know which hospital we're headed to.
    if hospitals:
        doctors = await doctor_agent.discover(
            emergency_type=intent.emergency_type, hospital_id=hospitals[0].hospital_id
        ) or doctors

    contacts = [
        EmergencyContact(**c) for c in contact_bundle.get("patient_contacts", [])
    ]

    return DiscoveryResult(
        session_id=intent.session_id,
        hospitals=hospitals,
        doctors=doctors,
        contacts=contacts,
        patient=patient,
        location=location,
        metadata={"emergency_services": contact_bundle.get("emergency_services", {})},
    )


async def main(raw_input: str):
    # 1. Parse free-text into a structured EmergencyIntent
    intent = parse_intent(raw_input)

    print("=" * 78)
    print("1) INTENT")
    print("=" * 78)
    print(f"  type:      {intent.emergency_type.value}")
    print(f"  urgency:   {intent.urgency.value}")
    print(f"  goals:     {[g.value for g in intent.goals]}")
    print(f"  patient:   {intent.patient_id}")
    print(f"  location:  {intent.location}")
    print(f"  symptoms:  {intent.symptoms}")

    # 2. Run all discovery agents concurrently
    discovery = await run_discovery(intent)

    print("\n" + "=" * 78)
    print("2) DISCOVERY")
    print("=" * 78)
    print(f"  hospitals found: {len(discovery.hospitals)}")
    for h in discovery.hospitals[:3]:
        print(f"    - {h.name} ({h.distance_km} km, score={h.ranking_score}, wait={h.estimated_wait_min}m)")
    print(f"  doctors found:   {len(discovery.doctors)}")
    for d in discovery.doctors[:3]:
        print(f"    - {d.name} ({d.specialty}), available={d.available}")
    if discovery.patient:
        print(f"  patient:         {discovery.patient.name}, age {discovery.patient.age}, risks={discovery.patient.risk_flags}")
    print(f"  contacts found:  {len(discovery.contacts)}")
    if discovery.location:
        print(f"  location:        {discovery.location.address}")

    # 3. Build a dependency-ordered execution plan
    planner = Planner()
    plan = planner.build_plan(intent=intent, discovery=discovery)

    print("\n" + "=" * 78)
    print("3) EXECUTION PLAN")
    print("=" * 78)
    print(f"  {planner.describe_plan(plan)}")
    for i, task in enumerate(plan.tasks, 1):
        approval = " [requires approval]" if task.requires_approval else ""
        print(f"  {i}. {task.name} (tool={task.tool}, priority={task.priority.value}){approval}")

    # 4. Human-readable explanation
    explanation = generate_explanation(
        raw_input=intent.raw_input,
        emergency_type=intent.emergency_type,
        urgency=intent.urgency,
        goals=intent.goals,
        patient_id=intent.patient_id,
    )
    print("\n" + "=" * 78)
    print("4) EXPLANATION")
    print("=" * 78)
    print(f"  {explanation}")


if __name__ == "__main__":
    text = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else DEFAULT_INPUT
    asyncio.run(main(text))
