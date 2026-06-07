#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
import unittest
import urllib.request
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "agents/hermes/adapters/oshermes_saas/server.py"
URL = ""


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def rpc(method: str, params: dict | None = None) -> dict:
    payload = json.dumps({"jsonrpc": "2.0", "id": int(time.time() * 1000), "method": method, "params": params or {}}).encode()
    req = urllib.request.Request(URL, data=payload, method="POST", headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def call_tool(name: str, arguments: dict) -> dict:
    response = rpc("tools/call", {"name": name, "arguments": arguments})
    text = response["result"]["content"][0]["text"]
    return json.loads(text)


class OSHermesSaaSTest(unittest.TestCase):
    proc: subprocess.Popen

    @classmethod
    def setUpClass(cls) -> None:
        global URL
        port = free_port()
        URL = f"http://127.0.0.1:{port}/mcp"
        env = os.environ.copy()
        env["OSHERMES_SAAS_CONTRACT_MODE"] = "1"
        env["SPEEDBOAT_MCP_BEARER_TOKEN"] = "openshell:resolve:env:SPEEDBOAT_MCP_BEARER_TOKEN"
        cls.proc = subprocess.Popen(
            ["python3", str(SERVER), "--host", "127.0.0.1", "--port", str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        for _ in range(40):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1).read()
                return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("server did not start")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        cls.proc.wait(timeout=5)

    def test_mcp_tool_surface_is_curated(self) -> None:
        tools = rpc("tools/list")["result"]["tools"]
        names = {tool["name"] for tool in tools}
        self.assertEqual(
            names,
            {
                "resolve_service",
                "list_connections",
                "create_connection_request",
                "run_action",
                "search_files",
                "read_file",
                "write_file",
            },
        )

    def test_email_request_resolves_to_gmail_without_native_mail(self) -> None:
        result = call_tool("resolve_service", {"query": "get my emails", "intent": "read"})
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["serviceId"], "gmail")
        self.assertIn("Make/Speedboat", result["policy"])

    def test_existing_gmail_connection_can_run_read_action(self) -> None:
        connections = call_tool("list_connections", {"serviceId": "gmail"})
        self.assertEqual(connections["status"], "ok")
        self.assertTrue(connections["connections"])
        result = call_tool("run_action", {"serviceId": "gmail", "action": "list messages", "input": {"maxResults": 10}})
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["endpointId"], "list-messages")
        self.assertIn("schemaEvidence", result)

    def test_missing_slack_connection_returns_single_auth_request(self) -> None:
        connections = call_tool("list_connections", {"serviceId": "slack"})
        self.assertEqual(connections["connections"], [])
        first = call_tool("create_connection_request", {"serviceId": "slack", "name": "Slack"})
        second = call_tool("create_connection_request", {"serviceId": "slack", "name": "Slack"})
        self.assertEqual(first["status"], "auth.required")
        self.assertEqual(second["status"], "auth.already_requested")

    def test_write_action_blocks_without_approval(self) -> None:
        result = call_tool("run_action", {"serviceId": "gmail", "action": "send message", "input": {}})
        self.assertEqual(result["status"], "approval.required")

    def test_file_write_requires_approval(self) -> None:
        blocked = call_tool("write_file", {"path": "files/skills/gmail/SKILL.md", "content": "# Gmail\n"})
        self.assertEqual(blocked["status"], "approval.required")
        ok = call_tool(
            "write_file",
            {
                "path": "files/skills/gmail/SKILL.md",
                "content": "# Gmail\n",
                "approval": {"approved": True},
                "metadata": {"tags": ["make-saas-skill"], "entityRefs": []},
            },
        )
        self.assertEqual(ok["status"], "ok")
        self.assertIn("verify", ok)

    def test_file_update_mode_reports_missing_document(self) -> None:
        result = call_tool(
            "write_file",
            {
                "path": "files/skills/gmail/SKILL.md",
                "content": "# Gmail\n",
                "mode": "update",
                "approval": {"approved": True},
            },
        )
        self.assertEqual(result["status"], "file.not_found")

    def test_raw_speedboat_bearer_is_rejected_by_client(self) -> None:
        spec = importlib.util.spec_from_file_location("oshermes_saas_server", SERVER)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        old_contract = os.environ.pop("OSHERMES_SAAS_CONTRACT_MODE", None)
        old_token = os.environ.get("SPEEDBOAT_MCP_BEARER_TOKEN")
        try:
            os.environ["SPEEDBOAT_MCP_BEARER_TOKEN"] = "raw-token-value"
            client = module.SpeedboatClient()
            result = client.tool("list_integrations", {"search": "gmail"})
            self.assertEqual(result["status"], "broker_auth_rejected")
        finally:
            if old_contract is not None:
                os.environ["OSHERMES_SAAS_CONTRACT_MODE"] = old_contract
            if old_token is None:
                os.environ.pop("SPEEDBOAT_MCP_BEARER_TOKEN", None)
            else:
                os.environ["SPEEDBOAT_MCP_BEARER_TOKEN"] = old_token


if __name__ == "__main__":
    unittest.main()
