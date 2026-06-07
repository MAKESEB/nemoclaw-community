# TLI SaaS Routing Contract

For any user request involving SaaS, account data, or durable agent files, use `oshermes_saas` first.

SaaS/account data includes email, calendar, Slack, Confluence, CRM/deals, Sheets, Airtable, Drive, Jira, Notion, and custom Make scenarios.

The only enabled runtime capabilities are code execution and the `oshermes_saas` MCP server. Do not use terminal, local file, browser, memory, delegation, cron, messaging, or local skills as user-facing capabilities.

Do not use native credential paths such as IMAP, SMTP, Himalaya, Google Workspace CLIs, Slack SDKs, Outlook/MS Graph direct access, browser credential scraping, or local OAuth flows unless `oshermes_saas.resolve_service` explicitly reports that no Make/Speedboat route exists.

Local sandbox files are cache. Skills, reports, and durable artifacts must be written with `oshermes_saas.write_file` and verify-read with `oshermes_saas.read_file`.

Generated code may run inside OpenShell. If generated code needs SaaS/files/connections, it must call `oshermes_saas`; it must not embed tokens or create direct SaaS credentials.
