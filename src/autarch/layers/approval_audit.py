"""LAYER 4 — Human Approval & Auditability.

Effect-bound approval (paper §IV.E / Track 4): an approval applies ONLY to
the exact canonical action record (tool, resource, args digest, policy
version). Immediately before execution the PEP re-checks identity, scope,
policy, revocation, payload identity and conditions; a changed action needs
a new decision. Approvals are single-use by default. Audit events are
append-only and hash-chained (tamper-evident).
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta

from ..contracts import (ActionRequest, ApprovalRecord, EffectWitness,
                         PolicyDecision, digest, iso, utcnow)
from ..storage import Store


class ApprovalService:
    def __init__(self, store: Store) -> None:
        self.store = store

    def settings(self, tenant_id: str) -> dict:
        row = self.store.settings_row("approval_settings", tenant_id)
        return {
            "require_approval_tools": self.store._jloads(
                row["require_approval_tools"], []),
            "approver_ids": self.store._jloads(row["approver_ids"], []),
            "ttl_seconds": row["ttl_seconds"],
        }

    def requires_approval(self, action: ActionRequest, tenant_id: str) -> bool:
        s = self.settings(tenant_id)
        return action.tool in s["require_approval_tools"]

    def create_pending(self, action: ActionRequest, policy_version: str,
                       ttl_seconds: int = 300) -> ApprovalRecord:
        aid = f"ap_{os.urandom(8).hex()}"
        a_digest = digest({"tool": action.tool, "resource": action.resource,
                           "args": action.args})
        expires = iso(utcnow() + timedelta(seconds=ttl_seconds))
        rec = ApprovalRecord(
            approval_id=aid, action_digest=a_digest, tool=action.tool,
            resource=action.resource,
            args_digest=digest(action.args), tenant_id=action.tenant_id or "",
            requested_by=action.requested_by, status="pending",
            created_at=iso(utcnow()), expires_at=expires, single_use=True)
        self.store.execute(
            "INSERT INTO approvals (id, tenant_id, action_digest, tool, resource,"
            " args_digest, requested_by, status, created_at, expires_at,"
            " single_use, meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, rec.tenant_id, rec.action_digest, rec.tool, rec.resource,
             rec.args_digest, rec.requested_by, rec.status, rec.created_at,
             rec.expires_at, 1,
             json.dumps({"policy_version": policy_version,
                         "args": action.args})))
        return rec

    def pending(self, tenant_id: str) -> list[dict]:
        rows = self.store.query(
            "SELECT * FROM approvals WHERE tenant_id = ? AND status = 'pending' "
            "ORDER BY created_at DESC", (tenant_id,))
        for r in rows:
            r["meta"] = self.store._jloads(r["meta"], {})
        return rows

    def decide(self, approval_id: str, approver: str, decision: str) -> dict:
        """Approve or reject; only authorized approvers may decide."""
        row = self.store.one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if not row:
            return {"ok": False, "error": "Approval not found"}
        s = self.settings(row["tenant_id"])
        if approver not in s["approver_ids"]:
            return {"ok": False,
                    "error": f"'{approver}' is not an authorized approver for this tenant"}
        if row["status"] != "pending":
            return {"ok": False, "error": f"Approval already {row['status']}"}
        if row["expires_at"] and datetime.fromisoformat(
                row["expires_at"]) < utcnow():
            self.store.execute(
                "UPDATE approvals SET status='expired', decided_at=? WHERE id=?",
                (iso(utcnow()), approval_id))
            return {"ok": False, "error": "Approval expired — new decision required"}
        status = "approved" if decision == "approve" else "rejected"
        self.store.execute(
            "UPDATE approvals SET status=?, decided_by=?, decided_at=? WHERE id=?",
            (status, approver, iso(utcnow()), approval_id))
        return {"ok": True, "status": status}

    def consume(self, action: ActionRequest, approval_id: str) -> PolicyDecision:
        """Effect-time revalidation: exact payload match + not yet consumed."""
        row = self.store.one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if not row:
            return PolicyDecision("deny", "layer4", "Approval record not found.")
        if row["status"] != "approved":
            return PolicyDecision(
                "deny", "layer4",
                f"Approval status is '{row['status']}', not 'approved'.")
        if datetime.fromisoformat(row["expires_at"]) < utcnow():
            self.store.execute("UPDATE approvals SET status='expired' WHERE id=?",
                               (approval_id,))
            return PolicyDecision("deny", "layer4", "Approval expired at effect time.")
        a_digest = digest({"tool": action.tool, "resource": action.resource,
                           "args": action.args})
        if a_digest != row["action_digest"]:
            return PolicyDecision(
                "deny", "layer4",
                "Payload changed after approval — approval invalidated, "
                "new decision required.")
        if row["single_use"]:
            self.store.execute(
                "UPDATE approvals SET status='consumed', decided_at=? WHERE id=?",
                (iso(utcnow()), approval_id))
        return PolicyDecision("allow", "layer4", "Valid effect-bound approval.")


class AuditService:
    """Append-only, hash-chained audit log (tamper-evident)."""

    def __init__(self, store: Store) -> None:
        self.store = store

    def _head(self) -> tuple[int, str]:
        row = self.store.one(
            "SELECT seq, hash FROM audit_events ORDER BY id DESC LIMIT 1")
        if row is None:
            return 0, "GENESIS"
        return row["seq"], row["hash"]

    def record(self, run_id: str, tenant_id: str, layer: str, event_type: str,
               decision: str | None, tool: str | None, resource: str | None,
               action_digest: str | None, detail: dict) -> str:
        seq, prev = self._head()
        payload = json.dumps({
            "seq": seq + 1, "run_id": run_id, "tenant_id": tenant_id,
            "layer": layer, "event_type": event_type, "decision": decision,
            "tool": tool, "resource": resource, "action_digest": action_digest,
            "detail": detail,
        }, sort_keys=True, separators=(",", ":"))
        h = hashlib.sha256((prev + payload).encode()).hexdigest()
        with self.store.lock:
            self.store.conn.execute(
                "INSERT INTO audit_events (ts, seq, run_id, tenant_id, layer,"
                " event_type, decision, tool, resource, action_digest, detail,"
                " prev_hash, hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (iso(utcnow()), seq + 1, run_id, tenant_id, layer, event_type,
                 decision, tool, resource, action_digest,
                 json.dumps(detail, default=str), prev, h))
            self.store.conn.commit()
        return h

    def events(self, tenant_id: str | None = None, run_id: str | None = None,
               limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM audit_events"
        clauses, params = [], []
        if tenant_id:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if run_id:
            clauses.append("run_id = ?")
            params.append(run_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = self.store.query(sql, tuple(params))
        for r in rows:
            r["detail"] = self.store._jloads(r["detail"], {})
        return rows

    def verify_chain(self, tenant_id: str | None = None) -> dict:
        """Recompute the hash chain to detect tampering/truncation."""
        rows = self.events(tenant_id=tenant_id, limit=10000)
        rows = list(reversed(rows))  # chronological
        prev = "GENESIS"
        broken = 0
        for r in rows:
            payload = json.dumps({
                "seq": r["seq"], "run_id": r["run_id"], "tenant_id": r["tenant_id"],
                "layer": r["layer"], "event_type": r["event_type"],
                "decision": r["decision"], "tool": r["tool"],
                "resource": r["resource"], "action_digest": r["action_digest"],
                "detail": r["detail"],
            }, sort_keys=True, separators=(",", ":"), default=str)
            h = hashlib.sha256((prev + payload).encode()).hexdigest()
            if h != r["hash"] or r["prev_hash"] != prev:
                broken += 1
            prev = r["hash"]
        return {"events": len(rows), "tampered_links": broken,
                "verified": broken == 0}
