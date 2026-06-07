#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Phase 4 of 4: build the Hermes sandbox image and create the OpenShell sandbox.

set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$DIR/_lib.sh"

load_env
assert_speedboat_config
command -v openshell >/dev/null || { echo "openshell not in PATH" >&2; exit 1; }

STAGED_DOCKERFILE="$EXAMPLE_DIR/.Dockerfile.staged"
STAGED_POLICY="$EXAMPLE_DIR/.policy.staged.yaml"
trap 'rm -f "$STAGED_DOCKERFILE" "$STAGED_POLICY"' EXIT

# The Dockerfile trusts the host-side ATIF relay CA. Generate deterministic
# per-host TLS material before every build; files live under a gitignored tls/.
bash "$EXAMPLE_DIR/extras/atif-export-relay/generate-tls-cert.sh" >/dev/null

declare -A DOCKERFILE_ARGS=(
  [NEMOCLAW_BUILD_ID]="$(date +%s)"
  [NEMOCLAW_MODEL]="${NEMOCLAW_MODEL:-gpt-4.1-mini}"
)
if [[ -n "${PHOENIX_COLLECTOR_ENDPOINT:-}" ]]; then
  DOCKERFILE_ARGS[PHOENIX_COLLECTOR_ENDPOINT]="$PHOENIX_COLLECTOR_ENDPOINT"
fi
if [[ -n "${PHOENIX_PROJECT_NAME:-}" ]]; then
  DOCKERFILE_ARGS[PHOENIX_PROJECT_NAME]="$PHOENIX_PROJECT_NAME"
fi
if atif_remote_enabled; then
  echo "ATIF export: mode=relay backend=$(atif_relay_backend)"
  DOCKERFILE_ARGS[ATIF_EXPORT_MODE]="${ATIF_EXPORT_MODE}"
  DOCKERFILE_ARGS[ATIF_RELAY_ENDPOINT]="$ATIF_RELAY_ENDPOINT"
fi

cp "$EXAMPLE_DIR/agents/hermes/Dockerfile" "$STAGED_DOCKERFILE"
for arg in "${!DOCKERFILE_ARGS[@]}"; do
  value="${DOCKERFILE_ARGS[$arg]}"
  sed -i -e "s|^ARG ${arg}=.*|ARG ${arg}=${value}|" "$STAGED_DOCKERFILE"
done

cp "$EXAMPLE_DIR/policy.yaml" "$STAGED_POLICY"
sed -i \
  -e "s|__ATIF_RELAY_HOST__|$ATIF_RELAY_HOST|g" \
  -e "s|__ATIF_RELAY_PORT__|$ATIF_RELAY_PORT|g" \
  "$STAGED_POLICY"

PROVIDER_FLAGS=(--provider "$SANDBOX_NAME-speedboat")
atif_remote_enabled && PROVIDER_FLAGS+=(--provider "$SANDBOX_NAME-atif-export-relay")

echo "Creating sandbox $SANDBOX_NAME (OpenShell will build the image)..."
setsid openshell sandbox create \
  --from "$STAGED_DOCKERFILE" \
  --name "$SANDBOX_NAME" \
  --policy "$STAGED_POLICY" \
  "${PROVIDER_FLAGS[@]}" \
  -- env \
    SPEEDBOAT_MCP_URL="${SPEEDBOAT_MCP_URL:-https://eu1.make.net/mcp}" \
    PHOENIX_COLLECTOR_ENDPOINT="${PHOENIX_COLLECTOR_ENDPOINT:-}" \
  nemoclaw-start </dev/null &
CREATE_PID=$!

SANDBOX_READY_TIMEOUT_SECS="${SANDBOX_READY_TIMEOUT_SECS:-1200}"
echo "Waiting for sandbox $SANDBOX_NAME to reach ready (timeout ${SANDBOX_READY_TIMEOUT_SECS}s)..."
READY=0
_wait_start=$(date +%s)
_deadline=$(( _wait_start + SANDBOX_READY_TIMEOUT_SECS ))
_next_heartbeat=$(( _wait_start + 60 ))
while [ "$(date +%s)" -lt "$_deadline" ]; do
  if openshell sandbox list 2>/dev/null | grep -E "^\s*$SANDBOX_NAME\s" | grep -qi ready; then
    READY=1
    break
  fi
  if ! kill -0 "$CREATE_PID" 2>/dev/null; then
    wait "$CREATE_PID" 2>/dev/null
    echo "openshell sandbox create exited before sandbox reached ready" >&2
    exit 1
  fi
  if [ "$(date +%s)" -ge "$_next_heartbeat" ]; then
    echo "  ... still building/booting ($(( ($(date +%s) - _wait_start) / 60 ))m elapsed)"
    _next_heartbeat=$(( $(date +%s) + 60 ))
  fi
  sleep 2
done

kill -TERM -- -"$CREATE_PID" 2>/dev/null || true
( sleep 2; kill -KILL -- -"$CREATE_PID" 2>/dev/null ) &
SIGKILL_BG_PID=$!
wait "$CREATE_PID" 2>/dev/null || true
kill "$SIGKILL_BG_PID" 2>/dev/null || true
wait "$SIGKILL_BG_PID" 2>/dev/null || true

if [[ "$READY" != "1" ]]; then
  echo "Sandbox did not reach ready in ${SANDBOX_READY_TIMEOUT_SECS}s. Check 'openshell sandbox logs $SANDBOX_NAME'." >&2
  exit 1
fi

echo "Re-applying policy via 'openshell policy set --wait'"
openshell policy set --policy "$STAGED_POLICY" --wait "$SANDBOX_NAME"
echo "Sandbox $SANDBOX_NAME is ready."
