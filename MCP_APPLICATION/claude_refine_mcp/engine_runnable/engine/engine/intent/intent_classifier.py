"""
engine/intent/intent_classifier.py
Classifies emergency type and urgency from raw text input.
Uses keyword matching against the taxonomy (no LLM required — token-efficient).
"""

import re
from typing import Dict, List, Tuple
from schemas.models import EmergencyType, UrgencyLevel
from engine.intent.emergency_type_taxonomy import TAXONOMY, get_default_urgency


# Urgency modifier keywords
URGENCY_BOOSTERS = {
    "critical": {"not breathing", "no pulse", "cardiac arrest", "unresponsive",
                 "unconscious", "life threatening", "dying", "code blue"},
    "high":     {"severe", "extreme", "intense", "heavy bleeding",
                 "losing consciousness", "can't breathe", "stroke symptoms"},
    "medium":   {"moderate", "pain", "injured", "hurt", "sick"},
    "low":      {"mild", "minor", "slight", "discomfort"},
}


class IntentClassifier:
    """
    Keyword-based emergency intent classifier.
    Scores each emergency type based on keyword overlap with raw input.
    Falls back to GENERAL for unknown inputs.
    """

    def __init__(self):
        # Pre-compile lowercase keyword sets
        self._keyword_index: Dict[EmergencyType, List[str]] = {
            et: list(info["keywords"])
            for et, info in TAXONOMY.items()
        }

    def classify(self, raw_input: str) -> Tuple[EmergencyType, UrgencyLevel, float]:
        """
        Classify the raw input text.

        Returns:
            (EmergencyType, UrgencyLevel, confidence_score)
        """
        text = raw_input.lower().strip()
        scores: Dict[EmergencyType, float] = {}

        for emergency_type, keywords in self._keyword_index.items():
            score = 0.0
            for keyword in keywords:
                if keyword in text:
                    # Longer keywords are more specific → higher weight
                    weight = 1.0 + (len(keyword.split()) - 1) * 0.5
                    score += weight
            scores[emergency_type] = score

        # Remove UNKNOWN / GENERAL if any typed keyword matched
        non_general = {et: s for et, s in scores.items()
                       if et not in (EmergencyType.GENERAL, EmergencyType.UNKNOWN) and s > 0}

        if non_general:
            best_type = max(non_general, key=lambda k: non_general[k])
            confidence = non_general[best_type]
        else:
            best_type = EmergencyType.GENERAL
            confidence = 0.0

        urgency = self._infer_urgency(text, best_type)
        return best_type, urgency, round(confidence, 2)

    def _infer_urgency(self, text: str, emergency_type: EmergencyType) -> UrgencyLevel:
        """Infer urgency from text signals."""
        # Check boosters
        for level_str, keywords in URGENCY_BOOSTERS.items():
            for kw in keywords:
                if kw in text:
                    return UrgencyLevel(level_str)

        # Default from taxonomy
        return get_default_urgency(emergency_type)


# Module-level singleton
_classifier = IntentClassifier()

def classify_emergency(raw_input: str) -> Tuple[EmergencyType, UrgencyLevel, float]:
    """Convenience function for classifying emergency from raw text."""
    return _classifier.classify(raw_input)
