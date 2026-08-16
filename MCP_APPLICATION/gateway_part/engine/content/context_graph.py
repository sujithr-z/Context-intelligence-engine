"""
engine/context/context_graph.py
The Dynamic Healthcare Context Graph (DHCG) for the HCIE System.

This module maintains a living knowledge graph representing both clinical entities
and operational execution states. It provides graph traversal, entity resolution,
and validation to serve as the foundational memory structure for the HCIE Engine.
"""

import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

try:
    import structlog
except ImportError:  # pragma: no cover - exercised when structlog is absent
    class _NullLogger:
        def __getattr__(self, _name):
            def _noop(*args, **kwargs):
                return None
            return _noop

    class _StructlogCompat:
        @staticmethod
        def get_logger(*args, **kwargs):
            return _NullLogger()

    structlog = _StructlogCompat()

from pydantic import BaseModel, Field

from .graph_schema import NodeType, EdgeType  # Assuming schema is separated or defined above

logger = structlog.get_logger()

# ==============================================================================
# 1. Core Graph Components (Nodes & Edges)
# ==============================================================================

class ContextNode(BaseModel):
    """Represents an entity in the DHCG."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: NodeType
    attributes: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

class ContextEdge(BaseModel):
    """Represents a relationship between two entities in the DHCG."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source_id: str
    target_id: str
    relationship: EdgeType
    weight: float = Field(default=1.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

# ==============================================================================
# 2. Graph Utilities (Resolver, Validator, Query Engine)
# ==============================================================================

class EntityResolver:
    """
    Handles the merging of duplicate entities based on unique attributes.
    For example, if 'Hospital A' is discovered via Maps and then via Hospital Search,
    they should be merged into a single Node.
    """
    # Define which attributes act as unique identifiers for specific node types
    UNIQUE_KEYS = {
        NodeType.PATIENT: "patient_id",
        NodeType.HOSPITAL: "hospital_id",
        NodeType.DOCTOR: "doctor_id",
        NodeType.LOCATION: "coordinates",
    }

    def find_duplicate(self, nodes: Dict[str, ContextNode], node_type: NodeType, attributes: Dict[str, Any]) -> Optional[str]:
        unique_key = self.UNIQUE_KEYS.get(node_type)
        if not unique_key or unique_key not in attributes:
            return None
            
        target_value = attributes[unique_key]
        for node_id, node in nodes.items():
            if node.type == node_type and node.attributes.get(unique_key) == target_value:
                return node_id
        return None

    def merge_attributes(self, existing: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
        """Deep merges attributes, preferring newer non-null values."""
        merged = dict(existing or {})
        for k, v in (new or {}).items():
            if v is None:
                continue
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k] = self.merge_attributes(merged[k], v)
            else:
                merged[k] = v
        return merged

class GraphValidator:
    """Ensures graph consistency and structural integrity."""
    
    def validate_edge_endpoints(self, nodes: Dict[str, ContextNode], edge: ContextEdge) -> bool:
        if edge.source_id not in nodes:
            logger.error("graph_validation_failed", reason="Missing source node", edge_id=edge.id)
            return False
        if edge.target_id not in nodes:
            logger.error("graph_validation_failed", reason="Missing target node", edge_id=edge.id)
            return False
        return True

class GraphQueryEngine:
    """Provides traversal and pathfinding algorithms over the DHCG."""
    
    def get_neighbors(self, adjacency: Dict[str, List[ContextEdge]], node_id: str, edge_type: Optional[EdgeType] = None) -> List[str]:
        neighbors = []
        for edge in adjacency.get(node_id, []):
            if edge_type and edge.relationship != edge_type:
                continue
            # Determine the other side of the edge
            neighbor_id = edge.target_id if edge.source_id == node_id else edge.source_id
            neighbors.append(neighbor_id)
        return neighbors

    def find_shortest_path(self, adjacency: Dict[str, List[ContextEdge]], start_id: str, end_id: str) -> List[str]:
        """Breadth-First Search (BFS) to find the shortest path between two nodes."""
        if start_id == end_id:
            return [start_id]
            
        queue = deque([[start_id]])
        visited: Set[str] = {start_id}
        
        while queue:
            path = queue.popleft()
            current_node = path[-1]
            
            for neighbor_id in self.get_neighbors(adjacency, current_node):
                if neighbor_id == end_id:
                    return path + [neighbor_id]
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append(path + [neighbor_id])
                    
        return []  # No path found

# ==============================================================================
# 3. The Dynamic Healthcare Context Graph (DHCG) Orchestrator
# ==============================================================================

class ContextGraph:
    """
    The central memory structure for the HCIE session.
    Manages nodes, edges, and provides an interface for the Plan Builder and Compressor.
    """
    def __init__(self):
        self.nodes: Dict[str, ContextNode] = {}
        self.edges: List[ContextEdge] = []
        self.adjacency: Dict[str, List[ContextEdge]] = {}  # For O(1) neighbor lookups
        
        self.resolver = EntityResolver()
        self.validator = GraphValidator()
        self.query_engine = GraphQueryEngine()
        
        self.logger = structlog.get_logger()

    # --- Node Operations ---
    
    def add_node(self, node_type: NodeType, attributes: Dict[str, Any], confidence: float = 1.0) -> str:
        """Adds a node, automatically resolving and merging duplicates."""
        safe_attributes = dict(attributes or {})
        existing_id = self.resolver.find_duplicate(self.nodes, node_type, safe_attributes)
        
        if existing_id:
            # Merge attributes and update confidence
            existing_node = self.nodes[existing_id]
            existing_node.attributes = self.resolver.merge_attributes(existing_node.attributes, safe_attributes)
            existing_node.confidence = max(existing_node.confidence, confidence)
            existing_node.timestamp = datetime.now(timezone.utc)
            self.logger.info("graph_node_merged", node_id=existing_id, type=node_type)
            return existing_id
        
        # Create new node
        new_node = ContextNode(type=node_type, attributes=safe_attributes, confidence=confidence)
        self.nodes[new_node.id] = new_node
        self.adjacency[new_node.id] = []
        self.logger.info("graph_node_added", node_id=new_node.id, type=node_type)
        return new_node.id

    def get_node(self, node_id: str) -> Optional[ContextNode]:
        return self.nodes.get(node_id)

    # --- Edge Operations ---
    
    def add_edge(self, source_id: str, target_id: str, relationship: EdgeType, weight: float = 1.0) -> Optional[str]:
        """Adds a directed edge between two existing nodes."""
        edge_candidate = ContextEdge(source_id=source_id, target_id=target_id, relationship=relationship)
        if not self.validator.validate_edge_endpoints(self.nodes, edge_candidate):
            self.logger.warning("graph_edge_rejected", source_id=source_id, target_id=target_id, relationship=relationship)
            return None
            
        new_edge = ContextEdge(source_id=source_id, target_id=target_id, relationship=relationship, weight=weight)
        self.edges.append(new_edge)
        
        # Update adjacency list (undirected traversal for simplicity in queries)
        self.adjacency.setdefault(source_id, []).append(new_edge)
        self.adjacency.setdefault(target_id, []).append(new_edge)
        
        self.logger.info("graph_edge_added", edge_id=new_edge.id, rel=relationship)
        return new_edge.id

    # --- Query & Traversal Operations ---
    
    def get_neighbors(self, node_id: str, edge_type: Optional[EdgeType] = None) -> List[ContextNode]:
        neighbor_ids = self.query_engine.get_neighbors(self.adjacency, node_id, edge_type)
        return [self.nodes[nid] for nid in neighbor_ids if nid in self.nodes]

    def find_path(self, start_id: str, end_id: str) -> List[ContextNode]:
        if not start_id or not end_id:
            return []
        path_ids = self.query_engine.find_shortest_path(self.adjacency, start_id, end_id)
        return [self.nodes[nid] for nid in path_ids if nid in self.nodes]

    def get_clinical_subgraph(self, incident_id: str) -> Dict[str, Any]:
        """
        Extracts the clinical context relevant to a specific emergency incident.
        Used by the Context Compressor to prepare LLM prompts.
        """
        incident_node = self.get_node(incident_id)
        if not incident_node or incident_node.type != NodeType.INCIDENT:
            return {}
            
        # Traverse 2 levels deep from the incident to gather patient, location, and immediate needs
        subgraph = {"incident": incident_node.attributes, "entities": []}
        visited = {incident_id}
        queue = deque([incident_id])
        
        while queue:
            current_id = queue.popleft()
            for edge in self.adjacency.get(current_id, []):
                neighbor_id = edge.target_id if edge.source_id == current_id else edge.source_id
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    node = self.nodes.get(neighbor_id)
                    if node and node.type in [NodeType.PATIENT, NodeType.HOSPITAL, NodeType.LOCATION, NodeType.ALLERGY]:
                        subgraph["entities"].append({
                            "type": node.type,
                            "attributes": node.attributes,
                            "relationship": edge.relationship
                        })
                    queue.append(neighbor_id)
                    
        return subgraph

    def validate(self) -> bool:
        """Runs a full consistency check on the graph."""
        for edge in self.edges:
            if not self.validator.validate_edge_endpoints(self.nodes, edge):
                return False
        return True