"""
engine/intent/emergency_type_taxonomy.py
Keyword-based taxonomy for emergency type classification.
"""

from typing import Dict, List, Set
from schemas.models import EmergencyType, UrgencyLevel

# Keyword sets for each emergency type
TAXONOMY: Dict[EmergencyType, Dict] = {
    EmergencyType.CARDIAC: {
        "keywords": {
            "chest pain", "heart attack", "myocardial", "cardiac arrest",
            "angina", "palpitation", "heart failure", "ventricular",
            "stemi", "nstemi", "arrhythmia", "bradycardia", "tachycardia",
            "crushing chest", "left arm pain", "jaw pain", "sweating chest",
        },
        "icd_prefixes": ["I20", "I21", "I22", "I46", "I47", "I48", "I49"],
        "default_urgency": UrgencyLevel.CRITICAL,
        "required_capabilities": ["cardiac_cath", "cardiac_surgery"],
    },
    EmergencyType.STROKE: {
        "keywords": {
            "stroke", "facial droop", "face drooping", "arm weakness",
            "slurred speech", "sudden confusion", "vision loss",
            "sudden headache", "tia", "transient ischemic", "paralysis",
            "numbness", "aphasia", "dysarthria", "hemiplegia",
        },
        "icd_prefixes": ["I60", "I61", "I62", "I63", "I64", "G45"],
        "default_urgency": UrgencyLevel.CRITICAL,
        "required_capabilities": ["stroke_center", "neurosurgery"],
    },
    EmergencyType.TRAUMA: {
        "keywords": {
            "accident", "trauma", "injury", "fracture", "bleeding",
            "wound", "stab", "gunshot", "fall", "crash", "collision",
            "laceration", "crush injury", "head injury", "burn",
            "polytrauma", "hit by vehicle", "penetrating",
        },
        "icd_prefixes": ["S", "T14", "T79"],
        "default_urgency": UrgencyLevel.HIGH,
        "required_capabilities": ["trauma", "general_surgery"],
    },
    EmergencyType.PEDIATRIC: {
        "keywords": {
            "child", "baby", "infant", "toddler", "newborn", "pediatric",
            "neonatal", "choking child", "febrile seizure", "croup",
            "child fever", "child breathing difficulty", "baby not breathing",
        },
        "icd_prefixes": ["P", "Q"],
        "default_urgency": UrgencyLevel.HIGH,
        "required_capabilities": ["pediatric_emergency", "neonatology"],
    },
    EmergencyType.RESPIRATORY: {
        "keywords": {
            "breathing difficulty", "shortness of breath", "dyspnea",
            "asthma attack", "anaphylaxis", "choking", "drowning",
            "respiratory failure", "pneumonia", "pulmonary embolism",
            "can't breathe", "wheezing", "stridor", "cyanosis",
        },
        "icd_prefixes": ["J", "J18", "I26"],
        "default_urgency": UrgencyLevel.HIGH,
        "required_capabilities": ["icu", "emergency"],
    },
    EmergencyType.POISONING: {
        "keywords": {
            "poisoning", "overdose", "drug overdose", "toxic",
            "ingested", "swallowed", "carbon monoxide", "pesticide",
            "suicide attempt", "medication overdose", "alcohol poisoning",
        },
        "icd_prefixes": ["T36", "T37", "T38", "T39", "T40", "T41", "T42"],
        "default_urgency": UrgencyLevel.HIGH,
        "required_capabilities": ["general_medicine", "icu"],
    },
    EmergencyType.PSYCHIATRIC: {
        "keywords": {
            "psychiatric", "mental health crisis", "suicide", "self harm",
            "schizophrenia episode", "psychosis", "violent behavior",
            "agitation", "delusion", "hallucination",
        },
        "icd_prefixes": ["F"],
        "default_urgency": UrgencyLevel.MEDIUM,
        "required_capabilities": ["psychiatry", "general_medicine"],
    },
    EmergencyType.OBSTETRIC: {
        "keywords": {
            "labor", "contractions", "delivery", "pregnancy", "obstetric",
            "preeclampsia", "eclampsia", "miscarriage", "placenta",
            "fetal distress", "premature labor", "water broke",
        },
        "icd_prefixes": ["O"],
        "default_urgency": UrgencyLevel.HIGH,
        "required_capabilities": ["obstetrics", "neonatology"],
    },
    EmergencyType.GENERAL: {
        "keywords": {
            "emergency", "urgent", "help", "sick", "unwell",
            "unconscious", "collapsed", "not responding", "pain",
        },
        "icd_prefixes": [],
        "default_urgency": UrgencyLevel.MEDIUM,
        "required_capabilities": ["emergency", "general_medicine"],
    },
}


def get_capabilities_for_type(emergency_type: EmergencyType) -> List[str]:
    """Returns required capabilities for the given emergency type."""
    return TAXONOMY.get(emergency_type, TAXONOMY[EmergencyType.GENERAL]).get("required_capabilities", [])


def get_default_urgency(emergency_type: EmergencyType) -> UrgencyLevel:
    """Returns the default urgency level for the given emergency type."""
    return TAXONOMY.get(emergency_type, TAXONOMY[EmergencyType.GENERAL]).get("default_urgency", UrgencyLevel.MEDIUM)


def get_all_keywords() -> Dict[EmergencyType, Set[str]]:
    """Returns all keyword sets indexed by emergency type."""
    return {et: info["keywords"] for et, info in TAXONOMY.items()}
