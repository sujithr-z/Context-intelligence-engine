"""
gateway/auth.py
Context-Aware Authorization Engine (CAAE) for the HCIE MCP Gateway.

This module handles Authentication (AuthN), Authorization (AuthZ),
Policy-Based Access Control (PBAC), and Emergency Override logic.
It produces an immutable AuthContext for downstream routing.
"""

import uuid
import logging
from enum import Enum
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Dict, Any, Tuple

try:
    from fastapi import Request, HTTPException, status
except ImportError:  # pragma: no cover - exercised in minimal environments
    class Request:  # type: ignore[override]
        pass

    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    class _Status:
        HTTP_401_UNAUTHORIZED = 401
        HTTP_403_FORBIDDEN = 403

    status = _Status()

from pydantic import BaseModel, Field

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
except ImportError:  # pragma: no cover - exercised in minimal environments
    class BaseSettings(BaseModel):
        pass

    class SettingsConfigDict(dict):
        pass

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

# ==============================================================================
# 1. Configuration
# ==============================================================================

class AuthSettings(BaseSettings):
    """Security and Policy Configuration."""
    # Local Dev / Mock Settings
    mock_api_key: str = "local-dev-hcie-key"
    enable_mock_auth: bool = True  # Set to False in production to enforce real JWT/OAuth
    
    # Policy Settings
    default_policy_version: str = "1.0.0"
    emergency_override_enabled: bool = True
    
    # Audit
    audit_log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_prefix="HCIE_AUTH_",
        env_file=".env",
        extra="ignore"
    )

# ==============================================================================
# 2. Core Enums & Models
# ==============================================================================

class Role(str, Enum):
    BYSTANDER = "bystander"
    PATIENT = "patient"
    CLINICIAN = "clinician"
    PARAMEDIC = "paramedic"
    ADMIN = "admin"

class ConsentState(str, Enum):
    GRANTED = "granted"
    DENIED = "denied"
    EMERGENCY_OVERRIDE = "emergency_override"
    UNKNOWN = "unknown"

class EmergencyLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    HIGH = "high"
    LIFE_THREATENING = "life_threatening"

class PolicyDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    OVERRIDE_ALLOW = "override_allow"
    OVERRIDE_DENY = "override_deny"

class AuthContext(BaseModel):
    """The immutable security contract passed to the Router."""
    request_id: str
    trace_id: str
    session_id: str
    
    user_id: str
    device_id: str
    authenticated: bool
    role: Role
    
    consent_state: ConsentState
    emergency_level: EmergencyLevel
    policy_version: str
    
    allowed_tools: List[str]
    max_data_sensitivity_tier: int
    
    expires_at: datetime
    audit_flags: List[str] = Field(default_factory=list)

class AccessPolicy(BaseModel):
    """Defines a PBAC rule."""
    policy_id: str
    tool_pattern: str  # e.g., "patient.summary", "dispatch."
    allowed_roles: List[Role]
    min_emergency_level: EmergencyLevel
    consent_required: bool
    data_sensitivity_tier: int  # 1=Public, 2=Emergency, 3=Restricted, 4=Admin

class Identity(BaseModel):
    """Raw extracted identity before policy evaluation."""
    user_id: str
    device_id: str
    role: Role
    session_id: str

# ==============================================================================
# 3. Authentication Service (Zero Trust Validation)
# ==============================================================================

class AuthenticationService:
    """
    Handles AuthN. Validates tokens, API keys, and device fingerprints.
    Implements Zero Trust: never assumes a request is safe based on network origin.
    """
    def __init__(self, settings: AuthSettings, logger: structlog.BoundLogger):
        self.settings = settings
        self.logger = logger

    async def authenticate(self, request: Request) -> Identity:
        """Extracts and validates identity from the incoming request."""
        # 1. Extract Headers
        auth_header = request.headers.get("Authorization")
        api_key = request.headers.get("x-api-key")
        device_id = request.headers.get("x-device-id", "unknown-device")
        session_id = request.headers.get("x-session-id", str(uuid.uuid4()))
        
        # 2. Mock/Local Dev Authentication
        if self.settings.enable_mock_auth:
            if api_key == self.settings.mock_api_key or auth_header == f"Bearer {self.settings.mock_api_key}":
                # For local dev, we allow role injection via header for testing
                role_str = request.headers.get("x-mock-role", "bystander")
                try:
                    role = Role(role_str)
                except ValueError:
                    role = Role.BYSTANDER
                
                self.logger.info("auth.mock_success", device_id=device_id, role=role)
                return Identity(
                    user_id="mock-user-123",
                    device_id=device_id,
                    role=role,
                    session_id=session_id
                )
        
        # 3. Production Authentication (Placeholder for JWT/OAuth)
        # TODO: Implement PyJWT or OAuth2 validation here
        self.logger.error("auth.unauthorized", reason="Invalid or missing credentials")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Invalid credentials"
        )

# ==============================================================================
# 4. Policy Engine (PBAC Evaluation)
# ==============================================================================

class PolicyEngine:
    """
    Evaluates PBAC policies based on Identity, Tool Metadata, and Context.
    """
    def __init__(self, logger: structlog.BoundLogger):
        self.logger = logger
        self.policies = self._load_default_policies()

    def _load_default_policies(self) -> List[AccessPolicy]:
        """Loads default HCIE privacy and access policies."""
        return [
            # Public/Emergency Tools (Allowed for anyone in an emergency)
            AccessPolicy(
                policy_id="POL-001", tool_pattern="hospital",
                allowed_roles=[Role.BYSTANDER, Role.PATIENT, Role.CLINICIAN, Role.PARAMEDIC, Role.ADMIN],
                min_emergency_level=EmergencyLevel.NONE, consent_required=False, data_sensitivity_tier=1
            ),
            # Bystander-triggerable: a bystander with no prior consent record still needs
            # to be able to kick off the emergency pipeline and pull patient context, hence
            # LOW (not HIGH) as the floor, plus the emergency-override path below.
            AccessPolicy(
                policy_id="POL-002", tool_pattern="patient",
                allowed_roles=[Role.BYSTANDER, Role.CLINICIAN, Role.PARAMEDIC, Role.PATIENT, Role.ADMIN],
                min_emergency_level=EmergencyLevel.LOW, consent_required=True, data_sensitivity_tier=2
            ),
            AccessPolicy(
                policy_id="POL-002b", tool_pattern="contact",
                allowed_roles=[Role.BYSTANDER, Role.CLINICIAN, Role.PARAMEDIC, Role.PATIENT, Role.ADMIN],
                min_emergency_level=EmergencyLevel.LOW, consent_required=False, data_sensitivity_tier=1
            ),
            AccessPolicy(
                policy_id="POL-002c", tool_pattern="maps",
                allowed_roles=[Role.BYSTANDER, Role.CLINICIAN, Role.PARAMEDIC, Role.PATIENT, Role.ADMIN],
                min_emergency_level=EmergencyLevel.NONE, consent_required=False, data_sensitivity_tier=1
            ),
            AccessPolicy(
                policy_id="POL-002d", tool_pattern="engine",
                allowed_roles=[Role.BYSTANDER, Role.CLINICIAN, Role.PARAMEDIC, Role.PATIENT, Role.ADMIN],
                min_emergency_level=EmergencyLevel.LOW, consent_required=False, data_sensitivity_tier=1
            ),
            # Restricted Tools (Requires explicit consent or Admin)
            AccessPolicy(
                policy_id="POL-003", tool_pattern="patient.full_record",
                allowed_roles=[Role.CLINICIAN, Role.ADMIN],
                min_emergency_level=EmergencyLevel.NONE, consent_required=True, data_sensitivity_tier=3
            ),
            # Execution Tools (High privilege, still approval-gated at the MCP Gateway)
            AccessPolicy(
                policy_id="POL-004", tool_pattern="dispatch",
                allowed_roles=[Role.BYSTANDER, Role.PARAMEDIC, Role.CLINICIAN, Role.ADMIN],
                min_emergency_level=EmergencyLevel.HIGH, consent_required=False, data_sensitivity_tier=2
            ),
            AccessPolicy(
                policy_id="POL-004b", tool_pattern="call_ambulance",
                allowed_roles=[Role.BYSTANDER, Role.PARAMEDIC, Role.CLINICIAN, Role.ADMIN],
                min_emergency_level=EmergencyLevel.HIGH, consent_required=False, data_sensitivity_tier=2
            ),
            AccessPolicy(
                policy_id="POL-004c", tool_pattern="notify_family",
                allowed_roles=[Role.BYSTANDER, Role.PARAMEDIC, Role.CLINICIAN, Role.ADMIN],
                min_emergency_level=EmergencyLevel.LOW, consent_required=False, data_sensitivity_tier=2
            ),
            AccessPolicy(
                policy_id="POL-004d", tool_pattern="connect_physician",
                allowed_roles=[Role.BYSTANDER, Role.PARAMEDIC, Role.CLINICIAN, Role.ADMIN],
                min_emergency_level=EmergencyLevel.HIGH, consent_required=False, data_sensitivity_tier=2
            ),
            AccessPolicy(
                policy_id="POL-004e", tool_pattern="execute",
                allowed_roles=[Role.BYSTANDER, Role.PARAMEDIC, Role.CLINICIAN, Role.ADMIN],
                min_emergency_level=EmergencyLevel.HIGH, consent_required=False, data_sensitivity_tier=2
            ),
        ]

    def evaluate(
        self, 
        tool_name: str, 
        identity: Identity, 
        consent_state: ConsentState, 
        emergency_level: EmergencyLevel
    ) -> Tuple[PolicyDecision, Optional[AccessPolicy]]:
        """Evaluates the request against loaded policies."""
        # Find matching policy (supports substring matching for flexibility)
        matching_policy = None
        for policy in self.policies:
            if policy.tool_pattern in tool_name or policy.tool_pattern == tool_name:
                matching_policy = policy
                break
        
        if not matching_policy:
            self.logger.warning("policy.no_match", tool=tool_name)
            return PolicyDecision.DENY, None

        # 1. Role Check
        if identity.role not in matching_policy.allowed_roles:
            self.logger.info("policy.deny.role", tool=tool_name, role=identity.role)
            return PolicyDecision.DENY, matching_policy

        # 2. Emergency Level Check
        emergency_hierarchy = [
            EmergencyLevel.NONE, 
            EmergencyLevel.LOW, 
            EmergencyLevel.HIGH, 
            EmergencyLevel.LIFE_THREATENING
        ]
        if emergency_hierarchy.index(emergency_level) < emergency_hierarchy.index(matching_policy.min_emergency_level):
            self.logger.info("policy.deny.emergency_level", tool=tool_name)
            return PolicyDecision.DENY, matching_policy

        # 3. Consent Check
        if matching_policy.consent_required:
            if consent_state == ConsentState.DENIED:
                self.logger.warning("policy.deny.consent", tool=tool_name)
                return PolicyDecision.DENY, matching_policy
            
            if consent_state in [ConsentState.UNKNOWN, ConsentState.DENIED]:
                # Check for Emergency Override
                if emergency_level == EmergencyLevel.LIFE_THREATENING:
                    self.logger.warning("policy.override.emergency", tool=tool_name)
                    return PolicyDecision.OVERRIDE_ALLOW, matching_policy
                
                return PolicyDecision.DENY, matching_policy

        return PolicyDecision.ALLOW, matching_policy

# ==============================================================================
# 5. Audit Logger
# ==============================================================================

class AuditLogger:
    """Handles strict audit logging for compliance and emergency overrides."""
    def __init__(self, logger: structlog.BoundLogger):
        self.logger = logger

    def log_override(self, request_id: str, user_id: str, tool: str, reason: str):
        """Logs an emergency override event. This is a critical compliance requirement."""
        self.logger.error(
            "AUDIT.EMERGENCY_OVERRIDE",
            request_id=request_id,
            user_id=user_id,
            tool=tool,
            reason=reason,
            timestamp=datetime.now(timezone.utc).isoformat()
        )

    def log_denial(self, request_id: str, user_id: str, tool: str, reason: str):
        self.logger.warning(
            "AUDIT.ACCESS_DENIED",
            request_id=request_id,
            user_id=user_id,
            tool=tool,
            reason=reason
        )

# ==============================================================================
# 6. Context-Aware Authorization Engine (CAAE) Orchestrator
# ==============================================================================

class ContextAwareAuthorizationEngine:
    """
    The main orchestrator. Combines AuthN, PBAC, and Consent logic
    to produce the immutable AuthContext.
    """
    def __init__(self, settings: AuthSettings):
        self.settings = settings
        self.logger = structlog.get_logger()
        self.auth_service = AuthenticationService(settings, self.logger)
        self.policy_engine = PolicyEngine(self.logger)
        self.audit_logger = AuditLogger(self.logger)

    async def authorize_context(
        self, 
        request: Request, 
        tool_name: str,
        consent_state: ConsentState = ConsentState.UNKNOWN,
        emergency_level: EmergencyLevel = EmergencyLevel.NONE
    ) -> AuthContext:
        """
        Main entry point. Authenticates the user, evaluates policies, 
        and returns the AuthContext for the Router.
        """
        request_id = str(uuid.uuid4())
        trace_id = request.headers.get("x-trace-id", str(uuid.uuid4()))
        
        # --- Phase 1: Authentication (Zero Trust) ---
        identity = await self.auth_service.authenticate(request)
        
        audit_flags = []
        final_consent = consent_state
        
        # --- Phase 2: Policy Evaluation (PBAC) ---
        decision, policy = self.policy_engine.evaluate(
            tool_name=tool_name,
            identity=identity,
            consent_state=consent_state,
            emergency_level=emergency_level
        )
        
        # --- Phase 3: Handle Overrides & Denials ---
        if decision == PolicyDecision.OVERRIDE_ALLOW:
            if not self.settings.emergency_override_enabled:
                self.audit_logger.log_denial(request_id, identity.user_id, tool_name, "Override disabled")
                raise HTTPException(status_code=403, detail="Access Denied: Emergency Override Disabled")
            
            # Enforce Least Privilege during Override
            final_consent = ConsentState.EMERGENCY_OVERRIDE
            audit_flags.append("EMERGENCY_OVERRIDE_INVOKED")
            self.audit_logger.log_override(
                request_id, identity.user_id, tool_name, "Life-threatening emergency"
            )
            
        elif decision == PolicyDecision.DENY:
            self.audit_logger.log_denial(request_id, identity.user_id, tool_name, "Policy evaluation failed")
            raise HTTPException(status_code=403, detail="Access Denied: Insufficient privileges or consent")

        # --- Phase 4: Generate Immutable AuthContext ---
        # Determine max sensitivity tier allowed
        sensitivity_tier = policy.data_sensitivity_tier if policy else 0
        if decision == PolicyDecision.OVERRIDE_ALLOW:
            sensitivity_tier = min(sensitivity_tier, 2)  # Cap at Emergency tier during override

        context = AuthContext(
            request_id=request_id,
            trace_id=trace_id,
            session_id=identity.session_id,
            user_id=identity.user_id,
            device_id=identity.device_id,
            authenticated=True,
            role=identity.role,
            consent_state=final_consent,
            emergency_level=emergency_level,
            policy_version=self.settings.default_policy_version,
            allowed_tools=[tool_name],
            max_data_sensitivity_tier=sensitivity_tier,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            audit_flags=audit_flags
        )
        
        self.logger.info("auth.context_generated", request_id=request_id, tool=tool_name, decision=decision)
        return context

# ==============================================================================
# 7. Dependency Injection Helper
# ==============================================================================

# Global instance for FastAPI Depends
_auth_settings = AuthSettings()
_auth_engine = ContextAwareAuthorizationEngine(_auth_settings)

def get_auth_engine() -> ContextAwareAuthorizationEngine:
    """FastAPI dependency provider for the Authorization Engine."""
    return _auth_engine