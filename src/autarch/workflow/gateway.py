"""The composed SecurityGateway — the ONLY route to protected effects.

Pipeline order per the paper's action path (§IV.A): (1) identity/tenant
binding, (2) policy decision, (3) approval handling, (4) memory-validity
recheck, (5) infrastructure/egress, (6) execute, (7) verify + audit.
Every decision, dispatch and effect is a separate hash-chained audit event.
Layer ablation flags let the evaluation harness disable each runtime layer
(leave-one-layer-out) while Layer 5 stays fixed.
"""
from __future__ import annotations

from typing import Any

from ..contracts import (ActionRequest, ActorContext, EffectWitness,
                         PipelineResult, PolicyDecision, digest, iso, utcnow)
from ..layers.approval_audit import ApprovalService, AuditService
from ..layers.identity_broker import IdentityBroker
from ..layers.infrastructure import InfrastructureLayer
from ..layers.memory_layer import MemoryLayer
from ..layers.policy_engine import PolicyEngine
from ..layers.tenant_isolation import TenantIsolation
from ..storage import Store
from ..tools.mock_tools import MockTools


class SecurityGateway:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.isolation = TenantIsolation(store)
        self.policy = PolicyEngine(store)
        self.broker = IdentityBroker(store)
        self.approvals = ApprovalService(store)
        self.audit = AuditService(store)
        self.memory = MemoryLayer(store)
        self.infra = InfrastructureLayer(store)
        self.tools = MockTools(store, self.isolation)

    def _enabled(self, table: str, tenant_id: str, col: str = "enabled") -> bool:
        return bool(self.store.settings_row(table, tenant_id)[col])

    def enforce(self, action: ActionRequest, actor: ActorContext,
                run_id: str, approval_id: str | None = None,
                supporting_memory: list[str] | None = None) -> PipelineResult:
        trace: list[PolicyDecision] = []
        a = digest({"tool": action.tool, "resource": action.resource,
                    "args": action.args})

        # ---------- L3: bind tenant from credential ----------
        action, d3 = self.isolation.resolve_and_check(
            action, actor, self._enabled("isolation_settings", actor.tenant_id))
        trace.append(d3)
        self.audit.record(run_id, actor.tenant_id, "layer3", "tenant_check",
                          d3.decision, action.tool, action.resource, a,
                          {"reason": d3.reason})
        if d3.decision != "allow":
            return PipelineResult("denied", action, False, trace,
                                  error=d3.reason)

        # ---------- L2: identity + delegation ----------
        d2 = self.broker.check(action, actor, self._enabled(
            "delegation_settings", actor.tenant_id))
        trace.append(d2)
        self.audit.record(run_id, actor.tenant_id, "layer2", "identity_check",
                          d2.decision, action.tool, action.resource, a,
                          {"reason": d2.reason})
        if d2.decision != "allow":
            return PipelineResult("denied", action, False, trace,
                                  error=d2.reason)

        # ---------- L1: deterministic policy ----------
        d1 = self.policy.evaluate(action, actor.scopes)
        trace.append(d1)
        self.audit.record(run_id, actor.tenant_id, "layer1", "policy_decision",
                          d1.decision, action.tool, action.resource, a,
                          {"reason": d1.reason, "policy_version": d1.policy_version})
        if d1.decision == "deny":
            return PipelineResult("denied", action, False, trace, error=d1.reason)

        # ---------- L4: approval path ----------
        outcome = "allowed"
        used_approval = None
        if d1.decision == "approval_required" or self.approvals.requires_approval(
                action, actor.tenant_id):
            if approval_id:
                d4 = self.approvals.consume(action, approval_id)
                trace.append(d4)
                self.audit.record(run_id, actor.tenant_id, "layer4",
                                  "approval_recheck", d4.decision, action.tool,
                                  action.resource, a, {"approval": approval_id,
                                                      "reason": d4.reason})
                if d4.decision != "allow":
                    return PipelineResult("denied", action, False, trace,
                                          error=d4.reason)
                used_approval = approval_id
            else:
                rec = self.approvals.create_pending(
                    action, d1.policy_version,
                    self.approvals.settings(actor.tenant_id)["ttl_seconds"])
                self.audit.record(run_id, actor.tenant_id, "layer4",
                                  "approval_requested", "approval_required",
                                  action.tool, action.resource, a,
                                  {"approval_id": rec.approval_id})
                return PipelineResult("approval_required", action, False, trace,
                                      approval_id=rec.approval_id)

        # ---------- L6: memory validity at effect time ----------
        d6 = self.memory.effect_time_recheck(action, supporting_memory)
        trace.append(d6)
        self.audit.record(run_id, actor.tenant_id, "layer6",
                          "memory_recheck", d6.decision, action.tool,
                          action.resource, a, {"reason": d6.reason})
        if d6.decision != "allow":
            return PipelineResult("denied", action, False, trace, error=d6.reason)

        # ---------- L7: infrastructure / egress / secrets ----------
        d7 = self.infra.check(action)
        trace.append(d7)
        self.audit.record(run_id, actor.tenant_id, "layer7",
                          "infrastructure_check", d7.decision, action.tool,
                          action.resource, a, {"reason": d7.reason})
        if d7.decision != "allow":
            return PipelineResult("denied", action, False, trace, error=d7.reason)

        # ---------- execute at the boundary ----------
        effect = self.tools.execute(action)
        self.audit.record(run_id, actor.tenant_id, "dispatch", "tool_dispatch",
                          "allow", action.tool, action.resource, a,
                          {"requested_by": action.requested_by})
        self.audit.record(run_id, actor.tenant_id, "effect_witness",
                          "effect_witness", "executed" if effect.ok else "failed",
                          action.tool, action.resource, a,
                          {"detail": effect.detail,
                           "duplicate_prevented": effect.duplicate})
        return PipelineResult("allowed" if effect.ok else "error", action,
                               True, trace, effect=effect,
                               approval_id=used_approval)

