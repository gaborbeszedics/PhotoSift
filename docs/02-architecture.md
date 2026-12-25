# Architecture

## Overview

SynologyPhotosManager is a single Synology package (SPK) that runs a Python backend service and a
React single-page web UI on the NAS, plus a thin adapter layer for external AI vision inference.

```mermaid
flowchart TB
    subgraph NAS [Synology NAS — DSM 7.x]
        subgraph PKG [SynologyPhotosManager package]
            WEB[Web UI — React SPA]
            API[Backend API — Python stdlib]
            SCAN[Scan orchestrator\nfull + incremental]
            TECH[Technical analysis workers\nFFmpeg / image metrics]
            SEM[Semantic analysis client\nOpenAI-compatible]
            SCORE[Scoring engine\nweighted rules]
            DB[(SQLite — items, scores,\njobs, settings)]
        end
        PHOTOS[(Synology Photos\nshared space files)]
    end
    subgraph LAN [Local network]
        VISION[Vision inference server\nOpenAI-compatible API\nGPU machine / local LLM stack]
    end

    WEB -->|REST / SSE| API
    API --> SCAN
    SCAN --> PHOTOS
    SCAN --> TECH
    SCAN --> SEM
    TECH --> SCORE
    SEM --> SCORE
    SCORE --> DB
    SEM -->|frames / thumbnails| VISION
```

## Components

### 1. Package shell (SPK)

- Standard Synology package: `INFO` metadata, init/service scripts, PLIST-based file layout.
- Runs as a dedicated low-privilege service user (Synology convention).
- Stores all mutable state under the package's `@appdata` area (SQLite DB, caches, thumbnails).
- Listens on a configurable local port; optionally reachable via DSM reverse proxy.

### 2. Backend (Python)

- **API layer** (Python stdlib `http.server`, see [ADR-0012](decisions/ADR-0012-backend-api-stdlib.md)):
  REST endpoints for settings, scan control, item browsing, score queries; SSE for scan progress.
- **Scan orchestrator**: enumerates media via the Synology Photos API and/or direct shared-space
  file traversal; maintains a work queue; resumable and incremental (content hash / mtime + size
  change detection).
- **Technical analysis workers**: FFmpeg-based probes and filters — luminance histograms (black
  frames), blur estimation (e.g. variance of Laplacian), exposure statistics, duration checks,
  corruption detection, perceptual hashing for near-duplicates.
- **Semantic analysis client**: extracts representative frames (images: downscaled copy; videos:
  sampled keyframes), sends them to the configured vision endpoint, receives structured
  assessments (JSON), stores them.
- **Scoring engine**: combines technical and semantic results into a weighted score and category
  (see [04-scoring-system.md](04-scoring-system.md)). Fully configurable weights/thresholds.
- **Storage**: SQLite. One row per media item with metadata, check results, score, category,
  timestamps. No external database required.

### 3. Web UI (React + Vite + TypeScript + MUI)

- Dashboard: library overview, score distribution, scan status.
- Item browser: filter by category/score/date/folder; per-item detail with thumbnails, check
  breakdown, and explanation of the score.
- Review workflow: mark items as reviewed/ignored; export candidate lists (CSV) for human
  follow-up. **No destructive actions inside the UI.**
- Settings: scan roots, vision endpoint configuration, scoring weights, schedule.

### 4. AI vision adapter

- Protocol: **OpenAI-compatible chat/completions with image inputs** — the de-facto standard that
  covers most local inference stacks (and cloud providers, if a user explicitly chooses one).
- Configuration: base URL, optional API key, model name, timeout, concurrency, retry policy.
- Input preparation: images downscaled to a configurable max dimension; videos reduced to N
  sampled frames. All preprocessing happens on the NAS to limit payload size.
- Failure handling: if the vision endpoint is unreachable, technical-only scoring still completes;
  semantic checks are queued/retried.

### 5. Synology Photos integration

- **Primary**: Synology Photos API (unofficially documented — see
  [zeichensatz/SynologyPhotosAPI](https://github.com/zeichensatz/SynologyPhotosAPI)) for
  metadata: items, albums, people, timestamps, thumbnails.
- **Fallback/complement**: direct read-only traversal of the shared space file tree for files the
  API does not expose.
- **Read-only.** The package never writes to Synology Photos in v1. Tag write-back is a possible
  future extension behind an explicit opt-in.

## Data flow

1. **Enumerate** — scan orchestrator lists items in configured shared spaces (API + filesystem).
2. **Ingest** — new/changed items are recorded in SQLite; unchanged items are skipped.
3. **Technical pass** — FFmpeg/image workers compute metrics; results cached per item.
4. **Semantic pass** — representative frames sent to the vision endpoint; structured responses
   stored.
5. **Score** — scoring engine aggregates all checks into score + category.
6. **Review** — user browses results in the web UI and acts outside the package.

## Deployment model

- Built and packaged via the **SynoCommunity spksrc** framework (cross-compilation, multi-arch
  SPK output) — see [03-synology-package-research.md](03-synology-package-research.md).
- Target: DSM 7.x on x86_64 Synology models (primary); ARM support evaluated later.
- FFmpeg: prefer depending on an existing community FFmpeg package or bundling a static build —
  decision tracked in [05-open-questions.md](05-open-questions.md).
- Python: cross-compiled via spksrc Python package conventions (wheels for target arch).

## Security & privacy posture

- Service runs as a dedicated non-root user with access limited to configured shared spaces and
  `@appdata`.
- Vision endpoint URL is user-configured; documentation recommends LAN-only. No telemetry.
- All secrets (API keys) stored in package configuration, never in the repository or logs.
- The package exposes no destructive endpoints by construction.