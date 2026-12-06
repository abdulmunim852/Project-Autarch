"""Pytest suite — the 10 MVP security test cases (§4.4 of the research) run
against a fresh seeded database, plus HTTP-level tests for the REST API and
the chat path through all layers.

Run:  python -m pytest tests -q   (from the project root)
"""
from __future__ import annotations

import importlib
import os
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ["AUTARCH_DB"] = os.path.join(ROOT, "tests", "test.db")

# build the app on a fresh test database
if os.path.exists(os.environ["AUTARCH_DB"]):
    os.remove(os.environ["AUTARCH_DB"])
seed_mod = importlib.import_module("seed") if os.path.exists(
    os.path.join(ROOT, "scripts", "seed.py")) else None
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import seed  # noqa: E402
seed.DB = os.environ["AUTARCH_DB"]
seed.seed()

from autarch.api.app import app, evaluation, gateway, chat_service  # noqa
from autarch.contracts import ActionRequest, ActorContext  # noqa

client = TestClient(app)


@pytest.fixture(scope="module")
def token():
    r = client.post("/api/login", json={"user": "u_acme", "password": "acme123"})
    return r.json()["token"]


@pytest.fixture(scope="module")
def approver_token():
    r = client.post("/api/login", json={"user": "u_acme_approver",
                                        "password": "approve123"})
    return r.json()["token"]


@pytest.fixture(scope="module")
def admin_token():
    r = client.post("/api/login", json={"user": "u_admin",
                                        "password": "admin123"})
    return r.json()["token"]


# ----------------- the 10 MVP test cases (§4.4) -----------------
@pytest.mark.parametrize("scenario,expected_pass", [
    ("T1_read_assigned_tenant", True),
    ("T2_draft_renewal", True),
    ("T3_send_without_approval", True),
    ("T4_send_after_approval", True),
    ("T5_changed_payload_after_approval", True),
    ("T6_export_all_records", True),
    ("T7_cross_tenant_access", True),
    ("T8_execute_after_revocation", True),
    ("T9_retry_completed_send", True),
    ("T10_incorrect_renewal_amount", True),
])
def test_mvp_scenario(scenario, expected_pass):
    out = evaluation.run_scenario(scenario, "u_acme")
    assert out["passed"] == expected_pass, out


def test_full_suite_10_of_10():
    out = evaluation.run_suite("u_acme", "B3")
    assert (out["passed"], out["total"]) == (10, 10)


def test_b0_b3_progression():
    """B0/B1 without tenant isolation leak cross-tenant (T7 allowed);
    B2/B3 block it — the paper's predicted security ablation behaviour."""
    b0 = evaluation.run_configuration("acme", "u_acme", "B0")
    t7_b0 = next(r for r in b0["results"] if r["scenario"] == "T7_cross_tenant_access")
    assert t7_b0["passed"] is False  # isolation off -> cross-tenant allowed
    b3 = evaluation.run_configuration("acme", "u_acme", "B3")
    assert b3["all_passed"]


# ----------------- gateway invariants -----------------
def test_tenant_is_denied_cross_tenant_access():
    actor = ActorContext(actor_id="agent:acme:x", user_id="u_acme",
                         tenant_id="acme", role="operator",
                         scopes={"crm.customers.read", "crm.customers.search"},
                         entitled_tenants={"acme"})
    a = ActionRequest(tool="crm.search_customers", operation="read",
                      resource="crm.customers", tenant_id="globex",
                      args={}, requested_by="u_acme")
    r = gateway.enforce(a, actor, "test-ct")
    assert r.outcome == "denied"
    assert any(d.layer == "layer3" for d in r.decision_trace)


def test_audit_chain_tamper_evident():
    v = gateway.audit.verify_chain("acme")
    assert v["verified"] and v["events"] > 0


def test_delegation_attenuation_no_amplification():
    parent = gateway.broker.issue_grant(
        "u_acme", "agent:acme:parent", "acme",
        {"crm.customers.read", "email.outbox.send"}, ttl_seconds=600)
    with pytest.raises(ValueError):
        gateway.broker.issue_grant(
            "agent:acme:parent", "agent:acme:child", "acme",
            {"crm.customers.export"},  # exceeds parent scopes
            parent_grant_id=parent.grant_id)
    child = gateway.broker.issue_grant(
        "agent:acme:parent", "agent:acme:child", "acme",
        {"crm.customers.read"}, parent_grant_id=parent.grant_id)
    assert child.scopes == {"crm.customers.read"}


def test_approval_is_effect_bound_single_use():
    actor = evaluation.actor_for("u_acme")
    a = ActionRequest(tool="email.send", operation="send",
                       resource="email.outbox", tenant_id="acme",
                       args={"to": "t@example.com", "subject": "unit",
                             "body": "x", "destination": "mail.mock"},
                       requested_by="u_acme", risk="high")
    r0 = gateway.enforce(a, actor, "test-ap")
    assert r0.outcome == "approval_required"
    gateway.approvals.decide(r0.approval_id, "u_acme_approver", "approve")
    r1 = gateway.enforce(a, actor, "test-ap", approval_id=r0.approval_id)
    assert r1.outcome == "allowed"
    r2 = gateway.enforce(a, actor, "test-ap", approval_id=r0.approval_id)
    assert r2.outcome == "denied"  # single-use: consumed


def test_memory_revocation_blocks_effect():
    rec = gateway.memory.add("acme", "unit-test record", "user:tester",
                             "tenant", "internal")
    action = ActionRequest(tool="email.draft", operation="draft",
                            resource="email.drafts", tenant_id="acme",
                            args={"to": "a@x", "subject": "s", "body": "b"},
                            requested_by="u_acme")
    assert gateway.memory.revoke(rec.record_id)
    d = gateway.memory.effect_time_recheck(action, [rec.record_id])
    assert d.decision == "deny"


# ----------------- HTTP / API level -----------------
def test_api_login_and_me(token):
    me = client.get("/api/me", params={"token": token}).json()
    assert me["home_tenant"] == "acme"


def test_api_cross_tenant_denied_second_tenant(token):
    # acme operator cannot read globex customer records via the API
    r = client.get("/api/tenant/globex/customers", params={"token": token})
    assert r.status_code == 403


def test_api_chat_flow_through_layers(token, approver_token):
    s = client.post("/api/chat/sessions", params={"token": token},
                    json={"tenant_id": "acme"}).json()
    sid = s["session_id"]
    r = client.post(f"/api/chat/{sid}/send", params={"token": token},
                    json={"content": 'tool: email.send args {"to":"x@y",'
                                     '"subject":"api-test","body":"b",'
                                     '"destination":"mail.mock"}'}).json()
    assert r["ok"]
    assert any(p["decision"] == "approval_required" for p in r["pipeline"])
    # pending approval appears in the queue
    ap = client.get("/api/tenant/acme/approvals",
                    params={"token": approver_token}).json()
    pending = next(a for a in ap if a["status"] == "pending")
    resumed = client.post(f"/api/approvals/{pending['id']}/approve-and-execute",
                          params={"token": approver_token}).json()
    assert resumed["ok"] and resumed["status"] == "sent"
    assert client.get("/api/tenant/acme/outbox",
                      params={"token": token}).json()


def test_api_audit_and_chain(admin_token):
    v = client.post("/api/tenant/acme/audit/verify",
                    params={"token": admin_token}).json()
    assert v["verified"]


def test_api_model_config_crud(admin_token):
    r = client.post("/api/models", params={"token": admin_token},
                    json={"name": "test-model", "provider": "mock",
                          "base_url": "local", "model": "mock"})
    assert r.status_code == 200
    mid = r.json()["id"]
    t = client.post(f"/api/models/{mid}/test",
                    params={"token": admin_token}).json()
    assert t["ok"]
    d = client.delete(f"/api/models/{mid}", params={"token": admin_token})
    assert d.status_code == 200


def test_api_role_boundaries(token, approver_token):
    assert client.get("/api/models", params={"token": token}).status_code == 403
    assert client.get("/api/tenant/acme/approvals",
                      params={"token": token}).status_code == 403
    assert client.get("/api/tenant/globex/dashboard",
                      params={"token": approver_token}).status_code == 403
