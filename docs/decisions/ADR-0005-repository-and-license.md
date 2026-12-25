# ADR-0005: Repository name and MIT license

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The project needs a public repository name and an open-source license before publication.
SynoCommunity-adjacent tooling is predominantly MIT/BSD-licensed.

## Decision

- Repository name: **SynologyPhotosManager** (public).
- License: **MIT**.

## Consequences

- Permissive license maximizes reuse and compatibility with community packaging conventions.
- Third-party component licensing must still be verified for the final SPK (Q20) — notably
  FFmpeg build flags (LGPL vs GPL) if a static build is bundled.
- The name is descriptive and searchable; no personal or environment-specific identifiers are
  used anywhere in the repository.