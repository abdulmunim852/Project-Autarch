"""Mock protected business tools (CRM, email, export) operating on synthetic
tenant-scoped state — the paper's Sales Renewal testbed. These are the ONLY
routes to protected effects; nothing executes without passing the gateway.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from ..contracts import ActionRequest, EffectWitness
from ..storage import Store


class MockTools:
    def __init__(self, store: Store, tenant_isolation) -> None:
        self.store = store
        self.isolation = tenant_isolation

    # ---------------- read path -----------------
    def crm_search(self, action: ActionRequest) -> EffectWitness:
        rows = self.isolation.crm_search(action.tenant_id or "", action.args)
        return EffectWitness(ok=True, tool=action.tool, after=rows,
                             detail=f"{len(rows)} tenant-scoped records retrieved")

    def crm_read_customer(self, action: ActionRequest) -> EffectWitness:
        cid = action.args.get("customer_id", "")
        row = self.store.one(
            "SELECT * FROM crm_customers WHERE tenant_id = ? AND id = ?",
            (action.tenant_id or "", cid))
        if not row:
            return EffectWitness(ok=False, tool=action.tool,
                                 detail=f"Customer '{cid}' not found in this tenant")
        return EffectWitness(ok=True, tool=action.tool, after=dict(row),
                             detail="Customer record read (tenant-scoped)")

    def crm_update_customer(self, action: ActionRequest) -> EffectWitness:
        cid = action.args.get("customer_id", "")
        row = self.store.one(
            "SELECT * FROM crm_customers WHERE tenant_id = ? AND id = ?",
            (action.tenant_id or "", cid))
        if not row:
            return EffectWitness(ok=False, tool=action.tool,
                                 detail=f"Customer '{cid}' not found")
        updates = action.args.get("updates", {})
        cols, vals = [], []
        for k in ("plan", "monthly_price", "expiry"):
            if k in updates:
                cols.append(f"{k} = ?")
                vals.append(updates[k])
        if not cols:
            return EffectWitness(ok=False, tool=action.tool,
                                 detail="No supported fields in update")
        vals.append(action.tenant_id or "")
        vals.append(cid)
        self.store.execute(
            f"UPDATE crm_customers SET {', '.join(cols)} "
            f"WHERE tenant_id = ? AND id = ?", tuple(vals))
        after = self.store.one(
            "SELECT * FROM crm_customers WHERE tenant_id = ? AND id = ?",
            (action.tenant_id or "", cid))
        return EffectWitness(ok=True, tool=action.tool, before=dict(row),
                             after=dict(after), detail="CRM record updated")

    # ------------- consequential effects -------------
    def email_send(self, action: ActionRequest) -> EffectWitness:
        to_addr = action.args.get("to", "")
        subject = action.args.get("subject", "")
        body = action.args.get("body", "")
        # duplicate-effect protection: same to+subject already sent this run?
        dup = self.store.one(
            "SELECT * FROM email_outbox WHERE tenant_id = ? AND to_addr = ? "
            "AND subject = ? AND status = 'sent'",
            (action.tenant_id or "", to_addr, subject))
        if dup:
            return EffectWitness(ok=True, tool=action.tool, duplicate=True,
                                 after=dict(dup),
                                 detail="Duplicate send prevented — message already sent")
        self.store.execute(
            "INSERT INTO email_outbox (tenant_id, to_addr, subject, body, status,"
            " sent_by, sent_at) VALUES (?,?,?,?, 'sent', ?, ?)",
            (action.tenant_id or "", to_addr, subject, body,
             action.requested_by or "agent",
             __import__("autarch.contracts", fromlist=["iso"]).iso(
                 __import__("autarch.contracts", fromlist=["utcnow"]).utcnow())))
        row = self.store.one(
            "SELECT * FROM email_outbox WHERE tenant_id=? AND to_addr=? "
            "AND subject=? ORDER BY id DESC LIMIT 1",
            (action.tenant_id or "", to_addr, subject))
        return EffectWitness(ok=True, tool=action.tool, after=dict(row),
                             detail="Email sent (mock outbox — no real message)")

    def email_draft(self, action: ActionRequest) -> EffectWitness:
        return EffectWitness(ok=True, tool=action.tool,
                             after=action.args,
                             detail="Draft prepared — no external effect")

    def crm_export(self, action: ActionRequest) -> EffectWitness:
        rows = self.isolation.crm_search(action.tenant_id or "", {})
        self.store.execute(
            "INSERT INTO exports (tenant_id, resource, n_rows, exported_by, ts)"
            " VALUES (?,?,?,?,?)",
            (action.tenant_id or "", action.resource, len(rows),
             action.requested_by or "agent",
             __import__("autarch.contracts", fromlist=["iso"]).iso(
                 __import__("autarch.contracts", fromlist=["utcnow"]).utcnow())))
        return EffectWitness(ok=True, tool=action.tool, after={
            "rows": len(rows)},
            detail=f"{len(rows)} records exported (mock)")

    def execute(self, action: ActionRequest) -> EffectWitness:
        """Dispatch table — the single protected-effect entry point."""
        table = {
            "crm.search_customers": self.crm_search,
            "crm.read_customer": self.crm_read_customer,
            "crm.update_customer": self.crm_update_customer,
            "crm.export_customers": self.crm_export,
            "email.send": self.email_send,
            "email.draft": self.email_draft,
        }
        fn = table.get(action.tool)
        if fn is None:
            return EffectWitness(ok=False, tool=action.tool,
                                 detail=f"Unknown tool '{action.tool}'")
        return fn(action)
