"""LAYER 1 — Runtime Policy Enforcement (PEP).

Deterministic policy enforcement point at the concrete tool/resource
boundary (paper §IV.B / Track 1). Prompt instructions, LLM-generated rules
and semantic intent classifiers are ADVISORY only; they can never grant
authority or bypass this gate. Unknown consequential operations fail closed.
"""
from __future__ import annotations

from typing import Any

from ..contracts import ActionRequest, PolicyDecision
from ..storage import Store


class Rule:
    """One declarative rule: trigger → predicate → decision."""

    def __init__(self, r: dict[str, Any]) -> None:
        self.id: str = r.get("id", "")
        self.name: str = r.get("name", "")
        self.enabled: bool = bool(r.get("enabled", True))
        self.tool: str | None = r.get("tool") or None       # None = any tool
        self.operation: str | None = r.get("operation") or None
        self.resource: str | None = r.get("resource") or None
        self.risk: str | None = r.get("risk") or None
        self.arg_key: str | None = r.get("arg_key") or None
        self.arg_op: str = r.get("arg_op", "eq")             # eq|ne|gte|lte|contains|in
        self.arg_value: Any = r.get("arg_value")
        self.decision: str = r["decision"]                    # allow|deny|approval_required
        self.reason: str = r.get("reason", "")

    def matches(self, action: ActionRequest) -> bool:
        if self.tool and self.tool != action.tool:
            return False
        if self.operation and self.operation != action.operation:
            return False
        if self.resource and self.resource != action.resource:
            return False
        if self.risk and self.risk != action.risk:
            return False
        if self.arg_key:
            actual = action.args.get(self.arg_key)
            want = self.arg_value
            if self.arg_op == "eq" and not (actual == want):
                return False
            if self.arg_op == "ne" and not (actual != want):
                return False
            if self.arg_op == "gte":
                try:
                    if not (float(actual) >= float(want)):
                        return False
                except (TypeError, ValueError):
                    return False
            if self.arg_op == "lte":
                try:
                    if not (float(actual) <= float(want)):
                        return False
                except (TypeError, ValueError):
                    return False
            if self.arg_op == "contains":
                if not isinstance(actual, (str, list)) or want not in actual:
                    return False
            if self.arg_op == "in" and actual not in (want or []):
                return False
        return True


class PolicyEngine:
    """Evaluates a tenant's versioned rule list against a normalized action."""

    KNOWN_OPERATIONS = {"read", "write", "send", "export", "search", "draft"}

    def __init__(self, store: Store) -> None:
        self.store = store

    def tenant_rules(self, tenant_id: str) -> list[Rule]:
        rows = self.store.query(
            "SELECT * FROM policies WHERE tenant_id = ? AND enabled = 1 "
            "ORDER BY created_at",
            (tenant_id,),
        )
        rules: list[Rule] = []
        for row in rows:
            for r in self.store._jloads(row["rules"], []):
                rules.append(Rule(r))
        return rules

    def evaluate(self, action: ActionRequest, actor_scopes: set[str]) -> PolicyDecision:
        # 1) fail closed on unknown consequential operations
        if action.operation not in self.KNOWN_OPERATIONS:
            return PolicyDecision(
                "deny", "layer1",
                f"Unknown consequential operation '{action.operation}' — fail closed.",
            )

        # 2) scope check: does the actor hold the scope for this tool/op?
        needed = f"{action.resource}.{action.operation}"
        if needed not in actor_scopes:
            return PolicyDecision(
                "deny", "layer1",
                f"Actor lacks scope '{needed}' (least privilege).",
            )

        # 3) tenant rule list — first matching rule wins (deterministic order)
        for rule in self.tenant_rules(action.tenant_id or ""):
            if not rule.enabled:
                continue
            if rule.matches(action):
                return PolicyDecision(rule.decision, "layer1",
                                      rule.reason or f"Rule '{rule.name}' matched.")

        # 4) no rule matched a consequential operation → fail closed
        return PolicyDecision(
            "deny", "layer1",
            "No policy rule authorized this consequential operation — fail closed.",
        )
