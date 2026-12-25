# ADR-0009: Python 3.11 baseline and dependency strategy

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The backend will be cross-compiled for Synology NAS via the spksrc framework, which builds Python
packages against specific Python versions. Development happens on a desktop OS; the target runtime
is DSM 7.x.

## Decision

1. **Python 3.11 is the baseline** (`requires-python = ">=3.11"` in `pyproject.toml`), pending
   confirmation against the current spksrc Python package definitions (tracked as Q01/Q03 research).
2. Development environment uses the same target Python version.
3. **Native dependencies are restricted**: only packages with existing manylinux wheels or that
   build cleanly from source in the spksrc toolchain are allowed. Heavy native stacks (e.g. OpenCV)
   are avoided where FFmpeg/subprocess-based alternatives exist.

## Consequences

- Reproducible cross-compilation; no surprise build failures on the NAS target.
- Slightly conservative dependency choices; performance-critical image work leans on FFmpeg.
