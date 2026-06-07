---
name: speedboat-files
description: Store Hermes skills, reports, and durable artifacts in Speedboat Files/Knowledge.
---

# Speedboat Files

Use this skill whenever you create, update, or persist an artifact.

Local sandbox files are cache. Durable files live in Speedboat Files/Knowledge.

## Required Flow

1. Draft the artifact locally only if needed.
2. Write the final markdown through `oshermes_saas.write_file`.
3. Verify the write with `oshermes_saas.read_file`.
4. Report the Speedboat path or node reference, not a local-only path.

## File Types

- `SKILL.md`
- task reports
- test reports
- generated-code notes
- run summaries

## Metadata

Use metadata tags where useful:

- `oshermes`
- `make-saas-skill`
- `skill`
- service-specific tags such as `gmail`, `calendar`, or `slack`

Never store raw credentials, OAuth codes, refresh tokens, bearer tokens, or local
env files.
