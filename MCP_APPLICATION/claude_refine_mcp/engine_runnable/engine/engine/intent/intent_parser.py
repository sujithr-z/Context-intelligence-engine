"""
engine/intent/intent_parser.py
Main entry point for the Intent Layer.

Combines IntentClassifier + GoalExtractor to produce a fully structured
EmergencyIntent from raw user input.
"""

import re
import uuid
from typing import Any, Dict, List, Optional

from schemas.models import EmergencyIntent, EmergencyType, UrgencyLevel, EmergencyGoal
from engine.intent.intent_classifier import classify_emergency
from engine.intent.goal_extractor import extract_goals


# Regex pattern for lat/lon extraction from text
_LAT_LON_PATTERN = re.compile(r"(?:lat(?:itude)?[=:\s]+)?(-?\d+\.\d+)[,\s]+(?:lon(?:gitude)?[=:\s]+)?(-?\d+\.\d+)")

# Regex for patient ID extraction
_PATIENT_ID_PATTERN = re.compile(r"\bP-\d{4}\b", re.IGNORECASE)


class IntentParser:
    """
    Parses raw user input into a structured EmergencyIntent.
    Orchestrates: classify → extract_goals → build EmergencyIntent.
    """

    def parse(
        self,
        raw_input: str,
        patient_id: Optional[str] = None,
        location: Optional[Dict[str, float]] = None,
        session_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> EmergencyIntent:
        """
        Parse raw input into a structured EmergencyIntent.

        Args:
            raw_input:  Free-form user text (e.g., "Patient has chest pain and sweating")
            patient_id: Optional known patient ID
            location:   Optional dict {"lat": float, "lon": float}
            session_id: Optional session ID (generates one if missing)
            metadata:   Optional extra metadata

        Returns:
            EmergencyIntent with type, urgency, goals, patient_id, location, symptoms
        """
        # 1. Classify emergency type and urgency
        emergency_type, urgency, confidence = classify_emergency(raw_input)

        # 2. Extract patient ID from text if not provided
        if not patient_id:
            match = _PATIENT_ID_PATTERN.search(raw_input)
            if match:
                patient_id = match.group(0).upper()

        # 3. Extract location from text if not provided
        if not location:
            loc_match = _LAT_LON_PATTERN.search(raw_input)
            if loc_match:
                location = {
                    "lat": float(loc_match.group(1)),
                    "lon": float(loc_match.group(2)),
                }

        # 4. Extract symptoms (simple: nouns and adjectives after keywords)
        symptoms = self._extract_symptoms(raw_input, emergency_type)

        # 5. Extract goals
        goals = extract_goals(
            raw_input=raw_input,
            emergency_type=emergency_type,
            urgency=urgency,
            patient_id=patient_id,
        )

        return EmergencyIntent(
            session_id=session_id or str(uuid.uuid4()),
            raw_input=raw_input,
            emergency_type=emergency_type,
            urgency=urgency,
            goals=goals,
            patient_id=patient_id,
            location=location,
            symptoms=symptoms,
            metadata={
                "classifier_confidence": confidence,
                **(metadata or {}),
            },
        )

    def _extract_symptoms(self, text: str, emergency_type: EmergencyType) -> List[str]:
        """Extract symptom keywords from raw text."""
        # Symptom indicator words
        symptom_indicators = [
            "pain", "bleeding", "sweat", "dizzy", "nausea", "vomit",
            "fever", "cough", "breathless", "unconscious", "confused",
            "paralysis", "weakness", "numbness", "palpitation", "chest",
            "headache", "seizure", "tremor", "rash",
        ]
        text_lower = text.lower()
        found = [word for word in symptom_indicators if word in text_lower]

        # Add emergency-type-specific symptom hints
        type_hints = {
            EmergencyType.CARDIAC:     ["chest pain", "crushing"],
            EmergencyType.STROKE:      ["facial droop", "arm weakness", "speech"],
            EmergencyType.TRAUMA:      ["injury", "bleeding", "fracture"],
            EmergencyType.RESPIRATORY: ["breathing", "wheeze", "cyanosis"],
        }
        for hint in type_hints.get(emergency_type, []):
            if hint in text_lower and hint not in found:
                found.append(hint)

        return found[:10]  # Cap at 10 symptoms to stay token-efficient


# Module-level singleton
_parser = IntentParser()

def parse_intent(
    raw_input: str,
    patient_id: Optional[str] = None,
    location: Optional[Dict[str, float]] = None,
    session_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> EmergencyIntent:
    """Convenience function for parsing emergency intent."""
    return _parser.parse(
        raw_input=raw_input,
        patient_id=patient_id,
        location=location,
        session_id=session_id,
        metadata=metadata,
    )
