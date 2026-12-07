# Autarch — Secure Agent Execution Orchestration

Autarch is an MVP research prototype for studying middleware-based execution
orchestration and governance for enterprise AI agents, including agents backed
by self-hosted, open-source language models. The agent proposes actions; a
control layer mediates them against identity, authorization, tenant scope, and
business policy, can pause consequential actions for human approval, and records
decisions and resulting effects. The prototype brings together runtime policy
enforcement, identity and delegation, tenant isolation, approval and audit,
workflow evaluation, memory provenance and revocation, and infrastructure
controls. Its bounded renewal demo uses synthetic data and mock business tools.
These are candidate mechanisms for investigation: their effectiveness has not
been established by experimental results.

## The 7 layers (as implemented here)

| # | Layer (paper §IV) | Module | What it actually enforces |
|---|---|---|---|
| 1 | Runtime Policy Enforcement | `layers/policy_engine.py` | Deterministic allow / deny / approval-required decisions at the tool boundary; scope check (least privilege); unknown consequential operations **fail closed**; prompt instructions are advisory only |
| 2 | Identity, Authorization & Delegation | `layers/identity_broker.py` | Short-lived **attenuated** grants (child scope ⊆ parent scope), HMAC-signed by a broker, re-validated at effect time; revocation cascades |
| 3 | Multi-Tenant Isolation | `layers/tenant_isolation.py` | Tenant scope derived from the session credential — a model-provided tenant argument is overwritten and a mismatch is denied; all data access tenant-predicated |
| 4 | Human Approval & Auditability | `layers/approval_audit.py` | Approvals bound to the exact action digest (payload change ⇒ approval invalidated), single-use, TTL; hash-chained append-only audit log with tamper verification |
| 5 | Business-Workflow Evaluation | `workflow/evaluation.py` | Cross-cutting test harness (not a runtime control): the 10 MVP test scenarios, B0–B3 progressive configurations, leave-one-layer-out ablations, oracles over protected state |
| 6 | Memory Provenance & Revocation | `layers/memory_layer.py` | Platform-controlled provenance/validity fields the model can't write; revoked records (and derived copies) filtered at retrieval and re-checked before effects |
| 7 | Infrastructure Controls | `layers/infrastructure.py` | Network egress denied by default with a per-tenant allowlist; secrets broker releases only tool-scoped credentials; sandbox settings |

All of them are composed in `workflow/gateway.py` — **the only route to
protected effects** (mock CRM / email / export tools). Layers can be ablated
per tenant from the UI or by the evaluation harness.

## Project layout

```
autarch/
├── src/autarch/
│   ├── api/app.py            # FastAPI REST routes (all 7 layers + chat + eval)
│   ├── contracts.py          # ActionRequest, decisions, grants, memory, etc.
│   ├── storage.py            # SQLite store + schema
│   ├── model_adapter.py      # configurable AI API adapter (OpenAI-compatible / Anthropic / mock)
│   ├── layers/               # the 7 security layer modules (see table above)
│   ├── tools/mock_tools.py   # protected mock business tools (CRM/email/export)
│   ├── workflow/
│   │   ├── gateway.py        # composed enforcement pipeline (L3→L2→L1→L4→L6→L7→execute→audit)
│   │   ├── renewal.py        # Sales Renewal Assistant workflow + business-rule verification
│   │   └── evaluation.py     # Layer 5 harness: 10 scenarios, B0–B3, ablations
│   ├── chat/service.py       # chatbot backend: model → tool-call → gateway → layer trace
│   └── main.py               # `python -m autarch.main` starts uvicorn
├── frontend/src/             # React and TypeScript role-based workspace
├── static/                   # Vite production bundle served by FastAPI
├── scripts/seed.py           # seeds 2 synthetic tenants, users, policies, CRM data
├── tests/test_mvp.py         # API and security pipeline tests
├── package.json              # frontend scripts and dependencies
├── vite.config.ts            # frontend build to static/
├── requirements.txt
├── run.sh                    # seed + start server
└── README.md
```

## Quick start

**Windows:** double-click `run.bat` (or run `python run.py`).
**Linux/macOS:** `./run.sh` (or `python3 run.py`).

Any launcher self-seeds the database on first boot and serves on
**http://127.0.0.1:8000** — keep the console window open and open that URL
(including the `:8000` port!) in your browser.

Equivalent manual way:

```bash
pip install -r requirements.txt
./run.sh                 # seeds data/autarch.db if missing, serves on :8000
# open http://127.0.0.1:8000
```

The production frontend bundle is checked into `static/` so the Python launcher
can serve the app without Node.js. To work on the frontend, install Node.js and
pnpm, then run:

```bash
pnpm install
pnpm dev                 # frontend at http://127.0.0.1:5173; API proxied to :8000
pnpm build               # type-check and rebuild the FastAPI-served static bundle
```

### Troubleshooting "page not found" / can't connect

1. **Can't connect** → start the server (`run.bat` / `run.sh` / `python run.py`)
   and keep its terminal open. Use `http://127.0.0.1:8000`.
2. **SQLite can't open the database** → confirm the project folder is writable;
   the server creates `data/` and seeds it on first boot.
3. **Port 8000 is busy** → stop the other process using the port before
   launching Autarch.
4. **Frontend changes don't appear** → run `pnpm build` after editing the
   frontend; FastAPI serves the generated files in `static/`.

## Workspaces

Sign in with one of the seeded demo accounts:

| User | Password | Workspace |
|---|---|---|
| `u_acme` | `acme123` | Sales operator |
| `u_acme_approver` | `approve123` | Approver |
| `u_globex` | `globex123` | Separate demo tenant |
| `u_admin` | `admin123` | Platform admin |

The interface is organized around renewal work. Operators prepare offers and
inspect customer records; approvers review recipient and message content, then
approve and execute the exact pending action; admins manage agents, workspace
settings, audit activity, evaluations, and memory. Navigation and API access
are restricted by role.

## Using it

1. **AI Provider** — add your model API (any OpenAI-compatible endpoint: vLLM,
   Ollama, LM Studio, OpenRouter, OpenAI; or Anthropic). A mock provider is
   seeded so everything works offline. `Test` button pings the endpoint.
2. **Security Layers** — per-tenant setup for all 7 layers: policy rules
   (Layer 1), delegation grants + revocation (Layer 2), isolation (Layer 3),
   approval tools / approvers / TTL (Layer 4), memory settings (Layer 6),
   egress allowlist + secrets broker (Layer 7). These admin controls configure
   the demo tenant and protected-action pipeline.
3. **Ask Autarch** — ask plain-language questions about renewals and workspace
   operations. Protected actions still pass through the security gateway.
4. **Approvals** — review the exact pending message and approve-and-send or
   reject it. The demo records an authorized send in the local mock outbox.
5. **Audit Trail** — hash-chained events with live chain verification.
6. **Evaluation** — run the 10-scenario suite, B0–B3 progressive
   configurations, and leave-one-layer-out ablations.
7. **Renewal Run** — the paper's Sales Renewal Assistant scenario end-to-end.

## Tests

```bash
PYTHONPATH=src:scripts python -m pytest tests -q
```

Covers: the 10 MVP test cases (§4.4), B0/B1 cross-tenant leak vs B2/B3 block,
delegation attenuation (no privilege amplification), effect-bound single-use
approvals, memory revocation at effect time, audit chain integrity, API-level
tenant isolation, chat through the pipeline, and model-config CRUD.

## Notes & scope

- Synthetic data and mock tools only — no real customer records, no real
  emails (the paper's MVP constraint). The mock state is the source of truth:
  the agent's claim of completion is never treated as evidence.
- Prototype auth (bearer token in localStorage) and SQLite storage match the
  paper's "prototype storage: SQLite; production: PostgreSQL" guidance.
- This is an MVP implementing the paper's bounded scope — not the full
  multi-provider/multi-framework platform described under "what comes after
  the MVP".
