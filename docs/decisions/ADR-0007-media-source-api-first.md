# ADR-0007: Media source — official API first, filesystem path later (user-selectable)

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

Synology Photos has no officially published public API documentation. Two integration paths exist:
(a) the built-in DSM HTTP API (`SYNO.FotoStation.*` / `SYNO.SynologyPhotos.*` entry points,
unofficially documented), and (b) direct filesystem traversal of shared folders with EXIF metadata.

## Decision

1. **MVP uses path (a) only** — the official DSM HTTP API is the sole media source in v1.
2. The integration layer is built behind an abstract `MediaSource` interface from day one, so a
   second implementation can be added without touching core logic.
3. **Filesystem traversal (path b) is a planned future extension**, not part of v1. When added,
   the user chooses per-scan which source path to use.
4. Path (b), when implemented, will **not be limited to the `photo` shared space** — any shared
   folder selectable by the user will be supported.

## Consequences

- Cleanest v1 scope; no filesystem-layout coupling in the MVP.
- Risk: unofficial API endpoints may shift between DSM releases — mitigated by the adapter
  abstraction and integration tests against recorded fixtures.
