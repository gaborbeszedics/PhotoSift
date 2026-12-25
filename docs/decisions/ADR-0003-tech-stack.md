# ADR-0003: Tech stack — Python backend + React/Vite/TS/MUI web UI

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The backend needs: Synology Photos API integration, FFmpeg orchestration, image metrics,
AI client, scoring, and a local database. The frontend needs a rich review/browsing experience
(grids, filters, per-item score breakdowns).

## Decision

- **Backend:** Python (FastAPI) — mature ecosystem for the required integrations
  (Synology API clients, FFmpeg subprocess orchestration, image libraries, OpenAI-compatible
  clients), and spksrc has established Python packaging conventions.
- **Frontend:** React + Vite + TypeScript + Material UI — component-rich UI with strong typing,
  built to static assets served by the package.
- **Storage:** SQLite — zero external dependencies, fits NAS resource constraints.

## Consequences

- Two build pipelines (Python wheels via spksrc conventions; static SPA bundle) inside one SPK.
- Python cross-compilation constraints apply (Q03): avoid heavy native dependencies in-process;
  FFmpeg handled as an external binary (Q02).
- TypeScript strictness and MUI give a maintainable, professional UI with limited frontend
  expertise required long-term.