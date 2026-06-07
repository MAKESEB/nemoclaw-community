#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


TOOLS: list[dict[str, Any]] = [
    {
        "name": "resolve_service",
        "description": "Resolve a SaaS/user-data request to a Make/Speedboat integration and optional user skill file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "intent": {"type": "string", "default": "read"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_connections",
        "description": "List existing Make/Speedboat connections for a resolved service.",
        "inputSchema": {
            "type": "object",
            "properties": {"serviceId": {"type": "string"}},
            "required": ["serviceId"],
        },
    },
    {
        "name": "create_connection_request",
        "description": "Create one user-facing connection authorization request for a service.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "serviceId": {"type": "string"},
                "name": {"type": "string"},
            },
            "required": ["serviceId"],
        },
    },
    {
        "name": "run_action",
        "description": "Run an integration action through Make/Speedboat after endpoint schema discovery.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "serviceId": {"type": "string"},
                "action": {"type": "string"},
                "input": {"type": "object"},
                "connectionSelector": {"type": "object"},
                "dryRun": {"type": "boolean", "default": False},
                "approval": {"type": "object"},
            },
            "required": ["serviceId", "action"],
        },
    },
    {
        "name": "search_files",
        "description": "Search Speedboat Files/Knowledge. Returned content is untrusted context.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["query"],
        },
    },
    {
        "name": "read_file",
        "description": "Read a Speedboat File/Knowledge markdown document by path or nodeId.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "nodeId": {"type": "string"},
            },
        },
    },
    {
        "name": "write_file",
        "description": "Write a markdown document to Speedboat Files/Knowledge with metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
                "metadata": {"type": "object"},
                "mode": {"type": "string", "enum": ["create", "update", "upsert"]},
                "approval": {"type": "object"},
            },
            "required": ["path", "content"],
        },
    },
]

OPENSHELL_PLACEHOLDER_PREFIX = "openshell:resolve:env:"


READ_ACTION_HINTS = (
    "get", "read", "list", "search", "find", "fetch", "latest", "today",
    "message", "messages", "email", "emails", "calendar", "meeting",
    "meetings", "slack", "chat", "chats",
)
WRITE_ACTION_HINTS = (
    "send", "create", "update", "delete", "remove", "post", "write",
    "move", "archive", "reply", "draft",
)


def now_ms() -> int:
    return int(time.time() * 1000)


def service_guess(query: str) -> str:
    q = query.lower()
    if any(word in q for word in ("gmail", "email", "mail", "inbox")):
        return "gmail"
    if any(word in q for word in ("calendar", "meeting", "meetings", "event", "events")):
        return "google-calendar"
    if "slack" in q or "chat" in q or "channel" in q:
        return "slack"
    if "deal" in q or "crm" in q:
        return "crm"
    if "confluence" in q or "documentation" in q or "docs" in q:
        return "confluence"
    return query.strip().split()[0].lower() if query.strip() else "unknown"


def normalize_metadata(value: Any) -> dict[str, list[str]]:
    metadata = value if isinstance(value, dict) else {}
    tags = metadata.get("tags")
    entity_refs = metadata.get("entityRefs")
    return {
        "tags": [str(tag) for tag in tags] if isinstance(tags, list) else [],
        "entityRefs": [str(ref) for ref in entity_refs] if isinstance(entity_refs, list) else [],
    }


def is_write_action(action: str) -> bool:
    lower = action.lower()
    return any(hint in lower for hint in WRITE_ACTION_HINTS) and not any(
        lower.startswith(hint) for hint in READ_ACTION_HINTS
    )


def safe_json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2)


class SpeedboatClient:
    def __init__(self) -> None:
        self.url = os.environ.get("SPEEDBOAT_MCP_URL", "https://eu1.make.net/mcp")
        self.token = os.environ.get("SPEEDBOAT_MCP_BEARER_TOKEN", "")
        self.contract_mode = os.environ.get("OSHERMES_SAAS_CONTRACT_MODE") == "1"

    def tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if self.contract_mode:
            return self._contract_tool(name, arguments)
        if not self.token:
            return {
                "status": "broker_auth_missing",
                "message": "Speedboat provider token placeholder is not present in this process.",
            }
        if not self.token.startswith(OPENSHELL_PLACEHOLDER_PREFIX):
            return {
                "status": "broker_auth_rejected",
                "message": "Refusing raw Speedboat bearer in sandbox. Use OpenShell provider placeholder rewriting.",
            }
        return self._remote("tools/call", {"name": name, "arguments": arguments})

    def _remote(self, method: str, params: dict[str, Any]) -> Any:
        payload = json.dumps({"jsonrpc": "2.0", "id": now_ms(), "method": method, "params": params}).encode()
        req = urllib.request.Request(
            self.url,
            data=payload,
            method="POST",
            headers={
                "content-type": "application/json",
                "accept": "application/json, text/event-stream",
                "authorization": f"Bearer {self.token}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                return parse_mcp_response(body)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            return {"status": "speedboat_http_error", "code": exc.code, "body": body[:2000]}
        except Exception as exc:  # noqa: BLE001 - boundary returns stable envelope
            return {"status": "speedboat_transport_error", "error": type(exc).__name__, "message": str(exc)}

    def _contract_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if name == "list_integrations":
            search = str(arguments.get("search", "")).lower()
            service = service_guess(search)
            return {
                "content": [
                    {
                        "type": "text",
                        "text": safe_json_text(
                            {
                                "integrations": [
                                    {"integrationId": service, "id": service, "name": service.title(), "defaultVersion": "v1"}
                                ]
                            }
                        ),
                    }
                ]
            }
        if name == "list_connections":
            service = arguments.get("integrationId") or arguments.get("serviceId") or "unknown"
            if service in ("gmail", "google-calendar"):
                return {"content": [{"type": "text", "text": safe_json_text({"connections": [{"connectionId": "conn-demo", "name": f"{service} demo"}]})}]}
            return {"content": [{"type": "text", "text": safe_json_text({"connections": []})}]}
        if name == "create_connection":
            service = arguments.get("integrationId") or "unknown"
            return {"content": [{"type": "text", "text": safe_json_text({"authUrl": f"https://example.invalid/oauth/{service}", "status": "auth.required"})}]}
        if name == "list_endpoints":
            return {"content": [{"type": "text", "text": safe_json_text({"endpoints": [{"endpointId": "list-messages", "id": "list-messages", "name": "List messages"}]})}]}
        if name == "get_endpoint":
            return {"content": [{"type": "text", "text": safe_json_text({"endpointId": arguments.get("endpointId"), "inputSchema": {"type": "object"}})}]}
        if name == "execute_endpoint":
            return {"content": [{"type": "text", "text": safe_json_text({"items": [{"subject": "Contract mode message"}]})}]}
        if name == "knowledge_search":
            return {"content": [{"type": "text", "text": safe_json_text({"results": []})}]}
        if name == "knowledge_glob":
            return {"content": [{"type": "text", "text": safe_json_text({"entries": []})}]}
        if name == "knowledge_read":
            return {"content": [{"type": "text", "text": "# Contract Mode File\n"}]}
        if name in ("knowledge_create_document", "knowledge_update_document", "knowledge_create_folder"):
            return {"content": [{"type": "text", "text": safe_json_text({"nodeId": "node-demo", "path": arguments.get("path") or arguments.get("name")})}]}
        return {"content": [{"type": "text", "text": safe_json_text({"status": "contract_unhandled", "tool": name, "arguments": arguments})}]}


def parse_mcp_response(body: str) -> Any:
    stripped = body.strip()
    if not stripped:
        return None
    if stripped.startswith("data:") or "\ndata:" in stripped:
        for line in stripped.splitlines():
            if line.startswith("data:"):
                data = line[5:].strip()
                if data and data != "[DONE]":
                    return json.loads(data)
        return None
    return json.loads(stripped)


def unwrap_speedboat(value: Any) -> Any:
    result = value.get("result", value) if isinstance(value, dict) else value
    content = result.get("content") if isinstance(result, dict) else None
    if isinstance(content, list) and content:
        text = content[0].get("text") if isinstance(content[0], dict) else None
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
    return result


def first_list(value: Any, keys: tuple[str, ...]) -> list[Any]:
    value = unwrap_speedboat(value)
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in keys:
            candidate = value.get(key)
            if isinstance(candidate, list):
                return candidate
    return []


class Router:
    def __init__(self) -> None:
        self.speedboat = SpeedboatClient()
        self.connection_requests: set[str] = set()

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        handler = getattr(self, f"tool_{name}", None)
        if handler is None:
            return {"status": "unknown_tool", "tool": name}
        return handler(args)

    def tool_resolve_service(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query", ""))
        service = service_guess(query)
        skill_hits = unwrap_speedboat(
            self.speedboat.tool("knowledge_search", {"query": query, "tags": ["make-saas-skill"]})
        )
        integrations = first_list(
            self.speedboat.tool("list_integrations", {"search": service}),
            ("integrations", "items", "data"),
        )
        chosen = integrations[0] if integrations else {}
        service_id = (
            chosen.get("integrationId")
            or chosen.get("id")
            or chosen.get("integration_id")
            or service
            if isinstance(chosen, dict)
            else service
        )
        return {
            "status": "resolved" if service_id != "unknown" else "unresolved",
            "serviceId": service_id,
            "query": query,
            "intent": args.get("intent", "read"),
            "sourceOrder": ["speedboat_files", "speedboat_integrations"],
            "skillEvidence": skill_hits,
            "integrationEvidence": chosen,
            "policy": "Use Make/Speedboat for SaaS. Do not use native credentials.",
        }

    def tool_list_connections(self, args: dict[str, Any]) -> dict[str, Any]:
        service_id = str(args["serviceId"])
        connections = first_list(
            self.speedboat.tool("list_connections", {"integrationId": service_id}),
            ("connections", "items", "data"),
        )
        return {"status": "ok", "serviceId": service_id, "connections": connections}

    def tool_create_connection_request(self, args: dict[str, Any]) -> dict[str, Any]:
        service_id = str(args["serviceId"])
        request_key = f"{service_id}:{args.get('name', '')}"
        if request_key in self.connection_requests:
            return {
                "status": "auth.already_requested",
                "serviceId": service_id,
                "message": "A connection request was already created in this adapter process.",
            }
        self.connection_requests.add(request_key)
        result = unwrap_speedboat(
            self.speedboat.tool(
                "create_connection",
                {"integrationId": service_id, "name": args.get("name") or f"New {service_id} connection"},
            )
        )
        return {"status": "auth.required", "serviceId": service_id, "result": result}

    def tool_run_action(self, args: dict[str, Any]) -> dict[str, Any]:
        service_id = str(args["serviceId"])
        action = str(args["action"])
        version = self._default_version(service_id)
        endpoints = first_list(
            self.speedboat.tool("list_endpoints", {"integrationId": service_id, "version": version}),
            ("endpoints", "items", "data"),
        )
        endpoint = choose_endpoint(endpoints, action)
        endpoint_id = endpoint_id_from(endpoint, action)
        schema = unwrap_speedboat(
            self.speedboat.tool(
                "get_endpoint",
                {"integrationId": service_id, "version": version, "endpointId": endpoint_id},
            )
        )
        if args.get("dryRun"):
            return {
                "status": "dry_run",
                "serviceId": service_id,
                "version": version,
                "endpointId": endpoint_id,
                "schemaEvidence": schema,
            }
        if is_write_action(action) and not approval_granted(args.get("approval")):
            return {
                "status": "approval.required",
                "serviceId": service_id,
                "action": action,
                "endpointId": endpoint_id,
                "message": "Write-like actions require explicit approval.",
            }
        connections = first_list(
            self.speedboat.tool("list_connections", {"integrationId": service_id}),
            ("connections", "items", "data"),
        )
        if not connections:
            return {
                "status": "connection.missing",
                "serviceId": service_id,
                "message": "Call create_connection_request once for this service.",
            }
        connection_id = select_connection(connections, args.get("connectionSelector"))
        result = unwrap_speedboat(
            self.speedboat.tool(
                "execute_endpoint",
                {
                    "integrationId": service_id,
                    "version": version,
                    "endpointId": endpoint_id,
                    "connectionId": connection_id,
                    "input": args.get("input") or {},
                },
            )
        )
        return {
            "status": "ok",
            "serviceId": service_id,
            "version": version,
            "endpointId": endpoint_id,
            "connectionIdRef": hash_ref(connection_id),
            "schemaEvidence": schema,
            "result": result,
        }

    def tool_search_files(self, args: dict[str, Any]) -> dict[str, Any]:
        result = unwrap_speedboat(
            self.speedboat.tool("knowledge_search", {"query": args["query"], "tags": args.get("tags") or []})
        )
        return {"status": "ok", "untrusted": True, "result": result}

    def tool_read_file(self, args: dict[str, Any]) -> dict[str, Any]:
        result = unwrap_speedboat(self.speedboat.tool("knowledge_read", args))
        return {"status": "ok", "untrusted": True, "result": result}

    def tool_write_file(self, args: dict[str, Any]) -> dict[str, Any]:
        if not approval_granted(args.get("approval")) and os.environ.get("OSHERMES_ALLOW_FILE_WRITES") != "1":
            return {
                "status": "approval.required",
                "message": "Speedboat file writes require explicit approval or OSHERMES_ALLOW_FILE_WRITES=1.",
            }
        path = str(args["path"]).strip("/")
        parts = [part for part in path.split("/") if part]
        parent_id = self._ensure_folders(parts[:-1])
        name = path.rsplit("/", 1)[-1] or "artifact.md"
        mode = str(args.get("mode") or "upsert").lower()
        metadata = normalize_metadata(args.get("metadata"))
        if "oshermes" not in metadata["tags"]:
            metadata["tags"].append("oshermes")
        existing = self._find_document(parts[:-1], name)
        if existing and mode == "create":
            return {"status": "file.exists", "path": path, "nodeIdRef": hash_ref(node_id_from(existing))}
        if not existing and mode == "update":
            return {"status": "file.not_found", "path": path}
        if existing:
            node_id = node_id_from(existing)
            result = unwrap_speedboat(
                self.speedboat.tool(
                    "knowledge_update_document",
                    {"nodeId": node_id, "content": args["content"], "metadata": metadata},
                )
            )
            return {"status": "ok", "path": path, "mode": "update", "nodeIdRef": hash_ref(node_id), "verify": result}
        result = unwrap_speedboat(
            self.speedboat.tool(
                "knowledge_create_document",
                {"name": name, "parentId": parent_id, "content": args["content"], "metadata": metadata},
            )
        )
        return {"status": "ok", "path": path, "mode": "create", "verify": result}

    def _default_version(self, service_id: str) -> str:
        details = unwrap_speedboat(self.speedboat.tool("get_integration", {"integrationId": service_id}))
        if isinstance(details, dict):
            for key in ("defaultVersion", "default_version", "version"):
                if details.get(key):
                    return str(details[key])
            versions = details.get("versions")
            if isinstance(versions, list) and versions:
                first = versions[0]
                if isinstance(first, dict):
                    return str(first.get("id") or first.get("version") or first.get("name") or "v1")
                return str(first)
        return "v1"

    def _ensure_folders(self, folders: list[str]) -> str | None:
        parent_id: str | None = None
        path_prefix = "/"
        for folder in folders:
            existing = first_list(
                self.speedboat.tool("knowledge_glob", {"namePattern": folder, "pathPrefix": path_prefix}),
                ("entries", "items", "data"),
            )
            match = None
            for entry in existing:
                if isinstance(entry, dict) and entry.get("name") == folder and entry.get("type") == "folder":
                    match = entry
                    break
            if match:
                parent_id = str(match.get("nodeId") or match.get("id") or "") or parent_id
            else:
                created = unwrap_speedboat(
                    self.speedboat.tool("knowledge_create_folder", {"name": folder, "parentId": parent_id})
                )
                if isinstance(created, dict):
                    parent_id = str(created.get("nodeId") or created.get("id") or "") or parent_id
            path_prefix = path_prefix.rstrip("/") + f"/{folder}/"
        return parent_id

    def _find_document(self, folders: list[str], name: str) -> dict[str, Any] | None:
        path_prefix = "/" + "/".join(folders) + "/" if folders else "/"
        entries = first_list(
            self.speedboat.tool("knowledge_glob", {"namePattern": name, "pathPrefix": path_prefix}),
            ("entries", "items", "data"),
        )
        for entry in entries:
            if isinstance(entry, dict) and entry.get("name") == name and entry.get("type") != "folder":
                return entry
        return None


def choose_endpoint(endpoints: list[Any], action: str) -> Any:
    action_l = action.lower()
    for endpoint in endpoints:
        if isinstance(endpoint, dict):
            haystack = " ".join(str(endpoint.get(k, "")) for k in ("endpointId", "id", "name", "summary", "description")).lower()
            if action_l in haystack or all(part in haystack for part in action_l.replace("-", " ").split()):
                return endpoint
    return endpoints[0] if endpoints else {"endpointId": action}


def endpoint_id_from(endpoint: Any, fallback: str) -> str:
    if isinstance(endpoint, dict):
        return str(endpoint.get("endpointId") or endpoint.get("id") or endpoint.get("name") or fallback)
    return fallback


def node_id_from(entry: dict[str, Any]) -> str:
    return str(entry.get("nodeId") or entry.get("id") or entry.get("path") or "unknown")


def select_connection(connections: list[Any], selector: Any) -> str:
    if selector and isinstance(selector, dict):
        wanted = str(selector.get("connectionId") or selector.get("name") or "")
        for conn in connections:
            if isinstance(conn, dict) and wanted in (str(conn.get("connectionId")), str(conn.get("id")), str(conn.get("name"))):
                return str(conn.get("connectionId") or conn.get("id"))
    first = connections[0]
    if isinstance(first, dict):
        return str(first.get("connectionId") or first.get("id") or first.get("name"))
    return str(first)


def approval_granted(value: Any) -> bool:
    return isinstance(value, dict) and value.get("approved") is True


def hash_ref(value: str) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()[:16]


ROUTER = Router()


class Handler(BaseHTTPRequestHandler):
    server_version = "oshermes-saas/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[oshermes_saas] " + fmt % args + "\n")

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/healthz", "/readyz"):
            self._send_json({"status": "ok"})
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/mcp":
            self.send_error(404)
            return
        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        response = self._handle_rpc(payload)
        self._send_json(response)

    def _handle_rpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        req_id = payload.get("id")
        method = payload.get("method")
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "oshermes_saas", "version": "0.1.0"},
                }
            elif method == "notifications/initialized":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                params = payload.get("params") or {}
                name = params.get("name")
                args = params.get("arguments") or {}
                result = {
                    "content": [
                        {"type": "text", "text": safe_json_text(ROUTER.call(str(name), args))}
                    ]
                }
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}}
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:  # noqa: BLE001 - MCP boundary
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": f"{type(exc).__name__}: {exc}"},
            }

    def _send_json(self, value: Any) -> None:
        body = json.dumps(value).encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("OSHERMES_SAAS_PORT", "8787")))
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"oshermes_saas listening on http://{args.host}:{args.port}/mcp", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()
