#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
REPO_TOP="$(git rev-parse --show-toplevel)"

echo "[static] checking example scope"
git status --porcelain -uall | awk '{print $2}' | while read -r path; do
  case "$path" in
    examples/tli-openshell-hermes-speedboat/*) ;;
    *) echo "Unexpected changed path outside example: $path" >&2; exit 1 ;;
  esac
done

echo "[static] checking provider files"
test -f providers/speedboat-mcp.yaml
test ! -e providers/outlook-email.yaml
test ! -e providers/slack.yaml
test ! -e providers/github.yaml
grep -q "host: eu1.make.net" providers/speedboat-mcp.yaml
grep -q "path: /mcp" providers/speedboat-mcp.yaml
grep -q "SPEEDBOAT_MCP_BEARER_TOKEN" providers/speedboat-mcp.yaml

echo "[static] checking Hermes config generator"
grep -q "oshermes_saas" agents/hermes/generate-config.ts
grep -q "http://127.0.0.1:8787/mcp" agents/hermes/generate-config.ts
grep -q '"code_execution"' agents/hermes/generate-config.ts
grep -q '"mcp"' agents/hermes/generate-config.ts
grep -q ".no-bundled-skills" agents/hermes/Dockerfile
grep -q "/sandbox/AGENTS.md" agents/hermes/Dockerfile
! grep -q "COPY --chown=sandbox:sandbox agents/hermes/skills" agents/hermes/Dockerfile

echo "[static] checking forbidden native SaaS assets"
test ! -d agents/hermes/skills/outlook-email-search
test ! -d agents/hermes/skills/slack-channel-finder
test ! -d agents/hermes/skills/slack-channel-summarizer
test ! -d agents/hermes/skills/github-readonly-live
test ! -d agents/hermes/skills
test ! -d agents/hermes/bridges/outlook
test ! -d agents/hermes/bridges/cron

echo "[static] checking no real secrets in changed example files"
if rg -n --hidden --glob '!assets/**' --glob '!extras/atif-export-relay/tls/**' \
  'sk-proj-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{20,}|mcp_[A-Za-z0-9_-]{35,}|xox[baprs]-[A-Za-z0-9-]{20,}|refresh_token["=: ]+[A-Za-z0-9._-]{20,}' .; then
  echo "Secret-shaped value found" >&2
  exit 1
fi

echo "[static] checking OpenShell core fork is untouched"
OPENSHELL_REPO="${OPENSHELL_REPO:-}"
if [[ -z "$OPENSHELL_REPO" && -d "$REPO_TOP/../OpenShell/.git" ]]; then
  OPENSHELL_REPO="$REPO_TOP/../OpenShell"
fi
if [[ -n "$OPENSHELL_REPO" ]]; then
  if [[ ! -d "$OPENSHELL_REPO/.git" ]]; then
    echo "OPENSHELL_REPO is set but is not a git checkout: $OPENSHELL_REPO" >&2
    exit 1
  fi
  if git -C "$OPENSHELL_REPO" status --short | grep .; then
    echo "OpenShell worktree has local changes; this example must not mutate OpenShell core." >&2
    exit 1
  fi
else
  echo "[static] skipping OpenShell worktree check (set OPENSHELL_REPO=/path/to/OpenShell to enable)"
fi

echo "[static] ok"
