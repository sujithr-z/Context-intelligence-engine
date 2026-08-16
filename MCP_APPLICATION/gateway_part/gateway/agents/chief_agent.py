"""
agents/chief_agent.py

Chief Agent — coordinates the end-to-end HCIE workflow and enforces guardrails
(this is the single place cross-cutting policy is enforced, independent of any
one engine layer), per Section 8 of the HCIE v0.3.1 blueprint.

Pipeline (Section 4, "Core Workflow (Optimized)"):

    Intent Understanding (6.1)
        -> Planning (6.2)
        -> Knowledge Discovery (6.3) — patient+history, hospital+doctor,
           contact, and maps run CONCURRENTLY (Section 12.2)
        -> Hybrid Retrieval & Re-ranking (6.4)
        -> Context Graph Construction + Priority Inference (6.5)
        -> Plan (Prompt) Building (6.6)
        -> Validation (6.7)
        -> returned to the gateway for the Human Approval Gate

This module is engine-layer-free by design (the zip only ships gateway/), so
each "layer" below is a plain function rather than its own package — the
responsibilities and algorithms match the blueprint 1:1, just collapsed into
one file for a runnable MVP slice.
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from typing import Any, Dict, List, Optional

from agents.mock_data import (
    DOCTORS,
    EMERGENCY_CONTACTS,
    HOSPITALS,
    PATIENTS,
    SYMPTOM_DEPARTMENT_MAP,
)

# ==============================================================================
# 6.1 Intent Understanding
# ==============================================================================

SYMPTOM_KEYWORDS = {
    "chest pain": "chest_pain",
    "chest-pain": "chest_pain",
    "breathless": "difficulty_breathing",
    "difficulty breathing": "difficulty_breathing",
    "short of breath": "difficulty_breathing",
    "sweating": "sweating",
    "unconscious": "unconscious",
    "unresponsive": "unconscious",
    "bleeding": "bleeding",
    "fracture": "fracture",
    "broken": "fracture",
    "fever": "high_fever",
}

CARDIAC = {"chest_pain", "difficulty_breathing", "sweating"}
TRAUMA = {"bleeding", "fracture"}


def extract_intent(raw_input: str, patient_id: Optional[str], location: Optional[str]) -> Dict[str, Any]:
    """intent_classifier.py + intent_parser.py + goal_extractor.py, collapsed.

    Converts free text into structured, machine-operable intent. severity_hint
    is a coarse, rules-based urgency signal (NOT a diagnosis) used only to
    prioritize retrieval and planning order downstream.
    """
    text = (raw_input or "").lower()
    symptoms: List[str] = []
    for phrase, tag in SYMPTOM_KEYWORDS.items():
        if phrase in text and tag not in symptoms:
            symptoms.append(tag)

    symptom_set = set(symptoms)
    if symptom_set & CARDIAC:
        emergency_type = "cardiac_suspected"
    elif symptom_set & TRAUMA:
        emergency_type = "trauma_suspected"
    elif symptoms:
        emergency_type = "medical_general"
    else:
        emergency_type = "unclassified"

    severity_hint = "high" if ("unconscious" in symptom_set or len(symptom_set) >= 3) else \
        ("medium" if symptoms else "low")

    return {
        "task": "emergency_orchestration",
        "emergency_type": emergency_type,
        "patient_name": patient_id,
        "symptoms": symptoms,
        "location": location or "unknown",
        "severity_hint": severity_hint,
    }


# ==============================================================================
# 6.3 Knowledge Discovery — five single-responsibility agents, dispatched
# concurrently by Planning (Section 12.2: asyncio.gather, not a chain)
# ==============================================================================

async def patient_discovery_agent(patient_name: Optional[str]) -> Dict[str, Any]:
    await asyncio.sleep(0.02)  # simulated MCP round trip
    key = (patient_name or "default").strip().lower()
    return PATIENTS.get(key, PATIENTS["default"])


async def hospital_doctor_discovery_agent(symptoms: List[str]) -> List[Dict[str, Any]]:
    await asyncio.sleep(0.03)
    relevant_departments = set()
    for symptom in symptoms:
        relevant_departments.update(SYMPTOM_DEPARTMENT_MAP.get(symptom, []))

    candidates = []
    for hospital in HOSPITALS:
        dept_match = len(relevant_departments & set(hospital["departments"])) / max(len(relevant_departments), 1)
        candidates.append({**hospital, "department_match": dept_match,
                            "doctors": DOCTORS.get(hospital["hospital_id"], [])})
    return candidates


async def contact_discovery_agent(patient_name: Optional[str]) -> List[Dict[str, Any]]:
    await asyncio.sleep(0.01)
    key = (patient_name or "default").strip().lower()
    return EMERGENCY_CONTACTS.get(key, EMERGENCY_CONTACTS["default"])


async def maps_discovery_agent(location: Optional[str]) -> Dict[str, Any]:
    await asyncio.sleep(0.02)
    return {"resolved_location": location or "unknown", "lat": 9.9816, "lng": 76.2999}


async def discover_context(intent: Dict[str, Any]) -> Dict[str, Any]:
    """engine/planning + engine/discovery, Section 12.2.

    The four independent lookups have no dependency on each other; only
    ranking depends on their combined output, so they run concurrently.
    """
    patient, hospitals, contacts, maps_info = await asyncio.gather(
        patient_discovery_agent(intent.get("patient_name")),
        hospital_doctor_discovery_agent(intent.get("symptoms", [])),
        contact_discovery_agent(intent.get("patient_name")),
        maps_discovery_agent(intent.get("location")),
    )
    return {"patient": patient, "hospitals": hospitals, "contacts": contacts, "maps": maps_info}


# ==============================================================================
# 6.4 Retrieval and Re-ranking — Context Intelligence Score (Section 12.1)
# ==============================================================================

def context_intelligence_score(item: Dict[str, Any], has_heart_history: bool) -> float:
    semantic_similarity = item.get("department_match", 0.0)
    proximity_score = max(0.0, 1.0 - (item.get("distance_km", 10.0) / 10.0))
    department_match = 1.0 if (has_heart_history and "Cardiology" in item.get("departments", [])) else \
        item.get("department_match", 0.0)
    resource_availability = 1.0 if item.get("ambulance_available") else 0.4
    rating = item.get("rating", 0.0) / 5.0
    freshness = item.get("freshness", 0.5)

    return (
        0.35 * semantic_similarity +
        0.25 * proximity_score +
        0.20 * department_match +
        0.10 * resource_availability +
        0.05 * rating +
        0.05 * freshness
    )


def hybrid_retrieve(hospitals: List[Dict[str, Any]], has_heart_history: bool, k: int = 10) -> List[Dict[str, Any]]:
    scored = [
        {**h, "rerank_score": round(context_intelligence_score(h, has_heart_history), 4)}
        for h in hospitals
    ]
    scored.sort(key=lambda h: h["rerank_score"], reverse=True)
    return scored[:k]


# ==============================================================================
# 6.5 Context Intelligence — Context Graph + Priority Inference (Section 12.3)
# ==============================================================================

def build_context_graph(intent: Dict[str, Any], discovery: Dict[str, Any],
                         ranked_hospitals: List[Dict[str, Any]]) -> Dict[str, Any]:
    patient = discovery["patient"]
    top_hospital = ranked_hospitals[0] if ranked_hospitals else None
    contacts = discovery["contacts"]

    nodes = [
        {"node_id": f"patient:{patient.get('patient_id')}", "node_type": "Patient",
         "attributes": {"name": patient.get("name"), "chronic_conditions": patient.get("chronic_conditions", [])}},
    ]
    edges = []
    for symptom in intent["symptoms"]:
        nodes.append({"node_id": f"symptom:{symptom}", "node_type": "Symptom", "attributes": {}})
        edges.append({"from": f"patient:{patient.get('patient_id')}", "to": f"symptom:{symptom}", "edge_type": "has_symptom"})
    for condition in patient.get("chronic_conditions", []):
        nodes.append({"node_id": f"history:{condition}", "node_type": "History", "attributes": {}})
        edges.append({"from": f"patient:{patient.get('patient_id')}", "to": f"history:{condition}", "edge_type": "has_history"})

    for hospital in ranked_hospitals:
        node_id = f"hospital:{hospital['hospital_id']}"
        nodes.append({
            "node_id": node_id, "node_type": "Hospital",
            "attributes": {
                "departments": hospital["departments"], "distance_km": hospital["distance_km"],
                "ambulance_available": hospital["ambulance_available"], "rerank_score": hospital["rerank_score"],
            },
        })
        edges.append({"from": f"patient:{patient.get('patient_id')}", "to": node_id, "edge_type": "nearest_to"})
        for doctor in hospital.get("doctors", []):
            doc_id = f"doctor:{doctor['doctor_id']}"
            nodes.append({"node_id": doc_id, "node_type": "Doctor", "attributes": doctor})
            edges.append({"from": node_id, "to": doc_id, "edge_type": "staffed_by"})

    for contact in contacts:
        contact_id = f"contact:{contact.get('contact_id', 'unknown')}"
        nodes.append({"node_id": contact_id, "node_type": "EmergencyContact", "attributes": contact})
        edges.append({"from": f"patient:{patient.get('patient_id')}", "to": contact_id, "edge_type": "notifies"})

    if top_hospital:
        edges.append({"from": f"patient:{patient.get('patient_id')}",
                       "to": f"hospital:{top_hospital['hospital_id']}", "edge_type": "routed_to"})

    return {"nodes": nodes, "edges": edges}


def infer_priority_resources(intent: Dict[str, Any], discovery: Dict[str, Any],
                              ranked_hospitals: List[Dict[str, Any]]) -> List[str]:
    priorities = []
    symptoms = set(intent["symptoms"])
    has_heart_history = "heart_disease" in discovery["patient"].get("chronic_conditions", [])

    if "chest_pain" in symptoms and has_heart_history:
        priorities.append("cardiology_priority")
    if "unconscious" in symptoms:
        priorities.append("icu_priority")
    if not any(h.get("ambulance_available") for h in ranked_hospitals):
        priorities.append("self_transport_flag")
    return priorities


# ==============================================================================
# 6.6 Generation — Plan Building (Section 12.4, Section 11 Execution Plan shape)
# ==============================================================================

def build_plan(intent: Dict[str, Any], discovery: Dict[str, Any],
                ranked_hospitals: List[Dict[str, Any]], priorities: List[str]) -> Dict[str, Any]:
    plan_id = str(uuid.uuid4())
    case_id = str(uuid.uuid4())

    top_hospital = ranked_hospitals[0] if ranked_hospitals else None
    contacts = discovery["contacts"]
    primary_contact = next((c for c in contacts if c.get("is_primary")), contacts[0] if contacts else None)
    available_doctor = None
    if top_hospital:
        available_doctor = next((d for d in top_hospital.get("doctors", []) if d.get("available")), None)

    steps: List[Dict[str, Any]] = []
    order = 1
    severity_hint = intent["severity_hint"]

    if top_hospital and (severity_hint in ("high",) or "icu_priority" in priorities):
        steps.append({"order": order, "action": "call_ambulance",
                       "target": f"hospital:{top_hospital['hospital_id']}"})
        order += 1

    if primary_contact:
        steps.append({"order": order, "action": "notify_family",
                       "target": f"contact:{primary_contact.get('contact_id', 'unknown')}"})
        order += 1

    if top_hospital:
        steps.append({"order": order, "action": "navigate",
                       "target": f"hospital:{top_hospital['hospital_id']}"})
        order += 1
        steps.append({"order": order, "action": "share_patient_summary",
                       "target": f"hospital:{top_hospital['hospital_id']}"})
        order += 1

    if available_doctor:
        steps.append({"order": order, "action": "connect_physician",
                       "target": f"doctor:{available_doctor['doctor_id']}"})
        order += 1

    explanation = _build_explanation(top_hospital, priorities)

    return {
        "plan_id": plan_id,
        "case_id": case_id,
        "steps": steps,
        "requires_human_approval": True,
        "explanation": explanation,
    }


_DIAGNOSTIC_TERMS = (
    "diagnos", "prescri", "dosage", "administer", "you have", "treatment plan", "take ",
)


def _build_explanation(top_hospital: Optional[Dict[str, Any]], priorities: List[str]) -> str:
    if not top_hospital:
        return "No suitable hospital candidate was found for the given criteria."
    depts = " + ".join(top_hospital["departments"])
    reason = f"{top_hospital['name']} selected for {depts} availability and shortest distance " \
             f"({top_hospital['distance_km']} km)."
    if top_hospital.get("ambulance_available"):
        reason += " Ambulance dispatch is available at this facility."
    if priorities:
        reason += f" Priority flags: {', '.join(priorities)}."
    return reason


# ==============================================================================
# 6.7 Validation — schema / safety / completeness (Section 15 metrics)
# ==============================================================================

def validate_plan(plan: Dict[str, Any], discovery: Dict[str, Any]) -> Dict[str, Any]:
    issues: List[str] = []

    # Safety: reject any diagnostic/dosing language in the generated explanation.
    lowered = plan["explanation"].lower()
    if any(term in lowered for term in _DIAGNOSTIC_TERMS):
        issues.append("safety_checker: explanation contains diagnostic/dosing language")

    # Completeness: plan should address ambulance/hospital, family notification, doctor connection
    # where the underlying resources actually exist.
    actions = {s["action"] for s in plan["steps"]}
    if discovery["contacts"] and "notify_family" not in actions:
        issues.append("plan_validator: emergency contact exists but is not notified")

    # Referenced entities must be verified/retrieved (schema check placeholder).
    if not plan["steps"]:
        issues.append("plan_validator: plan has no executable steps")

    return {"valid": len(issues) == 0, "issues": issues}


# ==============================================================================
# Chief Agent
# ==============================================================================

class ChiefAgent:
    """Coordinates the end-to-end workflow, enforces guardrails and the
    approval gate (Section 8). This is a thin orchestrator over the plain
    functions above — it carries no engine logic of its own on purpose, so
    the approval-gate boundary (see agents/execution_agent.py) stays easy
    to audit.
    """

    def __init__(self, mock_mode: bool = True):
        self.mock_mode = mock_mode

    async def run(self, raw_input: str, patient_id: Optional[str] = None,
                  location: Optional[str] = None, session_id: Optional[str] = None) -> Dict[str, Any]:
        start = time.time()

        intent = extract_intent(raw_input, patient_id, location)
        discovery = await discover_context(intent)

        has_heart_history = "heart_disease" in discovery["patient"].get("chronic_conditions", [])
        ranked_hospitals = hybrid_retrieve(discovery["hospitals"], has_heart_history)

        context_graph = build_context_graph(intent, discovery, ranked_hospitals)
        priorities = infer_priority_resources(intent, discovery, ranked_hospitals)

        plan = build_plan(intent, discovery, ranked_hospitals, priorities)
        validation = validate_plan(plan, discovery)

        return {
            "session_id": session_id,
            "intent": intent,
            "discovery_summary": {
                "patient": discovery["patient"].get("name"),
                "hospitals_considered": len(discovery["hospitals"]),
                "top_hospital": ranked_hospitals[0]["name"] if ranked_hospitals else None,
                "contacts_found": len(discovery["contacts"]),
            },
            "context_graph": context_graph,
            "priorities": priorities,
            "plan": plan,
            "validation": validation,
            "latency_ms": round((time.time() - start) * 1000, 2),
        }
