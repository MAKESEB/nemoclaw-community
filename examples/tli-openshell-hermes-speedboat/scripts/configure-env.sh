#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXAMPLE_DIR="$(cd "$DIR/.." && pwd)"
ENV_FILE="$EXAMPLE_DIR/.env"
EXAMPLE_ENV="$EXAMPLE_DIR/.env.example"

if [[ ! -f "$ENV_FILE" ]]; then
  cp "$EXAMPLE_ENV" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  echo "Created $ENV_FILE from .env.example"
fi

python3 - "$ENV_FILE" <<'PY'
from __future__ import annotations

import getpass
import pathlib
import re
import sys

env_path = pathlib.Path(sys.argv[1])
lines = env_path.read_text(encoding="utf-8").splitlines()


def current(key: str) -> str:
    prefix = f"{key}="
    for line in lines:
        if line.startswith(prefix):
            return line[len(prefix):]
    return ""


def set_value(key: str, value: str) -> None:
    prefix = f"{key}="
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            lines[index] = f"{key}={value}"
            return
    lines.append(f"{key}={value}")


def extract_speedboat(raw: str) -> tuple[str, str]:
    raw = raw.strip()
    if not raw:
        return "", ""
    url_match = re.search(r"https://[A-Za-z0-9.-]+/mcp", raw)
    token_patterns = [
        r"Authorization:\s*Bearer\s+([A-Za-z0-9._-]+)",
        r'"Authorization"\s*:\s*"Bearer\s+([^"]+)"',
        r"'Authorization'\s*:\s*'Bearer\s+([^']+)'",
        r"\bBearer\s+([A-Za-z0-9._-]+)",
    ]
    for pattern in token_patterns:
        match = re.search(pattern, raw)
        if match:
            return match.group(1), url_match.group(0) if url_match else ""
    if re.fullmatch(r"[A-Za-z0-9._-]+", raw):
        return raw, url_match.group(0) if url_match else ""
    return "", url_match.group(0) if url_match else ""


print("Configure TLI OpenShell Hermes + Speedboat.")
print("Leave a prompt empty to keep the current value.")
print()

openai_current = current("OPENAI_API_KEY")
openai = getpass.getpass(
    f"OPENAI_API_KEY / compatible OpenAI key [{ 'set' if openai_current else 'empty' }]: "
).strip()
if openai:
    set_value("OPENAI_API_KEY", openai)

print()
print("Speedboat input examples:")
print('  Bearer only: <your-token>')
print('  Header: Authorization: Bearer <your-token>')
print('  Claude: claude mcp add --transport http speedboat https://eu1.make.net/mcp --header "Authorization: Bearer <your-token>"')
print('  JSON one-line: {"mcpServers":{"speedboat":{"url":"https://eu1.make.net/mcp","headers":{"Authorization":"Bearer <your-token>"}}}}')
speedboat_raw = getpass.getpass(
    f"SPEEDBOAT_MCP_BEARER_TOKEN/config [{ 'set' if current('SPEEDBOAT_MCP_BEARER_TOKEN') else 'empty' }]: "
)
token, url = extract_speedboat(speedboat_raw)
if speedboat_raw.strip() and not token:
    raise SystemExit("Could not extract a Speedboat bearer token from the pasted value.")
if token:
    set_value("SPEEDBOAT_MCP_BEARER_TOKEN", token)
if url:
    set_value("SPEEDBOAT_MCP_URL", url)
elif not current("SPEEDBOAT_MCP_URL"):
    set_value("SPEEDBOAT_MCP_URL", "https://eu1.make.net/mcp")

if current("SPEEDBOAT_MCP_URL") != "https://eu1.make.net/mcp":
    raise SystemExit(
        "This example's sealed runtime policy currently allows only "
        "SPEEDBOAT_MCP_URL=https://eu1.make.net/mcp"
    )

env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
env_path.chmod(0o600)
print()
print(f"Updated {env_path}")
print("Secrets were stored locally in .env for OpenShell provider registration; Hermes will receive placeholders only.")
PY
