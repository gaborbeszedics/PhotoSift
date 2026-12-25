# ADR-0010: Web UI authentication and internationalization

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The web UI needs an access-control model and a language strategy before implementation.

## Decision

1. **Authentication v1: simple local auth** (local user account + session token).
   **DSM SSO integration is a planned follow-up**, not v1 scope.
2. **Languages at launch: English and Hungarian**, shipped in parallel from the start.
3. The UI is built i18n-ready from day one (message-catalog based, e.g. react-i18next) so the
   community can add further languages later without refactoring.

## Consequences

- Fastest safe path to a usable v1; SSO deferred until the packaging/permission model is settled.
- Dual-language launch increases initial content effort but avoids a painful retrofit and matches
  the project's community ambitions.
