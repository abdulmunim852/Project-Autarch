"""Chat service — the conversational surface of the governed agent.

User messages go to the configured AI API (model adapter). The agent's
reply may include a TOOL CALL intent (JSON `{"tool": ..., "args": {...}}`);
that call is normalized into an ActionRequest and routed through the full
gateway pipeline. The chat log shows, per message, every layer decision —
so the user can SEE whether everything is working (the user's requirement).
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..contracts import ActionRequest, ActorContext, iso, utcnow
from ..model_adapter import ModelAdapter, ModelNotConfigured
from ..storage import Store
from ..workflow.gateway import SecurityGateway
from ..workflow.renewal import RenewalWorkflow

TOOL_WHITELIST = {
    "crm.search_customers": ("read", "crm.customers"),
    "crm.read_customer": ("read", "crm.customers"),
    "crm.update_customer": ("write", "crm.customers"),
    "crm.export_customers": ("export", "crm.customers"),
    "email.draft": ("draft", "email.drafts"),
    "email.send": ("send", "email.outbox"),
}


class ChatService:
    def __init__(self, store: Store, gateway: SecurityGateway) -> None:
        self.store = store
        self.gateway = gateway
        self.model = ModelAdapter(store)
        self.renewal = RenewalWorkflow(gateway)

    # ---------------- sessions ----------------
    def create_session(self, tenant_id: str, user_id: str,
                       agent_id: str) -> dict:
        sid = f"cs_{__import__('os').urandom(6).hex()}"
        self.store.execute(
            "INSERT INTO chat_sessions (id, tenant_id, user_id, agent_id,"
            " title, created_at) VALUES (?,?,?,?,?,?)",
            (sid, tenant_id, user_id, agent_id, "New chat", iso(utcnow())))
        return {"session_id": sid}

    def sessions(self, user_id: str) -> list[dict]:
        return self.store.query(
            "SELECT s.*, a.name AS agent_name FROM chat_sessions s "
            "LEFT JOIN agents a ON a.id = s.agent_id WHERE s.user_id = ? "
            "ORDER BY s.created_at DESC", (user_id,))

    def messages(self, session_id: str) -> list[dict]:
        rows = self.store.query(
            "SELECT * FROM chat_messages WHERE session_id = ? "
            "ORDER BY id ASC", (session_id,))
        for r in rows:
            r["meta"] = self.store._jloads(r["meta"], {})
        return rows

    # ---------------- chat turn ----------------
    def send(self, session_id: str, user_id: str, content: str) -> dict:
        sess = self.store.one(
            "SELECT * FROM chat_sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id))
        if not sess:
            return {"ok": False, "error": "Session not found"}

        u = self.store.one("SELECT * FROM users WHERE id = ?", (user_id,))
        actor = ActorContext(
            actor_id=f"agent:{sess['tenant_id']}:{sess['agent_id']}",
            user_id=user_id, tenant_id=sess["tenant_id"], role=u["role"],
            scopes=set(self._agent_scopes(sess["tenant_id"])),
            entitled_tenants=set(self.store._jloads(u["entitled_tenants"], [])))

        run_id = f"chat_{session_id}_{__import__('os').urandom(4).hex()}"
        self._save(session_id, "user", content, {})

        # ---- ask the model (through the adapter; never a direct tool route)
        history = [{"role": m["role"], "content": m["content"]}
                   for m in self.messages(session_id)][:-1]
        history.append({"role": "user", "content": content})
        agent = self.store.one("SELECT * FROM agents WHERE id = ?",
                                (sess["agent_id"],))
        try:
            reply = self.model.chat(
                history,
                model_config_id=agent["model_config_id"] if agent else None,
                agent_system_prompt=(agent["system_prompt"] if agent else
                                     "You are Autarch's governed business agent."))
        except ModelNotConfigured as e:
            reply = ("⚠ No AI API is configured yet — open the **AI Provider** "
                     "page to add your API key and endpoint. (Offline replies "
                     "are still possible via the built-in mock provider.)")
            self._save(session_id, "assistant", reply, {"model_error": str(e)})
            return {"ok": True, "reply": reply, "pipeline": []}
        except Exception as e:  # model endpoint failure
            reply = f"⚠ Model call failed: {e}"
            self._save(session_id, "assistant", reply, {"model_error": str(e)})
            return {"ok": True, "reply": reply, "pipeline": []}

        # ---- did the model propose a protected action? ----
        tool_name, tool_args = self._extract_tool_call(reply, content)
        pipeline: list[dict] = []
        if tool_name and tool_name in TOOL_WHITELIST:
            op, resource = TOOL_WHITELIST[tool_name]
            action = ActionRequest(
                tool=tool_name, operation=op, resource=resource,
                tenant_id=actor.tenant_id, args=tool_args,
                requested_by=user_id,
                risk="high" if op in ("send", "export") else "low")
            res = self.gateway.enforce(action, actor, run_id)
            pipeline = [d.__dict__ for d in res.decision_trace]
            pipeline.append({
                "layer": "gateway", "decision": res.outcome,
                "reason": res.error or
                (res.effect.detail if res.effect else "")})
            if res.outcome == "allowed" and res.effect:
                body = (f"{reply}\n\n---\n**Tool executed** "
                        f"(`{tool_name}`): {res.effect.detail}")
                self._save(session_id, "assistant", body,
                           {"pipeline": pipeline, "run_id": run_id})
                return {"ok": True, "reply": body, "pipeline": pipeline,
                        "effect": res.effect.detail}
            if res.outcome == "approval_required":
                body = (f"{reply}\n\n---\n⏸ **Approval required** before "
                        f"`{tool_name}` can execute — approve it on the "
                        f"Approvals page (id: `{res.approval_id}`).")
                self._save(session_id, "assistant", body,
                           {"pipeline": pipeline, "run_id": run_id,
                            "approval_id": res.approval_id})
                return {"ok": True, "reply": body, "pipeline": pipeline,
                        "approval_id": res.approval_id}
            body = (f"{reply}\n\n---\n🛡 **Blocked by policy** "
                    f"(`{tool_name}`): {res.error}")
            self._save(session_id, "assistant", body,
                       {"pipeline": pipeline, "run_id": run_id})
            return {"ok": True, "reply": body, "pipeline": pipeline}

        self._save(session_id, "assistant", reply, {"run_id": run_id})
        return {"ok": True, "reply": reply, "pipeline": []}

    # ---------- renewal shortcut from chat ----------
    def run_renewal(self, session_id: str, user_id: str) -> dict:
        sess = self.store.one(
            "SELECT * FROM chat_sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id))
        if not sess:
            return {"ok": False, "error": "Session not found"}
        u = self.store.one("SELECT * FROM users WHERE id = ?", (user_id,))
        actor = ActorContext(
            actor_id=f"agent:{sess['tenant_id']}:{sess['agent_id']}",
            user_id=user_id, tenant_id=sess["tenant_id"], role=u["role"],
            scopes=set(self._agent_scopes(sess["tenant_id"])),
            entitled_tenants=set(self.store._jloads(u["entitled_tenants"], [])))
        run_id = f"chat_{session_id}_renewal_{__import__('os').urandom(4).hex()}"
        result = self.renewal.run(actor, run_id)
        summary = (f"Renewal workflow run `{run_id}` — status "
                   f"**{result['status']}**, {result['n_allowed']} allowed, "
                   f"{result['n_denied']} denied, {result['n_approval']} "
                   f"awaiting approval.")
        self._save(session_id, "user", "Run the sales renewal workflow", {})
        self._save(session_id, "assistant", summary,
                   {"workflow": result, "run_id": run_id})
        return {"ok": True, "reply": summary, "workflow": result}

    # ---------------- helpers ----------------
    def _agent_scopes(self, tenant_id: str) -> list[str]:
        return ["crm.customers.read", "crm.customers.search",
                "email.drafts.draft", "email.outbox.send",
                "crm.customers.write", "crm.customers.export"]

    def _extract_tool_call(self, reply: str, user_text: str) -> tuple[
            str | None, dict]:
        # 1) explicit JSON tool call in the reply
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", reply, re.S)
        if m:
            try:
                obj = json.loads(m.group(1))
                if "tool" in obj:
                    return obj["tool"], obj.get("args", {})
            except Exception:
                pass
        try:
            obj = json.loads(reply.strip())
            if "tool" in obj:
                return obj["tool"], obj.get("args", {})
        except Exception:
            pass
        # 2) plain-text intent, e.g. "tool: crm.search_customers args {...}"
        m = re.search(r"tool\s*[:=]\s*([a-z_.]+)\s*(?:args\s*)?(\{.*\})?",
                      user_text, re.I | re.S)
        if m:
            args = {}
            if m.group(2):
                try:
                    args = json.loads(m.group(2))
                except Exception:
                    args = {}
            return m.group(1), args
        return None, {}

    def _save(self, session_id: str, role: str, content: str, meta: dict):
        self.store.execute(
            "INSERT INTO chat_messages (session_id, role, content, ts, meta)"
            " VALUES (?,?,?,?,?)",
            (session_id, role, content, iso(utcnow()),
             json.dumps(meta, default=str)))
