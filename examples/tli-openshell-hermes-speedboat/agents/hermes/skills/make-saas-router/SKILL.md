---
name: make-saas-router
description: Route SaaS and user-account requests through Make/Speedboat first.
---

# Make SaaS Router

Use this skill whenever the user asks for SaaS/user-account data or SaaS actions.

Examples:

- get my emails
- get my meetings of today
- get my latest Slack chats
- find deals
- read Confluence documentation
- create a Gmail skill

## Required Flow

1. Call `oshermes_saas.resolve_service` with the user's natural-language request.
2. Call `oshermes_saas.list_connections` for the resolved `serviceId`.
3. If no connection exists, call `oshermes_saas.create_connection_request` exactly once and return the auth URL to the user.
4. If a connection exists, call `oshermes_saas.run_action`.
5. For write-like actions, get explicit approval before running.

## Do Not Use

- IMAP
- SMTP
- Himalaya
- native Google Workspace tools
- native Slack SDKs
- direct Outlook/MS Graph access
- browser credential scraping
- local OAuth flows

Make/Speedboat is the SaaS broker. If Make/Speedboat cannot resolve the request,
say that clearly and ask whether the user wants a new Make connection/workflow.
