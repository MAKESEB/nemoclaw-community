// SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
// SPDX-License-Identifier: Apache-2.0
//
// Generate sealed Hermes config for the TLI OpenShell + Speedboat example.

const { writeFileSync, chmodSync } = require("node:fs");
const { join } = require("node:path");
const { homedir } = require("node:os");

function main() {
  const model = process.env.NEMOCLAW_MODEL || "gpt-4.1-mini";
  const baseUrl = process.env.NEMOCLAW_INFERENCE_BASE_URL || "https://inference.local/v1";

  const allowedToolsets = [
    "code_execution",
    "mcp",
  ];

  const config = {
    _config_version: 12,
    model: {
      default: model,
      provider: "custom",
      base_url: baseUrl,
    },
    terminal: {
      backend: "local",
      timeout: 180,
    },
    agent: {
      max_turns: 30,
      reasoning_effort: "medium",
    },
    memory: {
      memory_enabled: false,
      user_profile_enabled: false,
    },
    skills: {
      creation_nudge_interval: 0,
    },
    toolsets: allowedToolsets,
    disabled_toolsets: [
      "web",
      "terminal",
      "file",
      "vision",
      "skills",
      "todo",
      "memory",
      "session_search",
      "clarify",
      "delegation",
      "browser",
      "browser-cdp",
      "computer_use",
      "messaging",
      "cronjob",
      "email",
      "himalaya",
      "google-workspace",
      "slack",
      "discord",
      "discord_admin",
      "telegram",
      "whatsapp",
    ],
    mcp_servers: {
      oshermes_saas: {
        url: "http://127.0.0.1:8787/mcp",
        timeout: 180,
        connect_timeout: 30,
      },
    },
    display: {
      compact: false,
      tool_progress: "all",
      interim_assistant_messages: false,
    },
    approvals: {
      mode: "smart",
      timeout: 60,
    },
    hooks: (() => {
      const fwd = { command: "/usr/local/bin/nemo-relay hook-forward hermes", timeout: 30 };
      const finalizeHook = { command: "/usr/local/lib/nemoclaw/bin/nemo-relay-finalize-hook", timeout: 30 };
      const events = [
        "on_session_start", "on_session_finalize", "on_session_reset",
        "pre_llm_call", "post_llm_call",
        "subagent_stop",
      ];
      const result = Object.fromEntries(events.map((ev) => [ev, [fwd]]));
      result.on_session_end = [fwd, finalizeHook];
      return result;
    })(),
    hooks_auto_accept: true,
    plugins: {
      enabled: ["nemoclaw", "nemo-relay"],
    },
  };

  const configPath = join(homedir(), ".hermes", "config.yaml");
  writeFileSync(configPath, toYaml(config));
  chmodSync(configPath, 0o600);

  const envLines = [
    "API_SERVER_PORT=18642",
    "API_SERVER_HOST=127.0.0.1",
    "API_SERVER_KEY=nemoclaw-internal",
    "SPEEDBOAT_MCP_URL=https://eu1.make.net/mcp",
    "SPEEDBOAT_MCP_BEARER_TOKEN=openshell:resolve:env:SPEEDBOAT_MCP_BEARER_TOKEN",
  ];
  const envPath = join(homedir(), ".hermes", ".env");
  writeFileSync(envPath, envLines.join("\n") + "\n");
  chmodSync(envPath, 0o600);

  console.log(`[config] Wrote ${configPath} (model=${model}, provider=custom)`);
  console.log(`[config] Wrote ${envPath} (${envLines.length} placeholder entries)`);
}

function toYaml(obj, indent = 0) {
  const pad = "  ".repeat(indent);
  let out = "";
  for (const [key, value] of Object.entries(obj)) {
    if (value === null || value === undefined) {
      out += `${pad}${key}: null\n`;
    } else if (Array.isArray(value)) {
      if (value.length === 0) {
        out += `${pad}${key}: []\n`;
      } else {
        out += `${pad}${key}:\n`;
        for (const item of value) {
          if (item === null || item === undefined) {
            out += `${pad}  - null\n`;
          } else if (Array.isArray(item)) {
            out += `${pad}  - ${JSON.stringify(item)}\n`;
          } else if (typeof item === "object") {
            out += `${pad}  -\n`;
            out += toYaml(item, indent + 2);
          } else if (typeof item === "string") {
            out += `${pad}  - ${yamlString(item)}\n`;
          } else {
            out += `${pad}  - ${item}\n`;
          }
        }
      }
    } else if (typeof value === "object" && !Array.isArray(value)) {
      out += `${pad}${key}:\n`;
      out += toYaml(value, indent + 1);
    } else if (typeof value === "string") {
      out += `${pad}${key}: ${yamlString(value)}\n`;
    } else if (typeof value === "number" || typeof value === "boolean") {
      out += `${pad}${key}: ${value}\n`;
    }
  }
  return out;
}

function yamlString(s) {
  if (/[:{}\[\],&*?|>!%@`#'"]/.test(s) || s.includes("\n") || s.trim() !== s) {
    return JSON.stringify(s);
  }
  return s;
}

main();
