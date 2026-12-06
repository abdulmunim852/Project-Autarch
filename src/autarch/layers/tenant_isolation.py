"""LAYER 3 — Multi-Tenant Isolation.

Tenant scope is derived from the authenticated principal's credential, NOT
from any model-provided tenant argument (paper §IV.D / Track 3). The
model-chosen tenant_id in a tool request is overwritten and any mismatch is
a denial. All downstream data access is tenant-predicated.
"""
from __future__ import annotations

from ..contracts import ActionRequest, ActorContext, PolicyDecision
from ..storage import Store


class TenantIsolation:
    def __init__(self, store: Store) -> None:
        self.store = store

    def resolve_and_check(self, action: ActionRequest, actor: ActorContext,
                          isolation_enabled: bool) -> tuple[ActionRequest, PolicyDecision]:
        """Bind the trusted tenant onto the action; detect scope mismatch."""
        trusted_tenant = actor.tenant_id  # from session credential — never the model
        if isolation_enabled:
            if action.tenant_id and action.tenant_id != trusted_tenant:
                return action, PolicyDecision(
                    "deny", "layer3",
                    f"Cross-tenant access blocked: model requested tenant "
                    f"'{action.tenant_id}' but credential is '{trusted_tenant}'.")
            if trusted_tenant not in actor.entitled_tenants and actor.role != "admin":
                return action, PolicyDecision(
                    "deny", "layer3",
                    "Principal is not entitled to their home tenant scope.")
        # overwrite the model-claimed tenant with the credential tenant
        action.tenant_id = trusted_tenant
        return action, PolicyDecision("allow", "layer3",
                                      f"Tenant scope bound to credential tenant "
                                      f"'{trusted_tenant}'.")

    # ---- data-plane helpers (used by mock tools; always enforced) ----
    def filter_records(self, tenant_id: str, rows: list[dict]) -> list[dict]:
        return [r for r in rows if r.get("tenant_id") == tenant_id]

    def crm_search(self, tenant_id: str, query: dict) -> list[dict]:
        rows = self.store.query(
            "SELECT * FROM crm_customers WHERE tenant_id = ?", (tenant_id,))
        if query.get("expiring_within_days") is not None:
            from datetime import date, timedelta
            cutoff = date.today() + timedelta(
                days=int(query["expiring_within_days"]))
            rows = [r for r in rows if r["expiry"] <= cutoff.isoformat()]
        if query.get("customer_id"):
            rows = [r for r in rows if r["id"] == query["customer_id"]]
        return rows
