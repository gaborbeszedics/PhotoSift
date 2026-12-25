# ADR-0006: Testing policy — tests ship with every implementation step

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The project aims for professional, publicly releasable quality. Testing must not be deferred to a
later "hardening" phase; it is part of every delivery step from the very first line of code.

## Decision

1. **Every implementation step ships with its tests simultaneously.** Code without tests does not
   land. Each roadmap phase's exit criteria include test coverage for everything delivered in that
   phase.
2. **Backend (Python):** unit tests for every check/worker/module, integration tests for the
   Synology Photos integration layer and scan orchestrator (against fixtures/mocks, never a real
   NAS in CI). Coverage measured with `pytest-cov`; target: high coverage on core logic
   (scoring, checks, persistence), pragmatic minimum on glue code.
3. **Web UI:** end-to-end tests with **Playwright** covering the full user journey
   (configure → scan → review → export) plus component-level tests for critical UI logic.
4. **CI:** GitHub Actions runs lint + unit/integration tests on every push; E2E suite runs when
   the UI exists (Phase 3+).
5. **No destructive operations in tests either** — fixtures and temp directories only.

## Consequences

- Slightly slower per-step delivery, but no test debt and a trustworthy public release.
- Test infrastructure (pytest config, fixtures, coverage gate) is part of the Phase 1 skeleton.
- Playwright setup becomes an explicit Phase 3 deliverable.
