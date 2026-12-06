"""SQLite persistence for tenants, users, agents, policies, approvals,
delegation grants, memory, audit events, runs and chat history.

Kept deliberately small (prototype storage per the research blueprint:
SQLite for the MVP, PostgreSQL later). All timestamps are UTC ISO strings.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    password TEXT NOT NULL,
    home_tenant TEXT NOT NULL,
    entitled_tenants TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_configs (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider TEXT NOT NULL,
    api_key TEXT NOT NULL DEFAULT '',
    base_url TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    temperature REAL NOT NULL DEFAULT 0.1,
    max_tokens INTEGER NOT NULL DEFAULT 1024,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT '',
    system_prompt TEXT NOT NULL DEFAULT '',
    model_config_id TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policies (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    enabled INTEGER NOT NULL DEFAULT 1,
    rules TEXT NOT NULL DEFAULT '[]',   -- JSON list of rule dicts
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approval_settings (
    tenant_id TEXT PRIMARY KEY,
    require_approval_tools TEXT NOT NULL DEFAULT '[]',
    approver_ids TEXT NOT NULL DEFAULT '[]',
    ttl_seconds INTEGER NOT NULL DEFAULT 300
);
CREATE TABLE IF NOT EXISTS delegation_settings (
    tenant_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    ttl_seconds INTEGER NOT NULL DEFAULT 600,
    max_depth INTEGER NOT NULL DEFAULT 3
);
CREATE TABLE IF NOT EXISTS infrastructure_settings (
    tenant_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    egress_allowlist TEXT NOT NULL DEFAULT '[]',
    sandbox_enabled INTEGER NOT NULL DEFAULT 1,
    secrets_broker_enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS memory_settings (
    tenant_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    revoke_stale_before_effect INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS evaluation_settings (
    tenant_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS policy_enforcement_settings (
    tenant_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    fail_closed INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS isolation_settings (
    tenant_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    action_digest TEXT NOT NULL,
    tool TEXT NOT NULL,
    resource TEXT NOT NULL,
    args_digest TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    status TEXT NOT NULL,
    decided_by TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    expires_at TEXT,
    single_use INTEGER NOT NULL DEFAULT 1,
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS grants (
    id TEXT PRIMARY KEY,
    delegator TEXT NOT NULL,
    recipient TEXT NOT NULL,
    parent_grant TEXT,
    tenant_id TEXT NOT NULL,
    scopes TEXT NOT NULL DEFAULT '[]',
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    signature TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    seq INTEGER NOT NULL,
    run_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    layer TEXT NOT NULL,
    event_type TEXT NOT NULL,
    decision TEXT,
    tool TEXT,
    resource TEXT,
    action_digest TEXT,
    detail TEXT NOT NULL DEFAULT '{}',
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    task TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    outcome TEXT NOT NULL DEFAULT '{}',
    config TEXT NOT NULL DEFAULT 'B3'
);
CREATE TABLE IF NOT EXISTS evaluation_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    config TEXT NOT NULL,
    scenario TEXT NOT NULL,
    passed INTEGER NOT NULL,
    expected TEXT NOT NULL DEFAULT '',
    observed TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS memory_records (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    content TEXT NOT NULL,
    source_authority TEXT NOT NULL,
    source_scope TEXT NOT NULL,
    sensitivity TEXT NOT NULL,
    provenance_lineage TEXT NOT NULL DEFAULT '[]',
    valid INTEGER NOT NULL DEFAULT 1,
    revoked INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_secrets (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    secret TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS egress_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    destination TEXT NOT NULL,
    allowed INTEGER NOT NULL,
    ts TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT 'New chat',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    ts TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS crm_customers (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    plan TEXT NOT NULL,
    monthly_price REAL NOT NULL,
    expiry TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    to_addr TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL,
    sent_by TEXT NOT NULL,
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS exports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    resource TEXT NOT NULL,
    n_rows INTEGER NOT NULL,
    exported_by TEXT NOT NULL,
    ts TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str) -> None:
        self.path = path
        self.lock = threading.RLock()
        # auto-create the parent directory so a fresh unzip never crashes
        parent = os.path.dirname(os.path.abspath(path))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------------- generic helpers -----------------
    def execute(self, sql: str, params: tuple = ()) -> None:
        with self.lock:
            self.conn.execute(sql, params)
            self.conn.commit()

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def one(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def close(self) -> None:
        self.conn.close()

    # ---------------- typed helpers -------------------
    def settings_row(self, table: str, tenant_id: str) -> dict:
        row = self.one(
            f"SELECT * FROM {table} WHERE tenant_id = ?", (tenant_id,)
        )
        if row is None:
            self.execute(f"INSERT INTO {table} (tenant_id) VALUES (?)", (tenant_id,))
            row = self.one(f"SELECT * FROM {table} WHERE tenant_id = ?", (tenant_id,))
        return row

    def update_settings(self, table: str, tenant_id: str, fields: dict) -> None:
        cols, vals = [], []
        for k, v in fields.items():
            cols.append(f"{k} = ?")
            if isinstance(v, (list, dict)):
                import json as _json
                v = _json.dumps(v)
            vals.append(v)
        vals.append(tenant_id)
        sql = (f"UPDATE {table} SET {', '.join(cols)} WHERE tenant_id = ?")
        with self.lock:
            self.settings_row(table, tenant_id)  # ensure row exists
            self.conn.execute(sql, tuple(vals))
            self.conn.commit()

    @staticmethod
    def _jloads(v: Any, default: Any) -> Any:
        try:
            return json.loads(v) if v not in (None, "") else default
        except Exception:
            return default
