"""
HCIE Retrieval Result Schema
Defines the Unified Retrieval Contract (URC) - the universal, validated, and 
machine-readable representation of information retrieved from any discovery source.

Design Principles:
- Single Responsibility: represent retrieved context only.
- Source Agnostic: identical schema regardless of backend implementation.
- Strong Typing: use explicit models, enums, and validated fields.
- Validation First: ensure retrieved evidence is structurally sound before reasoning.
- Framework Independence: remain free of HTTP, database, and MCP implementation details.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid

from pydantic import BaseModel, Field, model_validator


# =============================================================================
# Enumerations
# =============================================================================

class EntityType(str, Enum):
    """Defines the domain of the retrieved entity."""
    PATIENT = "patient"
    HOSPITAL = "hospital"
    DOCTOR = "doctor"
    MAPS = "maps"
    CONTACT = "contact"
    GENERAL = "general"


# =============================================================================
# Nested Models
# =============================================================================

class Provenance(BaseModel):
    """Tracks the origin and method of the data retrieval."""
    source_server: str = Field(..., description="The originating server or database (e.g., 'hospital_mcp_server', 'mock_json')")
    capability_invoked: str = Field(..., description="The specific MCP capability or API endpoint invoked")
    retrieved_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), 
        description="Timestamp of when the data was retrieved"
    )


class RankingMetadata(BaseModel):
    """Captures the quality and ranking metrics of the retrieved item."""
    relevance_score: float = Field(..., ge=0.0, le=1.0, description="Semantic or lexical relevance score")
    ranking_position: int = Field(..., ge=0, description="Position in the ranked retrieval list (0-indexed)")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Overall confidence in the retrieval accuracy")


class RetrievedItem(BaseModel):
    """The core wrapper for a single discovered entity."""
    item_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()), 
        description="Unique identifier for this specific retrieved item"
    )
    entity_type: EntityType = Field(..., description="The domain type of the entity")
    payload: Dict[str, Any] = Field(
        ..., 
        description="The raw data payload of the entity (flexible schema)"
    )
    provenance: Provenance = Field(..., description="Origin and retrieval metadata")
    ranking: Optional[RankingMetadata] = Field(
        default=None, 
        description="Optional ranking and quality metrics"
    )


# =============================================================================
# Top-Level Contract
# =============================================================================

class RetrievalResult(BaseModel):
    """
    The Unified Retrieval Contract (URC).
    The top-level schema returned by all Discovery Agents.
    """
    result_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()), 
        description="Unique identifier for this retrieval result batch"
    )
    source_agent: str = Field(..., description="The Discovery Agent that generated this result (e.g., 'hospital_discovery_agent')")
    entity_type: EntityType = Field(..., description="The primary entity type retrieved in this batch")
    items: List[RetrievedItem] = Field(
        default_factory=list, 
        description="List of retrieved items"
    )
    retrieval_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), 
        description="Timestamp of the overall retrieval operation"
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict, 
        description="Additional operational metadata (e.g., query parameters, execution time)"
    )
    error_info: Optional[Dict[str, Any]] = Field(
        default=None, 
        description="Error details if the retrieval partially or fully failed"
    )

    # =========================================================================
    # Model Validators
    # =========================================================================

    @model_validator(mode="after")
    def ensure_unique_item_ids(self) -> "RetrievalResult":
        """Ensures that all RetrievedItems within the result have unique item_ids."""
        item_ids = [item.item_id for item in self.items]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("All RetrievedItems within a single RetrievalResult must have unique item_ids.")
        return self

    @model_validator(mode="after")
    def validate_entity_type_consistency(self) -> "RetrievalResult":
        """Ensures that all items match the primary entity_type of the RetrievalResult."""
        for item in self.items:
            if item.entity_type != self.entity_type:
                raise ValueError(
                    f"Item '{item.item_id}' has entity_type '{item.entity_type.value}', "
                    f"which does not match the RetrievalResult's entity_type '{self.entity_type.value}'."
                )
        return self