---
name: safe-code-runner
description: Run generated code inside OpenShell while keeping SaaS access behind Make/Speedboat.
---

# Safe Code Runner

Generated code may run in this sandbox, but SaaS access stays brokered.

## Rules

- Generated code must not embed tokens.
- Generated code must not open direct SaaS credential flows.
- Generated code that needs SaaS data must use `oshermes_saas` or Make-backed workflows.
- Write generated-code notes and reusable snippets to Speedboat Files/Knowledge.
- Treat browser/web/computer-use as research surfaces, not credential bypasses.

If direct network access is blocked by OpenShell policy, do not work around it.
Use `oshermes_saas.resolve_service` and report the missing route if needed.
