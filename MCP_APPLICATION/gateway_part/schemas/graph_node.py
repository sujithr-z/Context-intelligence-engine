"""
HCIE Context Graph Schema
Defines the Unified Context Graph (UCG) - the semantic memory substrate of the 
Healthcare Context Intelligence Engine (HCIE). Transforms isolated retrieval 
results into a connected network of entities and relationships.

Design Principles:
- Graph-Oriented Modeling: Capture semantics through explicit relationships.
- Strong Typing: Use enums and validated models instead of raw dictionaries.
- Validation First: Ensure graph integrity (referential integrity, no invalid self-loops).
- Framework Independence: Free of HTTP, databases, and MCP transport concerns.
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


# =============================================================================
# Enumerations
# =============================================================================

class NodeType(str, Enum):
    """Allowed types for graph nodes."""
    PATIENT = "patient"
    SYMPTOM = "symptom"
    HOSPITAL = "hospital"
    DOCTOR = "doctor"
    EMERGENCY_CONTACT = "emergency_contact"
    AMBULANCE = "ambulance"
    LOCATION = "location"
    MEDICATION = "medication"
    INSURANCE_PROVIDER = "insurance_provider"
    EMERGENCY_SERVICE = "emergency_service"
    UNKNOWN = "unknown"


class RelationshipType(str, Enum):
    """Allowed types for graph edges."""
    HAS_SYMPTOM = "has_symptom"
    LOCATED_AT = "located_at"
    NEAREST_TO = "nearest_to"
    TREATS = "treats"
    CONTACT_OF = "contact_of"
    REQUIRES = "requires"
    AVAILABLE_AT = "available_at"
    CONNECTED_TO = "connected_to"
    REFERRED_BY = "referred_by"
    HAS_SPECIALTY = "has_specialty"
    TRANSPORTS_TO = "transports_to"
    UNKNOWN = "unknown"


# =============================================================================
# Metadata & Provenance
# =============================================================================

class Provenance(BaseModel):
    """Tracks the origin and confidence of a discovered entity."""
    source: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class NodeMetadata(BaseModel):
    """Domain-specific attributes and provenance for a node."""
    provenance: Optional[Provenance] = None
    attributes: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# =============================================================================
# Graph Building Blocks
# =============================================================================

class GraphNode(BaseModel):
    """Represents a single entity in the Context Graph."""
    node_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    node_type: NodeType
    label: str
    metadata: NodeMetadata = Field(default_factory=NodeMetadata)


class GraphEdge(BaseModel):
    """Represents a relationship between two nodes."""
    edge_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source_node_id: str
    target_node_id: str
    relationship_type: RelationshipType
    weight: float = Field(default=1.0, ge=0.0)
    metadata: Dict[str, Any] = Field(default_factory=dict)


# =============================================================================
# Top-Level Context Graph
# =============================================================================

class ContextGraph(BaseModel):
    """
    The Unified Context Graph (UCG).
    Aggregates nodes and edges into a single, validated semantic memory object.
    """
    graph_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    nodes: List[GraphNode] = Field(default_factory=list)
    edges: List[GraphEdge] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_graph_consistency(self) -> "ContextGraph":
        """
        Enforces referential integrity and structural rules.
        - Ensures no duplicate node or edge IDs.
        - Ensures edges only reference existing nodes.
        - Prevents invalid self-loops.
        """
        node_ids = {node.node_id for node in self.nodes}
        
        if len(node_ids) != len(self.nodes):
            raise ValueError("Duplicate node_id found in ContextGraph.")
            
        edge_ids = {edge.edge_id for edge in self.edges}
        if len(edge_ids) != len(self.edges):
            raise ValueError("Duplicate edge_id found in ContextGraph.")
            
        for edge in self.edges:
            if edge.source_node_id == edge.target_node_id:
                raise ValueError(
                    f"Invalid self-loop detected for node {edge.source_node_id} in edge {edge.edge_id}."
                )
                
            if edge.source_node_id not in node_ids:
                raise ValueError(f"Source node {edge.source_node_id} not found in graph nodes.")
            if edge.target_node_id not in node_ids:
                raise ValueError(f"Target node {edge.target_node_id} not found in graph nodes.")
                
        return self