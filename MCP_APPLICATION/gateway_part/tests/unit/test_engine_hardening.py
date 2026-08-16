import pytest

from engine.content.context_graph import ContextGraph
from engine.content.graph_schema import EdgeType, NodeType
from engine.validation.explanation_generator import generate_explanation
from gateway.auth import AuthSettings
from gateway.cache import InMemoryCache, generate_cache_key
from gateway.registry import ServiceRegistry
from schemas.models import EmergencyGoal, EmergencyType, UrgencyLevel


def test_context_graph_supports_basic_linked_entities():
    graph = ContextGraph()

    patient_id = graph.add_node(NodeType.PATIENT, {"patient_id": "P-0001", "name": "Asha"})
    hospital_id = graph.add_node(NodeType.HOSPITAL, {"hospital_id": "H-001", "name": "City General"})

    edge_id = graph.add_edge(patient_id, hospital_id, EdgeType.TREATED_AT, weight=1.0)

    assert edge_id is not None
    assert graph.validate() is True
    assert any(node.attributes.get("hospital_id") == "H-001" for node in graph.get_neighbors(patient_id))


def test_generate_explanation_is_useful_for_missing_context():
    explanation = generate_explanation(
        raw_input="Patient has chest pain and is sweating",
        emergency_type=EmergencyType.CARDIAC,
        urgency=UrgencyLevel.CRITICAL,
        goals=[EmergencyGoal.FIND_HOSPITAL, EmergencyGoal.DISPATCH_AMBULANCE],
    )

    assert "cardiac" in explanation.lower()
    assert "critical" in explanation.lower()
    assert "hospital" in explanation.lower() or "ambulance" in explanation.lower()


def test_gateway_components_import_and_work_without_structlog():
    registry = ServiceRegistry()
    assert registry.get_server("missing") is None

    cache = InMemoryCache(max_size=4, default_ttl=1)
    key = generate_cache_key("hospital.search", {"city": "Kochi", "type": "emergency"})
    assert key

    settings = AuthSettings()
    assert settings.enable_mock_auth is True
