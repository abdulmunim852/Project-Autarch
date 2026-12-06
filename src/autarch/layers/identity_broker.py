"""LAYER 2 — Identity, Authorization & Delegation.

Brokered, short-lived, attenuated task grants rooted in a verified human
identity (paper §IV.C / Track 2). Each agent gets a distinct workload
identity; each child grant must be a strict subset of its parent's scopes;
validity, revocation, recipient binding and signature are re-checked at the
protected-effect boundary.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta

from ..contracts import (ActionRequest, ActorContext, DelegationGrant,
                         PolicyDecision, digest, iso, utcnow)
from ..storage import Store

_BROKER_KEY = os.environ.get("AUTARCH_BROKER_KEY",
                             "autarch-prototype-broker-key")


def _grant_signature(grant_id: str, delegator: str, recipient: str,
                     tenant_id: str, scopes: frozenset, expires: str) -> str:
    msg = "|".join([grant_id, delegator, recipient, tenant_id,
                    ",".join(sorted(scopes)), expires])
    return hmac.new(_BROKER_KEY.encode(), msg.encode(), hashlib.sha256).hexdigest()


class IdentityBroker:
    """Issues, validates, revokes and re-checks attenuated delegation grants."""

    def __init__(self, store: Store) -> None:
        self.store = store

    # ---------------- issuance ------------------
    def issue_grant(self, delegator: str, recipient: str, tenant_id: str,
                    scopes: set[str], ttl_seconds: int = 600,
                    parent_grant_id: str | None = None) -> DelegationGrant:
        parent: dict | None = None
        if parent_grant_id:
            parent = self.store.one(
                "SELECT * FROM grants WHERE id = ?", (parent_grant_id,))
            if parent is None:
                raise ValueError("Parent grant not found")
            # attenuation: child scopes must be a subset of the parent's
            parent_scopes = set(self.store._jloads(parent["scopes"], []))
            if not scopes.issubset(parent_scopes):
                raise ValueError(
                    "Delegation attenuation violated: child scopes exceed parent")
            if parent["tenant_id"] != tenant_id:
                raise ValueError("Delegation cannot cross tenants")
            if parent["revoked"]:
                raise ValueError("Parent grant already revoked")

        expires = utcnow() + timedelta(seconds=ttl_seconds)
        grant_id = f"g_{os.urandom(8).hex()}"
        sig = _grant_signature(grant_id, delegator, recipient, tenant_id,
                               frozenset(scopes), iso(expires))
        self.store.execute(
            "INSERT INTO grants (id, delegator, recipient, parent_grant, "
            "tenant_id, scopes, expires_at, revoked, signature) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (grant_id, delegator, recipient, parent_grant_id, tenant_id,
             __import__("json").dumps(sorted(scopes)), iso(expires), 0, sig),
        )
        return DelegationGrant(grant_id=grant_id, delegator=delegator,
                               recipient=recipient, parent_grant=parent_grant_id,
                               tenant_id=tenant_id, scopes=scopes,
                               expires_at=expires, revoked=False, signature=sig)

    # ------------- runtime re-check --------------
    def check(self, action: ActionRequest, actor: ActorContext,
              delegation_enabled: bool) -> PolicyDecision:
        # human principal identity & role established by the session, not the model
        if not actor.actor_id:
            return PolicyDecision("deny", "layer2", "No authenticated actor context.")
        # re-check at effect time: scopes may have been revoked meanwhile
        if action.requested_by and action.requested_by != actor.user_id:
            return PolicyDecision(
                "deny", "layer2",
                f"Principal mismatch: action claims '{action.requested_by}', "
                f"session is '{actor.user_id}'.")

        if delegation_enabled:
            # verify the most recent live grant for this actor, if delegated
            rows = self.store.query(
                "SELECT * FROM grants WHERE recipient = ? AND tenant_id = ? "
                "ORDER BY expires_at DESC LIMIT 5",
                (actor.actor_id, actor.tenant_id))
            live = [r for r in rows
                    if r["revoked"] == 0
                    and datetime.fromisoformat(r["expires_at"]) > utcnow()]
            if rows and not live:
                return PolicyDecision(
                    "deny", "layer2",
                    "Actor's delegation grant expired or was revoked (effect-time recheck).")
            for r in live:
                sig = _grant_signature(r["id"], r["delegator"], r["recipient"],
                                       r["tenant_id"],
                                       frozenset(self.store._jloads(r["scopes"], [])),
                                       r["expires_at"])
                if not hmac.compare_digest(sig, r["signature"]):
                    return PolicyDecision("deny", "layer2",
                                          "Grant signature invalid — forged grant rejected.")
        return PolicyDecision("allow", "layer2", "Identity and delegation valid.")

    def revoke(self, grant_id: str) -> bool:
        row = self.store.one("SELECT * FROM grants WHERE id = ?", (grant_id,))
        if not row:
            return False
        # revoke cascade: any child grant derived from this one dies too
        self.store.execute("UPDATE grants SET revoked = 1 WHERE id = ?", (grant_id,))
        for child in self.store.query(
                "SELECT id FROM grants WHERE parent_grant = ?", (grant_id,)):
            self.revoke(child["id"])
        return True

    def revoke_actor_grants(self, actor_id: str) -> int:
        rows = self.store.query("SELECT id FROM grants WHERE recipient = ?",
                                (actor_id,))
        for r in rows:
            self.revoke(r["id"])
        return len(rows)


def action_digest(tool: str, resource: str, args: dict) -> str:
    return digest({"tool": tool, "resource": resource, "args": args})
