"""
gateway/logger.py
The Context-Aware Observability Engine (CAOE) for the HCIE MCP Gateway.

This module provides structured, non-blocking, and context-aware logging.
It ensures every log entry is machine-readable (JSON), correlated via IDs,
and safe for production environments handling sensitive healthcare data.
"""

import sys
import time
import uuid
import logging
import json
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Callable, Dict, List, Optional

import structlog
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# ==============================================================================
# 1. Configuration
# ==============================================================================

class LoggerSettings(BaseSettings):
    """Configuration for the logging subsystem."""
    log_level: str = "INFO"
    log_format: str = "json"  # "json" for production, "console" for local dev
    log_file: Optional[str] = None  # If None, logs to stdout
    enable_audit_log: bool = True
    audit_log_file: Optional[str] = "audit.log"
    
    model_config = SettingsConfigDict(
        env_prefix="HCIE_LOGGER_",
        env_file=".env",
        extra="ignore"
    )

# ==============================================================================
# 2. Context Propagation (ContextVars)
# ==============================================================================

# These variables hold the current execution context for the active async task
request_id_var: ContextVar[str] = ContextVar("request_id", default="unknown-request")
session_id_var: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
trace_id_var: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)

def set_logging_context(
    request_id: Optional[str] = None, 
    session_id: Optional[str] = None, 
    trace_id: Optional[str] = None
):
    """Binds correlation IDs to the current async context."""
    if request_id:
        request_id_var.set(request_id)
    if session_id:
        session_id_var.set(session_id)
    if trace_id:
        trace_id_var.set(trace_id)

# ==============================================================================
# 3. Core Data Models
# ==============================================================================

class PerformanceMetric(BaseModel):
    """Structured performance data for bottleneck identification."""
    operation: str
    latency_ms: float
    success: bool
    metadata: Dict[str, Any] = Field(default_factory=dict)

class AuditEntry(BaseModel):
    """Immutable record for compliance and security auditing."""
    actor_id: str
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    outcome: str  # "SUCCESS", "DENIED", "OVERRIDE"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = Field(default_factory=dict)

# ==============================================================================
# 4. Logger Manager
# ==============================================================================

class LoggerManager:
    """
    Centralized, context-aware logging facade for the HCIE Gateway.
    Wraps structlog to provide safe, structured, and categorized logging.
    """
    def __init__(self, settings: Optional[LoggerSettings] = None):
        self.settings = settings or LoggerSettings()
        self._configure_structlog()
        self._configure_audit_logger()

    def _configure_structlog(self):
        """Configures structlog for either JSON (production) or Console (dev) output."""
        processors = [
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.TimeStamper(fmt="iso"),
        ]
        
        if self.settings.log_format == "json":
            processors.append(structlog.processors.JSONRenderer())
        else:
            processors.append(structlog.dev.ConsoleRenderer())

        # Determine output target
        if self.settings.log_file:
            logger_factory = structlog.WriteLoggerFactory(
                file=open(self.settings.log_file, "a", encoding="utf-8")
            )
        else:
            logger_factory = structlog.PrintLoggerFactory()

        structlog.configure(
            processors=processors,
            wrapper_class=structlog.make_filtering_bound_logger(
                logging.getLevelName(self.settings.log_level)
            ),
            context_class=dict,
            logger_factory=logger_factory,
            cache_logger_on_first_use=True,
        )
        self.logger = structlog.get_logger("hcie_gateway")

    def _configure_audit_logger(self):
        """Configures a dedicated logger for immutable audit trails."""
        self.audit_logger = logging.getLogger("hcie_audit")
        self.audit_logger.setLevel(logging.INFO)
        self.audit_logger.propagate = False  # Prevent duplicate logs
        
        if self.settings.enable_audit_log:
            if self.settings.audit_log_file:
                handler = logging.FileHandler(self.settings.audit_log_file, encoding="utf-8")
            else:
                handler = logging.StreamHandler(sys.stdout)
            
            handler.setFormatter(logging.Formatter('%(message)s'))
            self.audit_logger.addHandler(handler)

    def _safe_log(self, level_method: Callable, event: str, **kwargs):
        """Ensures logging failures never crash the application."""
        try:
            # Inject context automatically
            ctx = {
                "request_id": request_id_var.get(),
                "session_id": session_id_var.get(),
                "trace_id": trace_id_var.get(),
            }
            # Merge user-provided kwargs, prioritizing user input but ensuring context exists
            ctx.update(kwargs)
            level_method(event, **ctx)
        except Exception as e:
            # Fallback to standard library logging if structlog fails
            logging.error(f"Logging subsystem failure: {e}. Original event: {event}")

    def debug(self, event: str, **kwargs):
        self._safe_log(self.logger.debug, event, **kwargs)

    def info(self, event: str, **kwargs):
        self._safe_log(self.logger.info, event, **kwargs)

    def warning(self, event: str, **kwargs):
        self._safe_log(self.logger.warning, event, **kwargs)

    def error(self, event: str, **kwargs):
        self._safe_log(self.logger.error, event, **kwargs)

    def critical(self, event: str, **kwargs):
        self._safe_log(self.logger.critical, event, **kwargs)

    def exception(self, event: str, **kwargs):
        """Logs an error with full stack trace information."""
        self._safe_log(self.logger.error, event, exc_info=True, **kwargs)

    def metric(self, metric: PerformanceMetric, **kwargs):
        """Logs structured performance data."""
        self.info(
            "performance_metric",
            metric_data=metric.model_dump(),
            **kwargs
        )

    def audit(self, entry: AuditEntry):
        """
        Writes an immutable audit log. 
        Bypasses standard log level filtering to ensure compliance.
        """
        if not self.settings.enable_audit_log:
            return
        
        try:
            # Enrich with current context
            audit_dict = entry.model_dump()
            audit_dict["request_id"] = request_id_var.get()
            audit_dict["session_id"] = session_id_var.get()
            audit_dict["trace_id"] = trace_id_var.get()
            
            # Serialize datetime to ISO format string for JSON compatibility
            audit_dict["timestamp"] = audit_dict["timestamp"].isoformat()
            
            self.audit_logger.info(json.dumps(audit_dict))
        except Exception as e:
            logging.error(f"Audit logging failure: {e}")

# ==============================================================================
# 5. Global Instance
# ==============================================================================

# Initialize with default settings (can be overridden by app startup)
_global_settings = LoggerSettings()
logger = LoggerManager(_global_settings)

def get_logger() -> LoggerManager:
    """Returns the global LoggerManager instance."""
    return logger