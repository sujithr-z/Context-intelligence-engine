"""
gateway/session.py
The "Memory" and Context Container for the HCIE MCP Gateway.

This module manages the lifecycle, state, and context propagation of emergency 
orchestration workflows. Unlike traditional web sessions (which track login state), 
an HCIE session represents a single Unit of Work: the entire journey from symptom 
description to ambulance dispatch.

It ensures that every downstream component (Auth, Router, Engine, MCP Servers) 
operates on the exact same shared understanding of the current situation.
"""

import asyncio
import uuid
import logging
from abc import ABC, abstractmethod
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Set

import structlog
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = structlog.get_logger()

# ==============================================================================
# 1. Configuration
# ==============================================================================

class SessionSettings(BaseSettings):
    """Configuration for Session Management."""
    default_ttl_minutes: int = 30
    terminal_state_ttl_minutes: int = 5  # Short TTL for COMPLETED/FAILED sessions
    max_history_size: int = 100  # Prevent unbounded memory growth in tool_history

    model_config = SettingsConfigDict(
        env_prefix="HCIE_SESSION_",
        env_file=".env",
        extra="ignore"
    )

# ==============================================================================
# 2. Context Propagation (ContextVars)
# ==============================================================================

# These variables hold the current execution context for the active async task
current_session_id: ContextVar[Optional[str]] = ContextVar("current_session_id", default=None)
current_trace_id: ContextVar[Optional[str]] = ContextVar("current_trace_id", default=None)

def set_session_context(session_id: str, trace_id: str):
    """Binds session and trace IDs to the current async context for logging/routing."""
    current_session_id.set(session_id)
    current_trace_id.set(trace_id)

# ==============================================================================
# 3. Enums & Finite State Machine (FSM)
# ==============================================================================

class SessionState(str, Enum):
    """
    Finite State Machine for the HCIE Emergency Workflow.
    States are strictly ordered to prevent invalid transitions.
    """
    CREATED = "created"
    AUTHENTICATED = "authenticated"
    DISCOVERING = "discovering"
    RETRIEVING = "retrieving"
    PLANNING = "planning"
    WAITING_APPROVAL = "waiting_approval"
    EXECUTING = "executing"
    
    # Terminal States
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

# ==============================================================================
# 4. Core Data Models (Pydantic)
# ==============================================================================

class SessionContext(BaseModel):
    """
    The immutable and evolving context of an emergency workflow.
    This object is passed to Auth, Router, and MCP Servers.
    """
    # --- Immutable Identifiers ---
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    
    # --- Lifecycle & TTL ---
    state: SessionState = SessionState.CREATED
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc) + timedelta(minutes=30))
    
    # --- Identity & Context ---
    user_id: Optional[str] = None
    device_id: Optional[str] = None
    role: Optional[str] = None
    
    # --- Evolving Workflow Data ---
    intent: Dict[str, Any] = Field(default_factory=dict)  # e.g., {"symptoms": "...", "location": "..."}
    discovery_results: Dict[str, Any] = Field(default_factory=dict)  # e.g., {"hospitals": [...]}
    execution_plan: List[Dict[str, Any]] = Field(default_factory=list)
    
    # --- Audit & History ---
    tool_history: List[Dict[str, Any]] = Field(default_factory=list)
    audit_flags: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @property
    def is_expired(self) -> bool:
        """Check if the session has exceeded its TTL."""
        return datetime.now(timezone.utc) > self.expires_at

    @property
    def is_terminal(self) -> bool:
        """Check if the session is in a terminal state."""
        return self.state in {SessionState.COMPLETED, SessionState.FAILED, SessionState.CANCELLED}

    def touch(self, ttl_minutes: int = 30):
        """Update the timestamp and extend TTL on activity."""
        self.updated_at = datetime.now(timezone.utc)
        self.expires_at = self.updated_at + timedelta(minutes=ttl_minutes)

# ==============================================================================
# 5. Storage Abstraction (Repository Pattern)
# ==============================================================================

class SessionRepository(ABC):
    """
    Abstract base class for session storage.
    Allows swapping In-Memory storage for Redis/PostgreSQL without changing the Manager.
    """
    @abstractmethod
    async def get(self, session_id: str) -> Optional[SessionContext]:
        pass

    @abstractmethod
    async def save(self, session: SessionContext) -> None:
        pass

    @abstractmethod
    async def delete(self, session_id: str) -> None:
        pass

    @abstractmethod
    async def get_all_expired(self, now: datetime) -> List[str]:
        pass


class InMemorySessionRepository(SessionRepository):
    """
    Thread-safe, async-compatible in-memory storage for MVP.
    Uses asyncio.Lock to prevent race conditions during concurrent updates.
    """
    def __init__(self):
        self._store: Dict[str, SessionContext] = {}
        self._lock = asyncio.Lock()

    async def get(self, session_id: str) -> Optional[SessionContext]:
        async with self._lock:
            return self._store.get(session_id)

    async def save(self, session: SessionContext) -> None:
        async with self._lock:
            self._store[session.session_id] = session

    async def delete(self, session_id: str) -> None:
        async with self._lock:
            self._store.pop(session_id, None)

    async def get_all_expired(self, now: datetime) -> List[str]:
        async with self._lock:
            return [
                sid for sid, sess in self._store.items() 
                if sess.expires_at < now
            ]

# ==============================================================================
# 6. Session Manager (The Orchestrator)
# ==============================================================================

class SessionManager:
    """
    Manages the lifecycle, state transitions, and context propagation of HCIE sessions.
    """
    def __init__(self, repository: SessionRepository, settings: SessionSettings):
        self.repo = repository
        self.settings = settings

    async def get_or_create_session(
        self, 
        session_id: Optional[str] = None, 
        user_context: Optional[Dict[str, Any]] = None
    ) -> SessionContext:
        """
        Retrieves an existing session or initializes a new one.
        Injects initial user context if provided.
        """
        session = None
        if session_id:
            session = await self.repo.get(session_id)
            
        if session and not session.is_expired:
            session.touch(self.settings.default_ttl_minutes)
            await self.repo.save(session)
            return session
        
        # Create new session
        new_session = SessionContext(
            session_id=session_id or str(uuid.uuid4()),
            user_id=user_context.get("user_id") if user_context else None,
            device_id=user_context.get("device_id") if user_context else None,
            role=user_context.get("role") if user_context else None,
            state=SessionState.CREATED
        )
        new_session.touch(self.settings.default_ttl_minutes)
        await self.repo.save(new_session)
        logger.info("session_created", session_id=new_session.session_id, trace_id=new_session.trace_id)
        return new_session

    async def update_state(
        self, 
        session_id: str, 
        new_state: SessionState, 
        context_update: Optional[Dict[str, Any]] = None
    ) -> SessionContext:
        """
        Transitions the session to a new FSM state and optionally merges new context.
        """
        session = await self.repo.get(session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found.")
        
        if session.is_expired:
            raise ValueError(f"Session {session_id} has expired.")

        if session.is_terminal:
            raise ValueError(f"Cannot update state of terminal session {session.state}")

        session.state = new_state
        session.touch(self.settings.default_ttl_minutes)
        
        # If transitioning to a terminal state, shorten the TTL to free up memory
        if new_state in {SessionState.COMPLETED, SessionState.FAILED, SessionState.CANCELLED}:
            session.expires_at = session.updated_at + timedelta(minutes=self.settings.terminal_state_ttl_minutes)
        
        if context_update:
            # Merge context intelligently based on keys
            if "intent" in context_update:
                session.intent.update(context_update["intent"])
            if "discovery_results" in context_update:
                session.discovery_results.update(context_update["discovery_results"])
            if "execution_plan" in context_update:
                session.execution_plan = context_update["execution_plan"]
                
        await self.repo.save(session)
        logger.info("session_state_transitioned", session_id=session_id, new_state=new_state)
        return session

    async def append_tool_history(self, session_id: str, tool_result: Dict[str, Any]) -> None:
        """Records an MCP tool execution for audit and tracing."""
        session = await self.repo.get(session_id)
        if session:
            history_entry = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "trace_id": session.trace_id,
                **tool_result
            }
            session.tool_history.append(history_entry)
            
            # Enforce max history size to prevent memory leaks
            if len(session.tool_history) > self.settings.max_history_size:
                session.tool_history = session.tool_history[-self.settings.max_history_size:]
                
            session.touch(self.settings.default_ttl_minutes)
            await self.repo.save(session)

    async def cleanup_expired_sessions(self) -> int:
        """Removes expired sessions from the repository."""
        now = datetime.now(timezone.utc)
        expired_ids = await self.repo.get_all_expired(now)
        for sid in expired_ids:
            await self.repo.delete(sid)
        if expired_ids:
            logger.info("sessions_cleaned_up", count=len(expired_ids))
        return len(expired_ids)

# ==============================================================================
# 7. Global Instance & Dependency Injection
# ==============================================================================

# Default settings and repository for local/MVP development
_session_settings = SessionSettings()
_session_repository = InMemorySessionRepository()

def get_session_manager() -> SessionManager:
    """FastAPI dependency provider for the Session Manager."""
    return SessionManager(_session_repository, _session_settings)