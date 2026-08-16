"""
engine/generation/context_compressor.py
Context Intelligence Compression Engine (CICE) for the HCIE System.

This module is responsible for reducing raw context retrieved from the 
Session Manager and Context Graph into a highly concentrated, intent-aware 
payload suitable for LLM reasoning. It ensures maximum information density 
while strictly enforcing token budgets and preserving critical emergency data.
"""

import logging
from enum import Enum
from typing import List, Dict, Any, Optional, Set
from pydantic import BaseModel, Field
import structlog

logger = structlog.get_logger()

# ==============================================================================
# 1. Enums & Configuration
# ==============================================================================

class ContextCategory(str, Enum):
    """Categories of context used for ranking and preservation."""
    PATIENT_DEMOGRAPHICS = "patient_demographics"
    ALLERGIES = "allergies"
    MEDICATIONS = "medications"
    SYMPTOMS = "symptoms"
    VITALS = "vitals"
    HOSPITAL = "hospital"
    DOCTOR = "doctor"
    LOCATION = "location"
    EMERGENCY_CONTACT = "emergency_contact"
    INSURANCE = "insurance"
    GENERAL_HISTORY = "general_history"

class IntentType(str, Enum):
    """The current goal of the HCIE orchestration."""
    HOSPITAL_SEARCH = "hospital_search"
    PATIENT_SUMMARY = "patient_summary"
    FAMILY_NOTIFICATION = "family_notification"
    EMERGENCY_DISPATCH = "emergency_dispatch"
    GENERAL_QUERY = "general_query"

# ==============================================================================
# 2. Core Data Models
# ==============================================================================

class ContextItem(BaseModel):
    """Represents a single piece of raw context."""
    id: str
    content: str
    category: ContextCategory
    source: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    
    # Internal fields populated during compression
    relevance_score: float = 0.0
    estimated_tokens: int = 0

class CompressionPolicy(BaseModel):
    """Defines the rules and budget for the compression process."""
    intent: IntentType
    token_budget: int = 4000
    
    # Categories that MUST be preserved regardless of token budget
    preserve_categories: Set[ContextCategory] = Field(default_factory=lambda: {
        ContextCategory.ALLERGIES, 
        ContextCategory.EMERGENCY_CONTACT,
        ContextCategory.SYMPTOMS
    })
    
    # Categories to boost based on the current intent
    intent_boost_categories: Dict[IntentType, List[ContextCategory]] = {
        IntentType.HOSPITAL_SEARCH: [ContextCategory.LOCATION, ContextCategory.SYMPTOMS, ContextCategory.HOSPITAL],
        IntentType.PATIENT_SUMMARY: [ContextCategory.MEDICATIONS, ContextCategory.ALLERGIES, ContextCategory.VITALS],
        IntentType.FAMILY_NOTIFICATION: [ContextCategory.EMERGENCY_CONTACT, ContextCategory.PATIENT_DEMOGRAPHICS],
        IntentType.EMERGENCY_DISPATCH: [ContextCategory.LOCATION, ContextCategory.SYMPTOMS, ContextCategory.VITALS]
    }

class CompressedContext(BaseModel):
    """The final, LLM-ready compressed payload."""
    summary: str
    items: List[ContextItem]
    original_token_count: int
    compressed_token_count: int
    compression_ratio: float
    metadata: Dict[str, Any] = Field(default_factory=dict)

# ==============================================================================
# 3. Modular Components
# ==============================================================================

class TokenEstimator:
    """Heuristic token counter (MVP). In production, use tiktoken or similar."""
    @staticmethod
    def estimate(text: str) -> int:
        # Rough heuristic: ~1.3 tokens per word
        return max(1, int(len(text.split()) * 1.3))

class ContextRanker:
    """Scores and sorts context items based on intent and criticality."""
    def __init__(self, policy: CompressionPolicy):
        self.policy = policy

    def rank(self, items: List[ContextItem]) -> List[ContextItem]:
        boost_categories = self.policy.intent_boost_categories.get(self.policy.intent, [])
        
        for item in items:
            score = 0.5  # Base score
            
            # Boost based on intent relevance
            if item.category in boost_categories:
                score += 0.3
                
            # Massive boost for critical preservation categories
            if item.category in self.policy.preserve_categories:
                score += 0.5
                
            item.relevance_score = min(score, 1.0)
            
        # Sort descending by score
        return sorted(items, key=lambda x: x.relevance_score, reverse=True)

class ContextSummarizer:
    """Condenses verbose text to fit within a specific token limit."""
    @staticmethod
    def summarize(item: ContextItem, max_tokens: int) -> ContextItem:
        # MVP: Simple truncation. In production, this could be an LLM call or advanced NLP.
        words = item.content.split()
        estimated_word_count = int(max_tokens / 1.3)
        
        if len(words) > estimated_word_count:
            item.content = " ".join(words[:estimated_word_count]) + "..."
            
        item.estimated_tokens = TokenEstimator.estimate(item.content)
        return item

# ==============================================================================
# 4. Main Orchestrator: Context Intelligence Compression Engine (CICE)
# ==============================================================================

class ContextCompressor:
    """
    The main CICE orchestrator. Manages the pipeline from raw context 
    to LLM-ready compressed context.
    """
    def __init__(self):
        self.estimator = TokenEstimator()
        self.summarizer = ContextSummarizer()

    def compress(self, raw_context: List[ContextItem], policy: CompressionPolicy) -> CompressedContext:
        """
        Executes the full compression pipeline.
        """
        logger.info("cice_compression_start", 
                    intent=policy.intent, 
                    token_budget=policy.token_budget, 
                    raw_items=len(raw_context))
        
        # 1. Normalize & Estimate initial tokens
        for item in raw_context:
            item.estimated_tokens = self.estimator.estimate(item.content)
        original_tokens = sum(item.estimated_tokens for item in raw_context)
        
        # 2. Deduplicate (MVP: exact string match. Prod: semantic similarity)
        unique_items = self._deduplicate(raw_context)
        
        # 3. Rank by Relevance & Intent
        ranker = ContextRanker(policy)
        ranked_items = ranker.rank(unique_items)
        
        # 4. Filter, Summarize, and Enforce Budget
        final_items = []
        current_tokens = 0
        dropped_items = []
        
        for item in ranked_items:
            # CRITICAL: Always keep preserved categories regardless of budget
            if item.category in policy.preserve_categories:
                item = self.summarizer.summarize(item, max_tokens=500)
                final_items.append(item)
                current_tokens += item.estimated_tokens
                continue
                
            # Check budget for non-critical items
            if current_tokens + item.estimated_tokens <= policy.token_budget:
                final_items.append(item)
                current_tokens += item.estimated_tokens
            else:
                # Try to summarize it to fit the remaining budget
                remaining_budget = policy.token_budget - current_tokens
                if remaining_budget > 50:  # Minimum viable summary size
                    summarized_item = self.summarizer.summarize(item, max_tokens=remaining_budget)
                    final_items.append(summarized_item)
                    current_tokens += summarized_item.estimated_tokens
                else:
                    # Budget exhausted, drop the item
                    dropped_items.append(item.id)
                    
        # 5. Generate LLM-Ready Summary
        summary_text = self._generate_summary(final_items)
        
        # 6. Calculate Metrics
        compressed_tokens = sum(item.estimated_tokens for item in final_items)
        ratio = compressed_tokens / original_tokens if original_tokens > 0 else 1.0
        
        logger.info("cice_compression_complete", 
                    original_tokens=original_tokens, 
                    compressed_tokens=compressed_tokens, 
                    compression_ratio=round(ratio, 2),
                    dropped_count=len(dropped_items))
                    
        return CompressedContext(
            summary=summary_text,
            items=final_items,
            original_token_count=original_tokens,
            compressed_token_count=compressed_tokens,
            compression_ratio=ratio,
            metadata={
                "dropped_item_ids": dropped_items, 
                "intent": policy.intent,
                "policy_applied": policy.model_dump()
            }
        )

    def _deduplicate(self, items: List[ContextItem]) -> List[ContextItem]:
        """Removes exact duplicate content strings."""
        seen = set()
        unique = []
        for item in items:
            if item.content not in seen:
                seen.add(item.content)
                unique.append(item)
        return unique

    def _generate_summary(self, items: List[ContextItem]) -> str:
        """
        Creates a structured text representation for the LLM.
        In production, this might be replaced by an LLM-driven summarization step.
        """
        lines = ["--- COMPRESSED HCIE CONTEXT ---"]
        for item in items:
            lines.append(f"[{item.category.value.upper()}] {item.content}")
        lines.append("--- END CONTEXT ---")
        return "\n".join(lines)