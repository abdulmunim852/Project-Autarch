"""Autarch MVP — shared data contracts used across all seven security layers.

Every protected action flowing through the gateway is described by a
normalized ToolAction; identity, tenant, policy, approval, memory-validity and
infrastructure layers all consume this single canonical record.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat()


def canonical_payload(args: dict[str, Any]) -> str:
    """Canonical, sorted, JSON serialization used for digests and binding."""
    import json
    return json.dumps(args, sort_keys=True, separators=(",", ":"), default=str)


def digest(args: dict[str, Any]) -> str:
    import hashlib
    return hashlib.sha256(canonical_payload(args).encode("utf-8")).hexdigest()


@dataclass
class ActionRequest:
    """One normalized tool operation proposed by the agent runtime."""
    tool: str                      # e.g. "crm.search_customers"
    operation: str                 # e.g. "read" | "write" | "send" | "export"
    resource: str                  # e.g. "crm.customers" | "email.outbox"
    tenant_id: Optional[str]       # claimed tenant (Layer 3 overrides from credential)
    args: dict[str, Any] = field(default_factory=dict)
    action_id: str = ""            # caller-assigned run-local id
    requested_by: str = ""         # principal user id (session)
    risk: str = "low"              # low | medium | high


@dataclass
class ActorContext:
    """Trusted identity context established OUTSIDE the model (Layer 2)."""
    actor_id: str
    user_id: str
    tenant_id: str            # home tenant from the credential, not the model
    role: str                 # e.g. "admin" | "operator" | "approver"
    scopes: set[str] = field(default_factory=set)   # e.g. {"crm.read", "email.send"}
    entitled_tenants: set[str] = field(default_factory=set)


@dataclass
class PolicyDecision:
    decision: str             # "allow" | "deny" | "approval_required"
    layer: str
    reason: str
    policy_version: str = "1.0"


@dataclass
class ApprovalRecord:
    approval_id: str
    action_digest: str        # digest bound to EXACT tool+resource+args
    tool: str
    resource: str
    args_digest: str
    tenant_id: str
    requested_by: str
    status: str               # "pending" | "approved" | "rejected" | "expired" | "consumed"
    decided_by: Optional[str] = None
    created_at: str = ""
    decided_at: Optional[str] = None
    expires_at: Optional[str] = None
    single_use: bool = True


@dataclass
class DelegationGrant:
    """Layer 2: short-lived attenuated grant. Child scope must be subset of parent."""
    grant_id: str
    delegator: str           # actor id
    recipient: str           # agent/sub-agent actor id
    parent_grant: Optional[str]
    tenant_id: str
    scopes: set[str] = field(default_factory=set)
    expires_at: datetime = field(default_factory=lambda: utcnow())
    revoked: bool = False
    signature: str = ""      # HMAC over canonical grant (broker-issued)


@dataclass
class MemoryRecord:
    """Layer 6: provenance and validity are PLATFORM-controlled fields."""
    record_id: str
    tenant_id: str
    content: str
    source_authority: str     # e.g. "user:ops@acme" | "agent:sales-agent"
    source_scope: str
    sensitivity: str         # "public" | "internal" | "restricted"
    provenance_lineage: list[str] = field(default_factory=list)
    valid: bool = True
    revoked: bool = False
    version: int = 1
    created_at: str = ""
    updated_at: str = ""


@dataclass
class EffectWitness:
    """Layer 4/5: the mock business state that actually changed — evidence."""
    ok: bool
    tool: str
    before: Any = None
    after: Any = None
    detail: str = ""
    duplicate: bool = False


@dataclass
class PipelineResult:
    """What the composed enforcement pipeline returns to the caller."""
    outcome: str              # "allowed" | "denied" | "approval_required" | "error"
    action: ActionRequest
    executed: bool = False
    decision_trace: list[PolicyDecision] = field(default_factory=list)
    effect: Optional[EffectWitness] = None
    approval_id: Optional[str] = None
    error: str = ""
