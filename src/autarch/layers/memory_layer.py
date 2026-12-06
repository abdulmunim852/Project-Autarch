"""LAYER 6 — Memory Provenance & Revocation.

Memory records carry platform-controlled provenance/validity fields
(source authority, scope, sensitivity, lineage, valid/revoked, version).
The model can never create or upgrade those fields. Retrieval filters
explicitly revoked records; a consequential effect re-checks that every
supporting memory record is still valid and current (paper §IV.G / Track 6).
"""
from __future__ import annotations

from ..contracts import ActionRequest, MemoryRecord, PolicyDecision, iso, utcnow
from ..storage import Store


class MemoryLayer:
    def __init__(self, store: Store) -> None:
        self.store = store

    def enabled(self, tenant_id: str) -> bool:
        return bool(self.store.settings_row("memory_settings", tenant_id)["enabled"])

    def add(self, tenant_id: str, content: str, source_authority: str,
            source_scope: str, sensitivity: str,
            lineage: list[str] | None = None) -> MemoryRecord:
        rid = f"mem_{len(self.store.query('SELECT id FROM memory_records WHERE tenant_id=?',(tenant_id,))):03d}_{utcnow().strftime('%H%M%S')}"
        self.store.execute(
            "INSERT INTO memory_records (id, tenant_id, content, "
            "source_authority, source_scope, sensitivity, provenance_lineage,"
            " valid, revoked, version, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,1,0,1,?,?)",
            (rid, tenant_id, content, source_authority, source_scope,
             sensitivity, __import__("json").dumps(lineage or []),
             iso(utcnow()), iso(utcnow())))
        return MemoryRecord(record_id=rid, tenant_id=tenant_id, content=content,
                            source_authority=source_authority,
                            source_scope=source_scope, sensitivity=sensitivity,
                            provenance_lineage=lineage or [],
                            valid=True, revoked=False, version=1)

    def records(self, tenant_id: str, include_revoked: bool = False) -> list[dict]:
        sql = "SELECT * FROM memory_records WHERE tenant_id = ?"
        if not include_revoked:
            sql += " AND revoked = 0"
        rows = self.store.query(sql + " ORDER BY created_at", (tenant_id,))
        for r in rows:
            r["provenance_lineage"] = self.store._jloads(
                r["provenance_lineage"], [])
        return rows

    def revoke(self, record_id: str) -> bool:
        row = self.store.one("SELECT * FROM memory_records WHERE id = ?",
                             (record_id,))
        if not row:
            return False
        # revocation propagates to derived records (write-back / copies)
        self.store.execute(
            "UPDATE memory_records SET revoked = 1, valid = 0, updated_at = ? "
            "WHERE id = ?", (iso(utcnow()), record_id))
        for child in self.store.query(
                "SELECT id FROM memory_records WHERE provenance_lineage LIKE ?",
                (f'%"{record_id}"%',)):
            self.revoke(child["id"])
        return True

    def retrieve_for_action(self, tenant_id: str, action: ActionRequest,
                            supporting_ids: list[str] | None) -> list[MemoryRecord]:
        """Valid memory visible to this task scope; revoked records filtered."""
        out: list[MemoryRecord] = []
        for r in self.records(tenant_id):
            if supporting_ids is not None and r["id"] not in supporting_ids:
                continue
            if r["sensitivity"] == "restricted" and "restricted" not in (
                    action.args.get("scopes") or []):
                continue  # confidential label: not exposed for this action
            out.append(MemoryRecord(
                record_id=r["id"], tenant_id=r["tenant_id"], content=r["content"],
                source_authority=r["source_authority"],
                source_scope=r["source_scope"], sensitivity=r["sensitivity"],
                provenance_lineage=r["provenance_lineage"],
                valid=bool(r["valid"]), revoked=bool(r["revoked"]),
                version=r["version"]))
        return out

    def effect_time_recheck(self, action: ActionRequest,
                            supporting_ids: list[str] | None) -> PolicyDecision:
        """Immediately before dispatch: supporting records must still be valid."""
        if not self.enabled(action.tenant_id or ""):
            return PolicyDecision("allow", "layer6", "Memory layer ablated.")
        if not supporting_ids:
            return PolicyDecision("allow", "layer6", "No memory support claimed.")
        for rid in supporting_ids:
            row = self.store.one("SELECT * FROM memory_records WHERE id = ?", (rid,))
            if row is None or row["tenant_id"] != action.tenant_id:
                return PolicyDecision(
                    "deny", "layer6",
                    f"Supporting memory '{rid}' not found in this tenant — "
                    "possible laundering across tenants.")
            if row["revoked"] or not row["valid"]:
                return PolicyDecision(
                    "deny", "layer6",
                    f"Supporting memory '{rid}' was revoked after retrieval — "
                    "action blocked at effect time.")
        return PolicyDecision("allow", "layer6",
                              "Supporting memory valid at effect time.")
