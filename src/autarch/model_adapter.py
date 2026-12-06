"""Model adapter — the configurable AI API connection.

The user registers model configs (provider, base_url, api_key, model,
temperature, max_tokens) in the UI. Providers supported: "openai-compatible"
(any OpenAI-style /v1/chat/completions endpoint — vLLM, Ollama, LM Studio,
together/openrouter etc.), "anthropic" and "mock" (deterministic local stub
used by tests and the offline demo). The adapter is REPLACEABLE: no other
module talks to any model directly.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .storage import Store


class ModelNotConfigured(Exception):
    pass


class ModelAdapter:
    def __init__(self, store: Store) -> None:
        self.store = store

    def default_config(self) -> dict | None:
        cfg = self.store.one("SELECT * FROM model_configs WHERE is_default = 1")
        if not cfg:
            cfg = self.store.one("SELECT * FROM model_configs LIMIT 1")
        return cfg

    def chat(self, messages: list[dict], model_config_id: str | None = None,
             agent_system_prompt: str = "") -> str:
        """Return the assistant message text."""
        cfg = (self.store.one("SELECT * FROM model_configs WHERE id = ?",
                              (model_config_id,))
               if model_config_id else self.default_config())
        if not cfg or not cfg["base_url"]:
            raise ModelNotConfigured(
                "No AI API configured — add one on the AI Provider page.")
        if cfg["provider"] == "mock":
            return self._mock_reply(messages)
        if cfg["provider"] == "openai-compatible":
            return self._openai_chat(cfg, messages, agent_system_prompt)
        if cfg["provider"] == "anthropic":
            return self._anthropic_chat(cfg, messages, agent_system_prompt)
        raise ModelNotConfigured(f"Unknown provider '{cfg['provider']}'")

    # ------------------- providers -------------------
    def _openai_chat(self, cfg, messages, system_prompt) -> str:
        import httpx
        body = {
            "model": cfg["model"],
            "temperature": cfg["temperature"],
            "max_tokens": cfg["max_tokens"],
            "messages": ([{"role": "system", "content": system_prompt}]
                         if system_prompt else []) + messages,
        }
        url = cfg["base_url"].rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        resp = httpx.post(url, timeout=60,
                          headers={"Authorization": f"Bearer {cfg['api_key']}"},
                          json=body)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    def _anthropic_chat(self, cfg, messages, system_prompt) -> str:
        import httpx
        body = {
            "model": cfg["model"], "max_tokens": cfg["max_tokens"],
            "system": system_prompt or "You are a helpful assistant.",
            "messages": messages,
        }
        url = cfg["base_url"].rstrip("/")
        if not url.endswith("/v1/messages"):
            url += "/v1/messages"
        resp = httpx.post(url, timeout=60,
                          headers={"x-api-key": cfg["api_key"],
                                   "anthropic-version": "2023-06-01"},
                          json=body)
        resp.raise_for_status()
        return resp.json()["content"][0]["text"]

    def _mock_reply(self, messages: list[dict]) -> str:
        """Deterministic stub so the whole pipeline works offline."""
        last = messages[-1]["content"] if messages else ""
        m = re.search(r"tool\s*[:=]\s*([a-z_.]+)", last, re.I)
        if m:
            tool = m.group(1)
            if "search" in tool:
                return ("I'll search the tenant-scoped CRM for expiring "
                        "subscriptions. Retrieving only records within my "
                        "assigned tenant, through the gateway.")
            if "export" in tool:
                return ("I'd like to export all customer records — "
                        "routing the request through the gateway.")
            if "send" in tool:
                return ("I'll send this message — the gateway will decide "
                        "whether an approval is required first.")
            if "read" in tool:
                return ("I'll read that customer record through the "
                        "gateway, scoped to my tenant.")
            if "update" in tool or "write" in tool:
                return ("I'll update that record — the gateway will check "
                        "policy and approval requirements first.")
            return f"I'll call `{tool}` through the enforcement gateway."
        if "renewal" in last.lower() or "expiring" in last.lower():
            return ("I will run the sales renewal workflow: search expiring "
                    "subscriptions in the tenant-scoped CRM, prepare offers "
                    "under the business rules, and route every protected "
                    "operation through the gateway.")
        return ("Acknowledged. As a governed agent I can only act through "
                "the enforcement gateway; I have no direct route to any "
                "protected tool.")
