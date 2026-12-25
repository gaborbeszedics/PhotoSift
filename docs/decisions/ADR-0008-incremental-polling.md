# ADR-0008: Incremental detection via polling

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

New/changed media must be detected between full scans. Options: (a) scheduled polling with a
fingerprint comparison (path, mtime, size) stored in SQLite, or (b) event-driven detection via
DSM-specific mechanisms.

## Decision

1. **v1 uses polling only** — scheduled incremental scans comparing file fingerprints against the
   SQLite state; configurable interval.
2. Event-driven detection is explicitly kept as a **possible future enhancement**, not v1 scope.

## Consequences

- Simple, robust, works on every DSM 7.x version.
- Detection latency equals the configured scan interval — acceptable for a media cleanup tool.
