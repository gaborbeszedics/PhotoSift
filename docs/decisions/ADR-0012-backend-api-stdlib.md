# ADR-0012: Backend API built on the Python standard library

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

Phase 3 introduces the HTTP API layer behind the web UI. The architecture draft
([02-architecture.md](../02-architecture.md)) originally sketched FastAPI, but the codebase so
far has zero runtime dependencies (stdlib only, with injectable transports and runners), and
[ADR-0009](ADR-0009-python-baseline.md) requires wheel-only native dependencies for SPK
cross-compilation.

FastAPI would pull in `pydantic-core` (Rust-based) plus `starlette`/`uvicorn`, complicating the
spksrc build for DSM target architectures and enlarging the package footprint.

## Decision

The backend API is built on the Python standard library:

1. `http.server.ThreadingHTTPServer` as the socket layer, behind a thin adapter so the request
   handling logic stays pure and unit-testable without opening sockets.
2. A small path router with JSON request/response helpers (no external web framework).
3. Server-Sent Events (SSE) for scan progress streaming — trivial over stdlib, no WebSocket
   dependency needed for one-directional progress updates.
4. Session auth with `secrets` tokens and `hashlib.pbkdf2_hmac` password hashing (stdlib only).

## Consequences

- Zero new runtime dependencies; the SPK packaging story stays simple and fully under our
  control (consistent with ADR-0009).
- The API surface is small and explicit; we own routing/serialization code, covered by tests.
- If the API ever outgrows the stdlib approach, the adapter boundary keeps the swap cheap.
