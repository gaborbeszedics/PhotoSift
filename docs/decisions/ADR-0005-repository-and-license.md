# ADR-0005: Repository name and MIT license

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The project needs a public repository name and an open-source license before publication.
SynoCommunity-adjacent tooling is predominantly MIT/BSD-licensed.

## Decision

- Repository name: **PhotoSift** (public; renamed from SynologyPhotosManager on 2026-12-26 —
  see the rename note below).
- License: **MIT**.

## Rename note (2026-12-26)

The repository was renamed from **SynologyPhotosManager** to **PhotoSift**. The original name
overstated the package's role: PhotoSift never moves, renames, or deletes media — it scores and
flags items for human review. "Sift" captures the actual behavior (filtering a library down to
what is worth keeping) while staying short and package-friendly. The Python module name
(`spmanager`) and internal identifiers are unchanged.

## Consequences

- Permissive license maximizes reuse and compatibility with community packaging conventions.
- Third-party component licensing must still be verified for the final SPK (Q20) — notably
  FFmpeg build flags (LGPL vs GPL) if a static build is bundled.
- The name is descriptive and searchable; no personal or environment-specific identifiers are
  used anywhere in the repository.