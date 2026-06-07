#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Phase 3 of 4: import provider profiles and upsert providers.
# This TLI example keeps SaaS credentials in OpenShell provider storage:
# Hermes never receives OpenAI, Make, OAuth, or router tokens.

set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$DIR/_lib.sh"

load_env
assert_speedboat_config

if ! openshell settings get --global 2>/dev/null | grep -qE "providers_v2_enabled\s*=\s*true"; then
  echo "providers_v2_enabled is not set at gateway-global scope." >&2
  echo "Run: openshell settings set --global --key providers_v2_enabled --value true --yes" >&2
  exit 1
fi

echo "Importing TLI provider profiles from $EXAMPLE_DIR/providers/"
for profile_id in tli-speedboat-mcp nemoclaw-atif-export-relay; do
  openshell provider profile delete "$profile_id" >/dev/null 2>&1 || true
done

STAGED_RELAY_PROFILE="$EXAMPLE_DIR/providers/.atif-export-relay.staged.yaml"
trap 'rm -f "$STAGED_RELAY_PROFILE"' EXIT

for profile_file in speedboat-mcp.yaml atif-export-relay.yaml; do
  src="$EXAMPLE_DIR/providers/$profile_file"
  if [[ "$profile_file" == "atif-export-relay.yaml" ]]; then
    sed -e "s|__ATIF_RELAY_HOST__|$ATIF_RELAY_HOST|g" \
        -e "s|__ATIF_RELAY_PORT__|$ATIF_RELAY_PORT|g" \
        "$src" > "$STAGED_RELAY_PROFILE"
    src="$STAGED_RELAY_PROFILE"
  fi
  if ! import_out="$(openshell provider profile import --file "$src" 2>&1)"; then
    if grep -qi "already exists" <<<"$import_out"; then
      echo "  $profile_file: profile already registered"
    else
      printf '%s\n' "$import_out" >&2
      exit 1
    fi
  fi
done

INFERENCE_KEY="${OPENAI_API_KEY:-${COMPATIBLE_API_KEY:-}}"
if [[ -n "$INFERENCE_KEY" ]]; then
  INFERENCE_PROVIDER="compatible-endpoint"
  INFERENCE_MODEL="${NEMOCLAW_MODEL:-gpt-4.1-mini}"
  INFERENCE_BASE_URL="${NEMOCLAW_ENDPOINT_URL:-${OPENAI_BASE_URL:-https://api.openai.com/v1}}"
  echo "Upserting inference provider $INFERENCE_PROVIDER (model: $INFERENCE_MODEL, base: $INFERENCE_BASE_URL)"

  if openshell provider get "$INFERENCE_PROVIDER" >/dev/null 2>&1 \
       && ! provider_type_matches "$INFERENCE_PROVIDER" nvidia; then
    openshell provider delete "$INFERENCE_PROVIDER" >/dev/null
  fi

  if openshell provider get "$INFERENCE_PROVIDER" >/dev/null 2>&1; then
    env -i HOME="$HOME" PATH="$PATH" NVIDIA_API_KEY="$INFERENCE_KEY" \
      openshell provider update "$INFERENCE_PROVIDER" \
        --credential NVIDIA_API_KEY --config "NVIDIA_BASE_URL=$INFERENCE_BASE_URL"
  else
    env -i HOME="$HOME" PATH="$PATH" NVIDIA_API_KEY="$INFERENCE_KEY" \
      openshell provider create --name "$INFERENCE_PROVIDER" --type nvidia \
        --credential NVIDIA_API_KEY --config "NVIDIA_BASE_URL=$INFERENCE_BASE_URL"
  fi

  openshell inference set --no-verify --provider "$INFERENCE_PROVIDER" --model "$INFERENCE_MODEL"
else
  echo "WARNING: neither OPENAI_API_KEY nor COMPATIBLE_API_KEY is set; Hermes will have no LLM." >&2
fi

SPEEDBOAT_PROVIDER="$SANDBOX_NAME-speedboat"
echo "Upserting provider $SPEEDBOAT_PROVIDER (credential: SPEEDBOAT_MCP_BEARER_TOKEN)"
upsert_cred "$SPEEDBOAT_PROVIDER" tli-speedboat-mcp \
  "SPEEDBOAT_MCP_BEARER_TOKEN=$SPEEDBOAT_MCP_BEARER_TOKEN"

if atif_remote_enabled; then
  ATIF_RELAY_AUTH_TOKEN="${ATIF_RELAY_AUTH_TOKEN:-$(atif_relay_token)}"
  export ATIF_RELAY_AUTH_TOKEN
  STORAGE_PROVIDER="$SANDBOX_NAME-atif-export-relay"
  echo "Upserting provider $STORAGE_PROVIDER (credential: ATIF_RELAY_AUTH_TOKEN)"
  upsert_cred "$STORAGE_PROVIDER" nemoclaw-atif-export-relay \
    "ATIF_RELAY_AUTH_TOKEN=$ATIF_RELAY_AUTH_TOKEN"
fi
