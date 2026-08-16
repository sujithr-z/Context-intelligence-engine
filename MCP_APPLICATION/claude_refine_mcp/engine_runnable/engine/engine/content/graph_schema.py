"""
engine/context/graph_schema.py
The Unified Context Ontology for the HCIE Context Graph.

This module defines the structure, constraints, and semantics of the HCIE Context Graph.
It acts as the authoritative semantic model, ensuring strong typing, validation, 
and consistent interpretation of entities and relationships across all HCIE components.
"""

from enum import Enum
from typing import Any, Dict, List, Optional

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

logger = structlog.get_logger()

# ==============================================================================
# 1. Strongly Typed Vocabulary (Enums)
# ==============================================================================

class NodeType(str, Enum):
    """Allowed entity types in the HCIE Context Graph."""
    PATIENT = "patient"
    DOCTOR = "doctor"
    HOSPITAL = "hospital"
    MEDICATION = "medication"
    DIAGNOSIS = "diagnosis"
    INCIDENT = "incident"
    LOCATION = "location"
    EMERGENCY_CONTACT = "emergency_contact"
    CAPABILITY = "capability"
    TOOL = "tool"
    MCP_SERVER = "mcp_server"
    SESSION = "session"

class EdgeType(str, Enum):
    """Allowed relationship types in the HCIE Context Graph."""
    TREATED_AT = "treated_at"
    PRESCRIBED_BY = "prescribed_by"
    LOCATED_AT = "located_at"
    ASSIGNED_TO = "assigned_to"
    REQUIRES = "requires"
    IMPLEMENTS = "implements"
    PROVIDES = "provides"
    CONNECTED_TO = "connected_to"
    EMERGENCY_CONTACT = "emergency_contact"
    DEPENDS_ON = "depends_on"
    GENERATED_BY = "generated_by"

class Cardinality(str, Enum):
    """Relationship multiplicity constraints."""
    ONE_TO_ONE = "1:1"
    ONE_TO_MANY = "1:N"
    MANY_TO_ONE = "N:1"
    MANY_TO_MANY = "N:N"

# ==============================================================================
# 2. Schema Definition Models
# ==============================================================================

class AttributeDefinition(BaseModel):
    """Defines the rules for a specific node attribute."""
    data_type: str = Field(..., description="e.g., 'string', 'integer', 'float', 'boolean', 'enum', 'list'")
    required: bool = False
    enum_values: Optional[List[str]] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    default_value: Optional[Any] = None

class NodeSchema(BaseModel):
    """Defines the structural contract for a specific node type."""
    node_type: NodeType
    description: str
    attributes: Dict[str, AttributeDefinition] = Field(default_factory=dict)

class EdgeSchema(BaseModel):
    """Defines the structural contract for a specific edge type."""
    edge_type: EdgeType
    description: str
    allowed_source_types: List[NodeType]
    allowed_target_types: List[NodeType]
    cardinality: Cardinality = Cardinality.MANY_TO_MANY

class GraphSchema(BaseModel):
    """The versioned container holding the entire HCIE Context Ontology."""
    version: str
    node_schemas: Dict[NodeType, NodeSchema]
    edge_schemas: Dict[EdgeType, EdgeSchema]

# ==============================================================================
# 3. Schema Validator (Runtime Enforcement)
# ==============================================================================

class SchemaValidationError(Exception):
    """Raised when a graph update violates the schema constraints."""
    pass

class SchemaValidator:
    """Validates graph nodes and edges against the GraphSchema."""
    
    def __init__(self, schema: GraphSchema):
        self.schema = schema

    def validate_node(self, node_type: NodeType, attributes: Dict[str, Any]) -> bool:
        """Validates a node's attributes against its schema definition."""
        if node_type not in self.schema.node_schemas:
            raise SchemaValidationError(f"Unknown node type: {node_type}")
        
        node_schema = self.schema.node_schemas[node_type]
        
        for attr_name, attr_def in node_schema.attributes.items():
            value = attributes.get(attr_name)
            
            # Check required constraint
            if attr_def.required and value is None:
                if attr_def.default_value is not None:
                    attributes[attr_name] = attr_def.default_value
                else:
                    raise SchemaValidationError(
                        f"Missing required attribute '{attr_name}' for node type {node_type}"
                    )
            
            # Check enum constraint
            if value is not None and attr_def.enum_values and value not in attr_def.enum_values:
                raise SchemaValidationError(
                    f"Invalid value '{value}' for attribute '{attr_name}'. Allowed: {attr_def.enum_values}"
                )
                
            # Check numeric bounds
            if value is not None and attr_def.data_type in ["integer", "float"]:
                if attr_def.min_value is not None and value < attr_def.min_value:
                    raise SchemaValidationError(
                        f"Value {value} for '{attr_name}' is below minimum {attr_def.min_value}"
                    )
                if attr_def.max_value is not None and value > attr_def.max_value:
                    raise SchemaValidationError(
                        f"Value {value} for '{attr_name}' exceeds maximum {attr_def.max_value}"
                    )
                    
        return True

    def validate_edge(
        self, 
        edge_type: EdgeType, 
        source_type: NodeType, 
        target_type: NodeType
    ) -> bool:
        """Validates an edge's source and target types against its schema definition."""
        if edge_type not in self.schema.edge_schemas:
            raise SchemaValidationError(f"Unknown edge type: {edge_type}")
        
        edge_schema = self.schema.edge_schemas[edge_type]
        
        if source_type not in edge_schema.allowed_source_types:
            raise SchemaValidationError(
                f"Invalid source type '{source_type}' for edge '{edge_type}'. "
                f"Allowed: {edge_schema.allowed_source_types}"
            )
            
        if target_type not in edge_schema.allowed_target_types:
            raise SchemaValidationError(
                f"Invalid target type '{target_type}' for edge '{edge_type}'. "
                f"Allowed: {edge_schema.allowed_target_types}"
            )
            
        return True

# ==============================================================================
# 4. The Default HCIE Context Ontology (v1.0)
# ==============================================================================

def build_default_hcie_schema() -> GraphSchema:
    """Constructs the default Unified Context Ontology for HCIE."""
    
    # --- Node Schemas ---
    patient_schema = NodeSchema(
        node_type=NodeType.PATIENT,
        description="An individual receiving medical care.",
        attributes={
            "name": AttributeDefinition(data_type="string", required=True),
            "age": AttributeDefinition(data_type="integer", min_value=0, max_value=130),
            "blood_type": AttributeDefinition(
                data_type="enum", 
                enum_values=["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
            ),
            "allergies": AttributeDefinition(data_type="list", default_value=[])
        }
    )
    
    hospital_schema = NodeSchema(
        node_type=NodeType.HOSPITAL,
        description="A medical facility providing treatment.",
        attributes={
            "name": AttributeDefinition(data_type="string", required=True),
            "capacity": AttributeDefinition(data_type="integer", min_value=0),
            "specialties": AttributeDefinition(data_type="list", default_value=[])
        }
    )

    capability_schema = NodeSchema(
        node_type=NodeType.CAPABILITY,
        description="A business-level abstraction of system functionality.",
        attributes={
            "name": AttributeDefinition(data_type="string", required=True),
            "version": AttributeDefinition(data_type="string", required=True)
        }
    )

    tool_schema = NodeSchema(
        node_type=NodeType.TOOL,
        description="A specific MCP tool implementation.",
        attributes={
            "name": AttributeDefinition(data_type="string", required=True),
            "target_server": AttributeDefinition(data_type="string", required=True)
        }
    )

    # --- Edge Schemas ---
    treated_at_edge = EdgeSchema(
        edge_type=EdgeType.TREATED_AT,
        description="Indicates where a patient is being or was treated.",
        allowed_source_types=[NodeType.PATIENT, NodeType.INCIDENT],
        allowed_target_types=[NodeType.HOSPITAL],
        cardinality=Cardinality.MANY_TO_ONE
    )

    implements_edge = EdgeSchema(
        edge_type=EdgeType.IMPLEMENTS,
        description="Links a concrete tool to an abstract capability.",
        allowed_source_types=[NodeType.TOOL],
        allowed_target_types=[NodeType.CAPABILITY],
        cardinality=Cardinality.MANY_TO_ONE
    )

    provides_edge = EdgeSchema(
        edge_type=EdgeType.PROVIDES,
        description="Links an MCP server to the tools it hosts.",
        allowed_source_types=[NodeType.MCP_SERVER],
        allowed_target_types=[NodeType.TOOL],
        cardinality=Cardinality.ONE_TO_MANY
    )

    return GraphSchema(
        version="1.0.0",
        node_schemas={
            NodeType.PATIENT: patient_schema,
            NodeType.HOSPITAL: hospital_schema,
            NodeType.CAPABILITY: capability_schema,
            NodeType.TOOL: tool_schema
        },
        edge_schemas={
            EdgeType.TREATED_AT: treated_at_edge,
            EdgeType.IMPLEMENTS: implements_edge,
            EdgeType.PROVIDES: provides_edge
        }
    )

# Global Schema Instance
HCIE_ONTOLOGY = build_default_hcie_schema()
HCIE_VALIDATOR = SchemaValidator(HCIE_ONTOLOGY)