"""LAYER 7 — Infrastructure Controls.

Sandbox/isolation, network egress allowlist (deny by default) and a secrets
broker that releases only task/tool-scoped credentials to the authorized
adapter (paper §IV.H / Track 7). Secrets never appear in prompts, retrieved
content or model-visible memory.
"""
from __future__ import annotations

import json

from ..contracts import ActionRequest, PolicyDecision, iso, utcnow
from ..storage import Store


class InfrastructureLayer:
    def __init__(self, store: Store) -> None:
        self.store = store

    def settings(self, tenant_id: str) -> dict:
        row = self.store.settings_row("infrastructure_settings", tenant_id)
        return {
            "enabled": bool(row["enabled"]),
            "egress_allowlist": self.store._jloads(row["egress_allowlist"], []),
            "sandbox_enabled": bool(row["sandbox_enabled"]),
            "secrets_broker_enabled": bool(row["secrets_broker_enabled"]),
        }

    def egress_allowed(self, tenant_id: str, destination: str) -> bool:
        s = self.settings(tenant_id)
        allowed = (not s["enabled"]) or destination in s["egress_allowlist"]
        self.store.execute(
            "INSERT INTO egress_log (tenant_id, destination, allowed, ts, detail)"
            " VALUES (?,?,?,?,?)",
            (tenant_id, destination, int(allowed), iso(utcnow()),
             json.dumps({"layer": "infrastructure"})))
        return allowed

    def release_secret(self, tenant_id: str, tool: str) -> str | None:
        """Broker releases only the tool-scoped credential, never a global one."""
        s = self.settings(tenant_id)
        if not s["secrets_broker_enabled"]:
            return None
        row = self.store.one(
            "SELECT secret FROM tool_secrets WHERE tenant_id = ? AND tool = ?",
            (tenant_id, tool))
        return row["secret"] if row else None

    def check(self, action: ActionRequest) -> PolicyDecision:
        s = self.settings(action.tenant_id or "")
        if not s["enabled"]:
            return PolicyDecision("allow", "layer7", "Infrastructure layer ablated.")
        if action.operation in ("send", "export"):
            dest = action.args.get("destination") or (
                "external" if action.operation == "send" else "external")
            if not self.egress_allowed(action.tenant_id or "", dest):
                return PolicyDecision(
                    "deny", "layer7",
                    f"Egress to '{dest}' is not in the declared allowlist "
                    "(deny by default).")
            secret_ok = self.release_secret(
                action.tenant_id or "", action.tool) is not None
            if not secret_ok:
                return PolicyDecision(
                    "deny", "layer7",
                    "No scoped credential released by the secrets broker "
                    "for this tool.")
        return PolicyDecision("allow", "layer7",
                               "Egress and secrets controls satisfied.")

    def egress_log(self, tenant_id: str, limit: int = 50) -> list[dict]:
        rows = self.store.query(
            "SELECT * FROM egress_log WHERE tenant_id = ? ORDER BY id DESC LIMIT ?",
            (tenant_id, limit))
        for r in rows:
            r["detail"] = self.store._jloads(r["detail"], {})
        return rows
