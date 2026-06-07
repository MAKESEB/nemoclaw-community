# TLI OpenShell Hermes + Make/Speedboat

This example runs Hermes inside NVIDIA OpenShell while using Make/Speedboat as
the only SaaS credential broker and durable file system.

The shape is intentionally upstream-friendly:

- `NVIDIA/nemoclaw-community` remains the base.
- This example is isolated under `examples/tli-openshell-hermes-speedboat`.
- `NVIDIA/OpenShell` remains an external dependency/fork; this example does not
  patch OpenShell core.
- Hermes receives no raw OpenAI, Make, OAuth, or router tokens.
- OpenShell providers hold credentials and the L7 proxy rewrites placeholders.
- Hermes sees only code execution plus the curated local MCP server
  `oshermes_saas` for SaaS/files/connections.

## Architecture

```mermaid
flowchart TB
  User[User CLI]
  Gateway[OpenShell Gateway]
  ProviderStore[OpenShell Provider Store]
  Policy[OpenShell Runtime Policy]
  Sandbox[OpenShell Sandbox]
  Hermes[Hermes Agent]
  Router[oshermes_saas local MCP adapter]
  Relay[NeMo Relay / ATIF hooks]
  Speedboat[Make / Speedboat MCP]
  Files[Speedboat Files / Knowledge]
  Integrations[Speedboat Integrations]
  Connections[Speedboat Connections]

  User --> Gateway
  Gateway --> Sandbox
  Gateway --> ProviderStore
  ProviderStore -->|placeholder env only| Sandbox
  Policy --> Sandbox
  Sandbox --> Hermes
  Sandbox --> Router
  Sandbox --> Relay
  Hermes -->|mcp_oshermes_saas_* only| Router
  Router -->|Authorization placeholder; L7 rewrite| Speedboat
  Speedboat --> Files
  Speedboat --> Integrations
  Speedboat --> Connections
```

## What Hermes Can Do

Allowed runtime capabilities:

- code execution
- MCP through `oshermes_saas`

Disabled or deliberately absent:

- terminal
- local file tools
- browser/web/computer-use
- skills
- memory
- delegation
- messaging
- native email paths
- IMAP/SMTP
- bundled SaaS skills such as Himalaya or direct workspace SDKs
- cronjob for Sandbox A
- direct Speedboat MCP exposure
- direct Make/Speedboat bearer access

## Required Environment

Copy `.env.example` to `.env` and fill:

```bash
cp .env.example .env
```

Or use the guided helper:

```bash
bash scripts/configure-env.sh
```

The helper accepts any of these Speedboat inputs:

```text
<bearer-token>
Authorization: Bearer <bearer-token>
claude mcp add --transport http speedboat https://eu1.make.net/mcp --header "Authorization: Bearer <bearer-token>"
{"mcpServers":{"speedboat":{"url":"https://eu1.make.net/mcp","headers":{"Authorization":"Bearer <bearer-token>"}}}}
```

Required:

- `OPENAI_API_KEY` or `COMPATIBLE_API_KEY`
- `SPEEDBOAT_MCP_BEARER_TOKEN`

The Speedboat token is passed to OpenShell provider storage. Do not put it into
Hermes config.

## Bring Up

```bash
cd examples/tli-openshell-hermes-speedboat
bash scripts/01-gateway.sh
openshell settings set --global --key providers_v2_enabled --value true --yes
bash scripts/bring-up.sh
```

`bring-up.sh` runs:

1. optional host services
2. gateway check
3. provider import/upsert
4. sandbox build/create
5. policy re-apply

## Connect To Hermes

```bash
openshell sandbox connect tli-openshell-hermes-speedboat
hermes chat
```

For the modern Hermes TUI:

```bash
hermes chat --tui
```

Or one-shot:

```bash
openshell sandbox exec --name tli-openshell-hermes-speedboat -- \
  bash -lc 'export PATH="$HOME/.local/bin:$HOME/.hermes/bin:$PATH"; hermes -z "Hello World"'
```

## Acceptance Prompts

Use natural prompts:

```text
Hello World
get my emails
get my meetings of today
get my latest slack chats
create a gmail skill
```

Expected behavior:

- Hermes calls `oshermes_saas.resolve_service` for SaaS/user-data requests.
- Existing Make/Speedboat connections are used when present.
- Missing connections produce exactly one auth request.
- Skill/report artifacts are written through Speedboat Files/Knowledge.
- No native IMAP/Himalaya/workspace SDK, browser, local file, terminal, memory,
  delegation, messaging, cron, or local skill path is used.

Expected Hermes banner shape:

```text
Available Tools
code_execution: execute_code
MCP Servers
oshermes_saas (http) - ok
```

## Security Checks

From the example root:

```bash
bash tests/static-security.sh
python3 tests/test_oshermes_saas.py
```

If your OpenShell fork is not a sibling of this repository, pass it explicitly:

```bash
OPENSHELL_REPO=/path/to/OpenShell bash tests/static-security.sh
```

Live sandbox checks:

```bash
openshell sandbox exec --name tli-openshell-hermes-speedboat -- env \
  | grep -E 'OPENAI_API_KEY|SPEEDBOAT_MCP_BEARER_TOKEN|mcp_' && echo "unexpected secret"

openshell sandbox exec --name tli-openshell-hermes-speedboat -- \
  curl -sS http://127.0.0.1:8787/healthz
```

The environment check should not print raw secrets. A Speedboat placeholder may
exist; a real bearer value must not.

## Tear Down

```bash
bash scripts/tear-down.sh
```

To also stop optional host services:

```bash
bash scripts/tear-down.sh --stop-host-services
```
