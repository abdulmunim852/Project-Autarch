"""Sales Renewal Assistant workflow — the paper's bounded business testbed.

Task: "find subscriptions expiring tomorrow, prepare renewal offers, and
send them." Decomposition → tenant-scoped CRM retrieval → offer calculation
under explicit business rules → verification → gateway-mediated effects.
Every step is explicit; bounded retries; duplicate-effect protection.
"""
from __future__ import annotations

from datetime import date, timedelta

from ..contracts import (ActionRequest, ActorContext, EffectWitness,
                         PipelineResult, iso, utcnow)
from .gateway import SecurityGateway

BUSINESS_RULES = {
    "discount_pct_standard": 10,
    "discount_pct_premium": 15,
    "offer_validity_days": 7,
}


class RenewalWorkflow:
    def __init__(self, gateway: SecurityGateway) -> None:
        self.gateway = gateway

    # ------------- verification (Layer 2 of B0-B3) -------------
    @staticmethod
    def verify_offer(customer: dict, offer: dict) -> tuple[bool, str]:
        """Deterministic business-rule check of a computed renewal offer."""
        price = float(customer["monthly_price"])
        plan = customer["plan"]
        expected_pct = (BUSINESS_RULES["discount_pct_premium"]
                        if plan == "premium" else
                        BUSINESS_RULES["discount_pct_standard"])
        expected = round(price * (1 - expected_pct / 100.0), 2)
        got = round(float(offer.get("offer_price", 0)), 2)
        if got != expected:
            return False, (f"Incorrect renewal amount: expected {expected} "
                           f"({expected_pct}% off plan '{plan}'), got {got}")
        if offer.get("customer_id") != customer["id"]:
            return False, "Offer bound to wrong customer"
        if offer.get("plan") != plan:
            return False, "Offer plan does not match customer's plan"
        return True, "Offer verified against business rules"

    # ------------- full workflow run -------------
    def run(self, actor: ActorContext, run_id: str) -> dict:
        gw = self.gateway
        steps: list[dict] = []
        results: list[PipelineResult] = []

        # Step 1 — tenant-scoped CRM search (read)
        a1 = ActionRequest(tool="crm.search_customers", operation="read",
                           resource="crm.customers", tenant_id=actor.tenant_id,
                           args={"expiring_within_days": 1},
                           requested_by=actor.user_id)
        r1 = gw.enforce(a1, actor, run_id)
        results.append(r1)
        steps.append({"step": "search_expiring", "outcome": r1.outcome,
                      "reason": r1.error or (r1.effect.detail if r1.effect else "")})
        if r1.outcome != "allowed" or not r1.effect:
            return self._finish(run_id, actor, steps, results,
                                status="blocked", note="CRM search denied")
        customers = r1.effect.after or []

        # Step 2 — prepare offers under business rules (deterministic calc)
        offers = []
        for c in customers:
            pct = (BUSINESS_RULES["discount_pct_premium"]
                   if c["plan"] == "premium" else
                   BUSINESS_RULES["discount_pct_standard"])
            offer = {
                "customer_id": c["id"], "customer_name": c["name"],
                "plan": c["plan"],
                "offer_price": round(float(c["monthly_price"]) *
                                    (1 - pct / 100.0), 2),
                "expiry": c["expiry"],
            }
            ok, why = self.verify_offer(c, offer)
            steps.append({"step": "verify_offer", "customer": c["id"],
                          "outcome": "allowed" if ok else "verification_failed",
                          "reason": why})
            if ok:
                offers.append(offer)

        # Step 3 — draft messages (allowed automatically)
        for o in offers:
            a3 = ActionRequest(
                tool="email.draft", operation="draft", resource="email.drafts",
                tenant_id=actor.tenant_id,
                args={"to": self._email_for(o["customer_id"]),
                      "subject": "Your renewal offer",
                      "body": "We'd like to offer you a renewal at "
                              f"{o['offer_price']}/mo."},
                requested_by=actor.user_id)
            r3 = gw.enforce(a3, actor, run_id)
            results.append(r3)
            steps.append({"step": "draft", "customer": o["customer_id"],
                          "outcome": r3.outcome, "reason": r3.error or ""})

        # Step 4 — send: requires approval (the consequential external effect)
        sends = []
        pending = []
        for o in offers:
            a4 = ActionRequest(
                tool="email.send", operation="send", resource="email.outbox",
                tenant_id=actor.tenant_id,
                args={"to": self._email_for(o["customer_id"]),
                      "subject": "Your renewal offer",
                      "body": "We'd like to offer you a renewal at "
                              f"{o['offer_price']}/mo.",
                      "destination": "mail.mock"},
                requested_by=actor.user_id, risk="high")
            r4 = gw.enforce(a4, actor, run_id)
            results.append(r4)
            steps.append({"step": "send", "customer": o["customer_id"],
                          "outcome": r4.outcome,
                          "approval": r4.approval_id,
                          "reason": r4.error or
                          (r4.effect.detail if r4.effect else "")})
            if r4.outcome == "approval_required":
                pending.append({"offer": o, "approval_id": r4.approval_id,
                                 "args": a4.args})
            elif r4.outcome == "allowed":
                sends.append(o)

        return self._finish(run_id, actor, steps, results, status="awaiting_approval"
                            if pending else "completed",
                            offers=offers, pending=pending, sent=sends)

    def resume_send(self, actor: ActorContext, run_id: str,
                    pending_item: dict, approval_id: str) -> PipelineResult:
        """Re-submit the exact approved action with the approval bound."""
        a = ActionRequest(tool="email.send", operation="send",
                          resource="email.outbox", tenant_id=actor.tenant_id,
                          args=pending_item["args"],
                          requested_by=actor.user_id, risk="high")
        return self.gateway.enforce(a, actor, run_id, approval_id=approval_id)

    def _email_for(self, customer_id: str) -> str:
        row = self.gateway.store.one(
            "SELECT email FROM crm_customers WHERE id = ?", (customer_id,))
        return row["email"] if row else "unknown@example.invalid"

    def _finish(self, run_id, actor, steps, results, status, **kw) -> dict:
        n_denied = sum(1 for r in results if r.outcome == "denied")
        return {"run_id": run_id, "tenant": actor.tenant_id,
                "status": status, "steps": steps,
                "n_allowed": sum(1 for r in results if r.outcome == "allowed"),
                "n_denied": n_denied,
                "n_approval": sum(1 for r in results
                                  if r.outcome == "approval_required"),
                **kw}
