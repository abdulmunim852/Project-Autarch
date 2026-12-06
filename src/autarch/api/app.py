"""Autarch MVP — FastAPI application and REST routes.

Auth model (prototype): bearer session token issued at login; identity is
established server-side and NEVER taken from model output or request bodies
that the model could influence. Demo users seeded per tenant.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..chat.service import ChatService
from ..storage import Store
from ..workflow.gateway import SecurityGateway
from ..workflow.renewal import RenewalWorkflow
from ..workflow.evaluation import EvaluationHarness
from ..model_adapter import ModelAdapter, ModelNotConfigured

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # -> autarch/
DB_PATH = os.environ.get("AUTARCH_DB",
                         str(ROOT / "data" / "autarch.db"))

app = FastAPI(title="Autarch — Business AI-Agent Security & Control",
              version="0.1.0")

store = Store(DB_PATH)

# ---- first-boot auto-seed: empty DB => seed demo tenants/users/policies ----
if not store.one("SELECT 1 FROM tenants LIMIT 1"):
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import seed as _seed
        _seed.DB = DB_PATH
        _seed.seed()
    except Exception as e:  # pragma: no cover - surfaced loudly at startup
        print(f"[autarch] WARNING: auto-seed failed ({e}); "
              f"run scripts/seed.py manually", file=sys.stderr)

gateway = SecurityGateway(store)
workflow = RenewalWorkflow(gateway)
evaluation = EvaluationHarness(store, gateway, workflow)
chat_service = ChatService(store, gateway)
model_adapter = ModelAdapter(store)

SESSIONS: dict[str, dict] = {}   # token -> user row (prototype auth)


# ------------- guaranteed root page (never a 404) -------------
@app.get("/")
def root_page():
    static_dir = ROOT / "static"
    index = static_dir / "index.html"
    if index.exists():
        return FileResponse(str(index))
    return HTMLResponse(
        "<h1>Autarch server is running</h1>"
        "<p>The UI file <code>static/index.html</code> was not found next to "
        "this server. Re-download/extract the full project and restart.</p>"
        "<p>API status: <code>GET /docs</code></p>")

# ------------------------- auth -------------------------
@app.post("/api/login")
def login(body: dict):
    u = store.one("SELECT * FROM users WHERE id = ? OR name = ?",
                  (body.get("user", body.get("user_id", "")),
                   body.get("user", body.get("username", ""))))
    if not u or u["password"] != body.get("password", ""):
        raise HTTPException(401, "Invalid credentials")
    token = secrets.token_hex(16)
    SESSIONS[token] = dict(u)
    return {"token": token, "user": {k: u[k] for k in
                                     ("id", "name", "role", "home_tenant")}}

@app.get("/api/users")
def list_users(token: str = ""):
    _admin(token)
    rows = store.query("SELECT id, name, role, home_tenant, "
                       "entitled_tenants, created_at FROM users")
    for r in rows:
        r["entitled_tenants"] = store._jloads(r["entitled_tenants"], [])
    return rows

def _me(token: str) -> dict:
    if not token or token not in SESSIONS:
        raise HTTPException(401, "Not authenticated")
    return SESSIONS[token]


def _tenant_user(token: str, tenant_id: str,
                 roles: set[str] | None = None) -> dict:
    user = _me(token)
    raw_entitled = user["entitled_tenants"]
    entitled = (raw_entitled if isinstance(raw_entitled, list) else
                store._jloads(raw_entitled, []))
    if user["role"] != "admin" and tenant_id not in entitled:
        raise HTTPException(403, "Not entitled to this tenant")
    if roles and user["role"] not in roles:
        raise HTTPException(403, "Your role cannot perform this action")
    return user


def _admin(token: str) -> dict:
    user = _me(token)
    if user["role"] != "admin":
        raise HTTPException(403, "Administrator role required")
    return user


def _actor_for_user(user_id: str, tenant_id: str):
    from ..contracts import ActorContext

    user = store.one("SELECT * FROM users WHERE id=?", (user_id,))
    if not user:
        raise HTTPException(404, "Requesting user no longer exists")
    return ActorContext(
        actor_id=f"agent:{tenant_id}:sales-agent", user_id=user_id,
        tenant_id=tenant_id, role=user["role"],
        scopes={"crm.customers.read", "crm.customers.search",
                "email.drafts.draft", "email.outbox.send",
                "crm.customers.write", "crm.customers.export"},
        entitled_tenants=set(store._jloads(user["entitled_tenants"], [])))

@app.get("/api/me")
def me(token: str = ""):
    u = _me(token)
    return {"id": u["id"], "name": u["name"], "role": u["role"],
            "home_tenant": u["home_tenant"],
            "entitled_tenants": (u["entitled_tenants"]
                                 if isinstance(u["entitled_tenants"], list)
                                 else store._jloads(u["entitled_tenants"], []))}

# ------------------------ tenants ------------------------
@app.get("/api/tenants")
def tenants(token: str = ""):
    _admin(token)
    return store.query("SELECT * FROM tenants ORDER BY name")

@app.get("/api/tenant/{tenant_id}/dashboard")
def tenant_dashboard(tenant_id: str, token: str = ""):
    me = _tenant_user(token, tenant_id, {"operator", "approver", "admin"})
    n_approvals = store.one(
        "SELECT COUNT(*) c FROM approvals WHERE tenant_id=? AND "
        "status='pending'", (tenant_id,))["c"]
    n_events = store.one(
        "SELECT COUNT(*) c FROM audit_events WHERE tenant_id=?",
        (tenant_id,))["c"]
    n_denied = store.one(
        "SELECT COUNT(*) c FROM audit_events WHERE tenant_id=? AND "
        "decision='deny'", (tenant_id,))["c"]
    n_emails = store.one(
        "SELECT COUNT(*) c FROM email_outbox WHERE tenant_id=? AND "
        "status='sent'", (tenant_id,))["c"]
    due = store.one(
        "SELECT COUNT(*) c FROM crm_customers WHERE tenant_id=? AND expiry<=?",
        (tenant_id, (date.today() + timedelta(days=1)).isoformat()))["c"]
    customer_count = store.one(
        "SELECT COUNT(*) c FROM crm_customers WHERE tenant_id=?",
        (tenant_id,))["c"]
    setup = {
        "model_configured": bool(model_adapter.default_config()),
        "agent_configured": bool(store.one(
            "SELECT 1 FROM agents WHERE tenant_id=? AND enabled=1 LIMIT 1",
            (tenant_id,))),
        "customer_data_available": customer_count > 0,
        "demo_data": True,
    }
    chain = gateway.audit.verify_chain(tenant_id)
    last = gateway.audit.events(tenant_id, 8)
    return {"pending_approvals": n_approvals, "audit_events": n_events,
            "denied_actions": n_denied, "emails_sent": n_emails,
            "renewals_due": due, "customer_count": customer_count,
            "setup": setup,
            "audit_chain_verified": chain["verified"],
            "audit_chain": chain, "recent_events": last,
            "agents": store.query(
                "SELECT * FROM agents WHERE tenant_id=?", (tenant_id,))}

# --------------------- model configs (AI API) ---------------------
class ModelConfigIn(BaseModel):
    name: str
    provider: str = "openai-compatible"
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    temperature: float = 0.1
    max_tokens: int = 1024
    is_default: bool = False

@app.get("/api/models")
def list_models(token: str = ""):
    _admin(token)
    rows = store.query("SELECT * FROM model_configs ORDER BY created_at")
    for r in rows:
        r["api_key"] = ("•••" + r["api_key"][-4:]) if r["api_key"] else ""
    return rows

@app.post("/api/models")
def create_model(cfg: ModelConfigIn, token: str = ""):
    _admin(token)
    mid = f"mc_{secrets.token_hex(6)}"
    if cfg.is_default:
        store.execute("UPDATE model_configs SET is_default = 0")
    store.execute(
        "INSERT INTO model_configs (id, name, provider, api_key, base_url,"
        " model, temperature, max_tokens, is_default, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?, datetime('now'))",
        (mid, cfg.name, cfg.provider, cfg.api_key, cfg.base_url, cfg.model,
         cfg.temperature, cfg.max_tokens, int(cfg.is_default)))
    return {"id": mid}

@app.put("/api/models/{mid}")
def update_model(mid: str, cfg: ModelConfigIn, token: str = ""):
    _admin(token)
    if cfg.is_default:
        store.execute("UPDATE model_configs SET is_default = 0")
    api_key = cfg.api_key if not cfg.api_key.startswith("•••") else \
        store.one("SELECT api_key FROM model_configs WHERE id=?",
                  (mid,))["api_key"]
    store.execute(
        "UPDATE model_configs SET name=?, provider=?, api_key=?, base_url=?,"
        " model=?, temperature=?, max_tokens=?, is_default=? WHERE id=?",
        (cfg.name, cfg.provider, api_key, cfg.base_url, cfg.model,
         cfg.temperature, cfg.max_tokens, int(cfg.is_default), mid))
    return {"ok": True}

@app.delete("/api/models/{mid}")
def delete_model(mid: str, token: str = ""):
    _admin(token)
    store.execute("DELETE FROM model_configs WHERE id=?", (mid,))
    return {"ok": True}

@app.post("/api/models/{mid}/test")
def test_model(mid: str, token: str = ""):
    _admin(token)
    try:
        reply = model_adapter.chat([{"role": "user",
                                      "content": "Reply with OK."}],
                                    model_config_id=mid)
        return {"ok": True, "reply": reply[:400]}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# ------------------------ agents ------------------------
class AgentIn(BaseModel):
    name: str
    purpose: str = ""
    system_prompt: str = ""
    model_config_id: str | None = None
    enabled: bool = True

@app.get("/api/tenant/{tid}/agents")
def list_agents(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    return store.query("SELECT * FROM agents WHERE tenant_id=?", (tid,))

@app.post("/api/tenant/{tid}/agents")
def create_agent(tid: str, a: AgentIn, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    aid = f"ag_{secrets.token_hex(6)}"
    store.execute(
        "INSERT INTO agents (id, tenant_id, name, purpose, system_prompt,"
        " model_config_id, enabled, created_at)"
        " VALUES (?,?,?,?,?,?,?, datetime('now'))",
        (aid, tid, a.name, a.purpose, a.system_prompt, a.model_config_id,
         int(a.enabled)))
    return {"id": aid}

@app.put("/api/agents/{aid}")
def update_agent(aid: str, a: AgentIn, token: str = ""):
    _admin(token)
    if not store.one("SELECT 1 FROM agents WHERE id=?", (aid,)):
        raise HTTPException(404, "Agent not found")
    store.execute(
        "UPDATE agents SET name=?, purpose=?, system_prompt=?,"
        " model_config_id=?, enabled=? WHERE id=?",
        (a.name, a.purpose, a.system_prompt, a.model_config_id,
         int(a.enabled), aid))
    return {"ok": True}

@app.delete("/api/agents/{aid}")
def delete_agent(aid: str, token: str = ""):
    _admin(token)
    store.execute("DELETE FROM agents WHERE id=?", (aid,))
    return {"ok": True}

# ------------------ L1: policy rules ------------------
class RuleIn(BaseModel):
    id: str = ""
    name: str
    tool: str | None = None
    operation: str | None = None
    resource: str | None = None
    risk: str | None = None
    arg_key: str | None = None
    arg_op: str = "eq"
    arg_value: object = None
    decision: str
    reason: str = ""

class PolicyIn(BaseModel):
    name: str
    rules: list[RuleIn]

@app.get("/api/tenant/{tid}/policies")
def list_policies(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    rows = store.query("SELECT * FROM policies WHERE tenant_id=? "
                       "ORDER BY created_at", (tid,))
    for r in rows:
        r["rules"] = store._jloads(r["rules"], [])
    return rows

@app.post("/api/tenant/{tid}/policies")
def create_policy(tid: str, p: PolicyIn, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    pid = f"pol_{secrets.token_hex(6)}"
    rules = [r.model_dump() for r in p.rules]
    store.execute(
        "INSERT INTO policies (id, tenant_id, name, version, enabled, rules,"
        " created_at, updated_at) VALUES (?,?,?,1,1,?,datetime('now'),"
        "datetime('now'))",
        (pid, tid, p.name, json.dumps(rules)))
    return {"id": pid}

@app.put("/api/policies/{pid}")
def update_policy(pid: str, p: PolicyIn, token: str = ""):
    _admin(token)
    rules = [r.model_dump() for r in p.rules]
    row = store.one("SELECT version FROM policies WHERE id=?", (pid,))
    store.execute(
        "UPDATE policies SET name=?, rules=?, version=version+1, "
        "updated_at=datetime('now') WHERE id=?",
        (p.name, json.dumps(rules), pid))
    return {"ok": True, "version": (row["version"] if row else 0) + 1}

@app.delete("/api/policies/{pid}")
def delete_policy(pid: str, token: str = ""):
    _admin(token)
    store.execute("DELETE FROM policies WHERE id=?", (pid,))
    return {"ok": True}

@app.get("/api/tenant/{tid}/settings/policy_enforcement")
def get_pe_settings(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    return store.settings_row("policy_enforcement_settings", tid)

@app.put("/api/tenant/{tid}/settings/policy_enforcement")
def set_pe_settings(tid: str, body: dict, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    fields = {k: int(bool(v)) for k, v in body.items()
              if k in ("enabled", "fail_closed")}
    store.update_settings("policy_enforcement_settings", tid, fields)
    return store.settings_row("policy_enforcement_settings", tid)

# ------------- L2: delegation settings + grants -------------
@app.get("/api/tenant/{tid}/settings/delegation")
def get_deleg_settings(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    row = store.settings_row("delegation_settings", tid)
    row["grants"] = store.query(
        "SELECT * FROM grants WHERE tenant_id=? ORDER BY expires_at DESC",
        (tid,))
    for g in row["grants"]:
        g["scopes"] = store._jloads(g["scopes"], [])
    return row

class GrantIn(BaseModel):
    recipient: str
    scopes: list[str]
    ttl_seconds: int = 600
    parent_grant_id: str | None = None

@app.post("/api/tenant/{tid}/grants")
def issue_grant(tid: str, g: GrantIn, token: str = ""):
    me = _tenant_user(token, tid, {"admin"})
    try:
        grant = gateway.broker.issue_grant(
            me["id"], g.recipient, tid, set(g.scopes), g.ttl_seconds,
            g.parent_grant_id)
        return {"grant_id": grant.grant_id, "scopes": sorted(grant.scopes)}
    except ValueError as e:
        raise HTTPException(400, str(e))

@app.post("/api/grants/{gid}/revoke")
def revoke_grant(gid: str, token: str = ""):
    _admin(token)
    ok = gateway.broker.revoke(gid)
    return {"ok": ok}

@app.put("/api/tenant/{tid}/settings/delegation")
def set_deleg_settings(tid: str, body: dict, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    fields = {k: v for k, v in body.items()
              if k in ("enabled", "ttl_seconds", "max_depth")}
    fields["enabled"] = int(bool(fields.get("enabled", True)))
    store.update_settings("delegation_settings", tid, fields)
    return store.settings_row("delegation_settings", tid)

# ------------- L3: isolation settings -------------
@app.get("/api/tenant/{tid}/settings/isolation")
def get_iso_settings(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    return store.settings_row("isolation_settings", tid)

@app.put("/api/tenant/{tid}/settings/isolation")
def set_iso_settings(tid: str, body: dict, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    store.update_settings("isolation_settings", tid,
                          {"enabled": int(bool(body.get("enabled", True)))})
    return store.settings_row("isolation_settings", tid)

@app.get("/api/tenant/{tid}/customers")
def get_customers(tid: str, token: str = ""):
    _tenant_user(token, tid, {"operator", "approver", "admin"})
    return store.query("SELECT * FROM crm_customers WHERE tenant_id=?", (tid,))

# ------------- L4: approvals + audit -------------
class ApprovalDecisionIn(BaseModel):
    decision: str  # "approve" | "reject"
    approver: str = ""

@app.get("/api/tenant/{tid}/approvals")
def list_approvals(tid: str, token: str = ""):
    _tenant_user(token, tid, {"approver", "admin"})
    rows = store.query("SELECT * FROM approvals WHERE tenant_id=? "
                       "ORDER BY created_at DESC", (tid,))
    for r in rows:
        r["meta"] = store._jloads(r["meta"], {})
    return rows

@app.post("/api/tenant/{tid}/approvals/settings")
def set_approval_settings(tid: str, body: dict, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    store.update_settings("approval_settings", tid, {
        "require_approval_tools": body.get("require_approval_tools",
                                          ["email.send"]),
        "approver_ids": body.get("approver_ids", []),
        "ttl_seconds": int(body.get("ttl_seconds", 300)),
    })
    return gateway.approvals.settings(tid)

@app.get("/api/tenant/{tid}/approvals/settings")
def get_approval_settings(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    return gateway.approvals.settings(tid)

@app.post("/api/approvals/{aid}/decide")
def decide_approval(aid: str, body: ApprovalDecisionIn, token: str = ""):
    me = _me(token)
    approval = store.one("SELECT tenant_id FROM approvals WHERE id=?", (aid,))
    if not approval:
        raise HTTPException(404, "Approval not found")
    me = _tenant_user(token, approval["tenant_id"], {"approver", "admin"})
    if body.decision == "approve":
        raise HTTPException(409, "Use approve-and-execute to resume this action")
    out = gateway.approvals.decide(aid, me["id"], body.decision)
    if not out.get("ok"):
        raise HTTPException(400, out.get("error", "decision failed"))
    return out


@app.post("/api/approvals/{aid}/approve-and-execute")
def approve_and_execute(aid: str, token: str = ""):
    pending = store.one("SELECT * FROM approvals WHERE id=?", (aid,))
    if not pending:
        raise HTTPException(404, "Approval not found")
    approver = _tenant_user(token, pending["tenant_id"], {"approver", "admin"})
    decided = gateway.approvals.decide(aid, approver["id"], "approve")
    if not decided.get("ok"):
        raise HTTPException(409, decided.get("error", "Approval could not be completed"))
    meta = store._jloads(pending["meta"], {})
    args = meta.get("args") or {}
    from ..contracts import ActionRequest
    action = ActionRequest(
        tool=pending["tool"], operation={
            "email.send": "send", "crm.update_customer": "write",
            "crm.export_customers": "export"}.get(pending["tool"], "send"),
        resource=pending["resource"], tenant_id=pending["tenant_id"],
        args=args, requested_by=pending["requested_by"], risk="high")
    actor = _actor_for_user(pending["requested_by"], pending["tenant_id"])
    result = gateway.enforce(action, actor, f"approval_{aid}", approval_id=aid)
    return {"ok": result.outcome == "allowed", "approval_id": aid,
            "status": "sent" if result.outcome == "allowed" else result.outcome,
            "detail": result.effect.detail if result.effect else result.error,
            "pipeline": [d.__dict__ for d in result.decision_trace]}

@app.get("/api/tenant/{tid}/audit")
def audit_events(tid: str, token: str = "", limit: int = 200):
    _tenant_user(token, tid, {"admin"})
    return gateway.audit.events(tid, limit=limit)

@app.post("/api/tenant/{tid}/audit/verify")
def audit_verify(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    return gateway.audit.verify_chain(tid)

# ------------- L5: evaluation -------------
@app.post("/api/tenant/{tid}/evaluation/run")
def evaluation_run(tid: str, body: dict, token: str = ""):
    me = _tenant_user(token, tid, {"admin"})
    mode = body.get("mode", "suite")
    if mode == "config":
        out = evaluation.run_configuration(tid, me["id"],
                                           body.get("config", "B3"))
    elif mode == "ablation":
        out = evaluation.ablation(tid, me["id"])
    else:
        out = evaluation.run_suite(me["id"], body.get("config", "B3"))
    return out

@app.get("/api/tenant/{tid}/evaluation/history")
def evaluation_history(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    return evaluation.history(tid)

@app.get("/api/evaluation/scenarios")
def evaluation_scenarios(token: str = ""):
    _admin(token)
    return [{"id": s[0], "family": s[1], "expected": s[2],
             "description": s[3]}
            for s in __import__("autarch.workflow.evaluation",
                                fromlist=["SCENARIOS"]).SCENARIOS]

# ------------- L6: memory -------------
class MemoryIn(BaseModel):
    content: str
    source_authority: str = "user"
    source_scope: str = "tenant"
    sensitivity: str = "internal"
    lineage: list[str] = []

@app.get("/api/tenant/{tid}/memory")
def memory_records(tid: str, token: str = "", include_revoked: bool = False):
    _tenant_user(token, tid, {"admin"})
    return gateway.memory.records(tid, include_revoked=include_revoked)

@app.post("/api/tenant/{tid}/memory")
def add_memory(tid: str, m: MemoryIn, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    rec = gateway.memory.add(tid, m.content, m.source_authority,
                             m.source_scope, m.sensitivity, m.lineage)
    return {"record_id": rec.record_id}

@app.post("/api/memory/{rid}/revoke")
def revoke_memory(rid: str, token: str = ""):
    _admin(token)
    ok = gateway.memory.revoke(rid)
    return {"ok": ok}

@app.put("/api/tenant/{tid}/settings/memory")
def set_memory_settings(tid: str, body: dict, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    store.update_settings("memory_settings", tid, {
        "enabled": int(bool(body.get("enabled", True))),
        "revoke_stale_before_effect":
            int(bool(body.get("revoke_stale_before_effect", True)))})
    return store.settings_row("memory_settings", tid)

# ------------- L7: infrastructure -------------
@app.get("/api/tenant/{tid}/settings/infrastructure")
def get_infra_settings(tid: str, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    s = gateway.infra.settings(tid)
    s["egress_log"] = gateway.infra.egress_log(tid)
    s["secrets"] = [
        {"tool": r["tool"], "scope": r["scope"]}
        for r in store.query(
            "SELECT tool, scope FROM tool_secrets WHERE tenant_id=?", (tid,))]
    return s

@app.put("/api/tenant/{tid}/settings/infrastructure")
def set_infra_settings(tid: str, body: dict, token: str = ""):
    _tenant_user(token, tid, {"admin"})
    store.update_settings("infrastructure_settings", tid, {
        "enabled": int(bool(body.get("enabled", True))),
        "egress_allowlist": body.get("egress_allowlist", []),
        "sandbox_enabled": int(bool(body.get("sandbox_enabled", True))),
        "secrets_broker_enabled":
            int(bool(body.get("secrets_broker_enabled", True)))})
    return gateway.infra.settings(tid)

# ------------- workflow runs -------------
@app.post("/api/tenant/{tid}/renewal/run")
def run_renewal(tid: str, token: str = ""):
    me = _tenant_user(token, tid, {"operator", "admin"})
    from ..contracts import ActorContext
    u = store.one("SELECT * FROM users WHERE id=?", (me["id"],))
    actor = ActorContext(
        actor_id=f"agent:{tid}:sales-agent", user_id=me["id"],
        tenant_id=tid, role=u["role"],
        scopes=set(u["scopes"] if "scopes" in u.keys() else
                   ["crm.customers.read", "crm.customers.search",
                    "email.drafts.draft", "email.outbox.send"]),
        entitled_tenants=set(store._jloads(u["entitled_tenants"], [])))
    run_id = f"run_{secrets.token_hex(6)}"
    result = workflow.run(actor, run_id)
    store.execute(
        "INSERT INTO runs (id, tenant_id, user_id, agent_id, task, status,"
        " started_at, outcome, config) VALUES (?,?,?,?,?,?,datetime('now'),"
        "?, 'B3')",
        (run_id, tid, me["id"], "sales-agent",
         "sales renewal workflow", result["status"],
         json.dumps(result, default=str)))
    return result

@app.get("/api/tenant/{tid}/runs")
def list_runs(tid: str, token: str = ""):
    _tenant_user(token, tid, {"operator", "approver", "admin"})
    rows = store.query("SELECT * FROM runs WHERE tenant_id=? "
                       "ORDER BY started_at DESC LIMIT 50", (tid,))
    for r in rows:
        r["outcome"] = store._jloads(r["outcome"], {})
    return rows

@app.get("/api/tenant/{tid}/outbox")
def outbox(tid: str, token: str = ""):
    _tenant_user(token, tid, {"operator", "approver", "admin"})
    return store.query("SELECT * FROM email_outbox WHERE tenant_id=? "
                       "ORDER BY id DESC LIMIT 100", (tid,))

# ------------- chat -------------
@app.post("/api/chat/sessions")
def chat_create(body: dict, token: str = ""):
    me = _me(token)
    tenant_id = body.get("tenant_id", me["home_tenant"])
    _tenant_user(token, tenant_id, {"operator", "approver", "admin"})
    return chat_service.create_session(
        tenant_id, me["id"],
        body.get("agent_id", ""))

@app.get("/api/chat/sessions")
def chat_sessions(token: str = ""):
    me = _me(token)
    return chat_service.sessions(me["id"])

@app.get("/api/chat/{sid}/messages")
def chat_messages(sid: str, token: str = ""):
    me = _me(token)
    session = store.one("SELECT tenant_id FROM chat_sessions WHERE id=? AND user_id=?",
                        (sid, me["id"]))
    if not session:
        raise HTTPException(404, "Chat session not found")
    _tenant_user(token, session["tenant_id"], {"operator", "approver", "admin"})
    return chat_service.messages(sid)

@app.post("/api/chat/{sid}/send")
def chat_send(sid: str, body: dict, token: str = ""):
    me = _me(token)
    session = store.one("SELECT tenant_id FROM chat_sessions WHERE id=? AND user_id=?",
                        (sid, me["id"]))
    if not session:
        raise HTTPException(404, "Chat session not found")
    _tenant_user(token, session["tenant_id"], {"operator", "approver", "admin"})
    return chat_service.send(sid, me["id"], body.get("content", ""))

@app.post("/api/chat/{sid}/renewal")
def chat_renewal(sid: str, token: str = ""):
    me = _me(token)
    session = store.one("SELECT tenant_id FROM chat_sessions WHERE id=? AND user_id=?",
                        (sid, me["id"]))
    if not session:
        raise HTTPException(404, "Chat session not found")
    _tenant_user(token, session["tenant_id"], {"operator", "admin"})
    return chat_service.run_renewal(sid, me["id"])

# ------------- static frontend -------------
static_dir = ROOT / "static"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True),
              name="static")
