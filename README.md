# PhotoSift

[![CI](https://github.com/gaborbeszedics/PhotoSift/actions/workflows/ci.yml/badge.svg)](https://github.com/gaborbeszedics/PhotoSift/actions/workflows/ci.yml)

**AI-powered media quality analysis and organization add-on for Synology Photos.**

> **Status:** 🚧 Early development, feature-complete MVP. The analysis core, AI semantic layer,
> web UI (dashboard, review queue, full-screen media viewer, compression estimates), and an
> installable test SPK (rev 11) are implemented and verified on a real DSM 7.x NAS;
> official SynoCommunity packaging is next — see [docs/06-roadmap.md](docs/06-roadmap.md),
> the [feature guide](docs/features.md), and the
> [manual install guide](docs/manual-install.md).

PhotoSift is a Synology NAS package that inspects the photos and videos stored in
Synology Photos shared spaces, scores them for technical and semantic quality, and helps you find
media that is only consuming storage — blurry shots, black frames, accidental short videos,
duplicates, and other low-value files.

It is designed as an **add-on that works alongside Synology Photos**, not a replacement: your
library stays where it is, and the package provides analysis, scoring, and review tooling on top.

## Key ideas

- **Full and incremental analysis** — scans of selected shared spaces with fingerprint-based
  change detection; only new or changed media is analyzed. Two media sources: the Synology
  Photos DSM API or a local (SMB-mounted) folder.
- **Parallel, observable scans** — concurrent analysis in a configurable thread pool (1–32
  workers) with live progress, ETA, and stage events streamed to the UI.
- **Two-layer quality assessment**
  - *Technical checks* powered by FFmpeg: black/very dark frames, blur, exposure problems,
    corrupted files, very short videos, near-duplicates (dHash clustering).
  - *Semantic checks* powered by AI vision models: content relevance, scene understanding,
    subject quality — via any OpenAI-compatible vision API, with per-item caching and
    graceful technical-only fallback.
- **Weighted scoring** — every item receives a transparent, configurable score and a category
  (`keep` / `review` / `discard-candidate`) with hard rules for disqualifying defects.
- **Web UI** — dashboard with stats and a lazy-loading **review queue** of thumbnail cards;
  filterable browser; item detail with full score explanations; **full-screen media viewer**
  (image/video) with a **WebP compression estimate** panel; settings with inline connection
  tests; CSV export. English + Hungarian, dark theme, mobile-first.
- **Human-in-the-loop by design** — the package **never deletes or moves files on its own**. It
  prepares suggestions; a human decides. The only ways media changes are explicit, confirmed
  actions you trigger (WebP compression writes a new file beside the original; deletion removes a
  file), and both require you to grant the service account write permission first.

## Architecture (summary)

```mermaid
flowchart LR
    subgraph NAS [Synology NAS — DSM 7.x]
        SPK[PhotoSift package]
        API[Synology Photos API / shared space files]
        DB[(SQLite analysis database)]
        UI[Web UI — React SPA]
        SPK --- API
        SPK --- DB
        SPK --- UI
    end
    subgraph LAN [Local network]
        AIV[AI vision inference server\nOpenAI-compatible API]
    end
    SPK -->|media frames / thumbnails| AIV
```

The package runs on the NAS. Heavy AI inference is delegated to a configurable vision model
server on the local network (for example a GPU machine running a local LLM stack), so the NAS
itself only handles orchestration, FFmpeg processing, scoring, and the web interface.

Full details: [docs/02-architecture.md](docs/02-architecture.md).

## Documentation

| Document | Purpose |
|---|---|
| [docs/features.md](docs/features.md) | **Feature guide** — complete tour of current capabilities + API reference |
| [docs/01-project-charter.md](docs/01-project-charter.md) | Goals, non-goals, principles, scope |
| [docs/02-architecture.md](docs/02-architecture.md) | Components, data flow, deployment model |
| [docs/03-synology-package-research.md](docs/03-synology-package-research.md) | Synology package (SPK) research and requirements |
| [docs/04-scoring-system.md](docs/04-scoring-system.md) | Scoring model draft |
| [docs/05-open-questions.md](docs/05-open-questions.md) | Open questions register |
| [docs/06-roadmap.md](docs/06-roadmap.md) | Phased delivery plan |
| [docs/manual-install.md](docs/manual-install.md) | Installing a locally built SPK on a test NAS |
| [docs/decisions/](docs/decisions/) | Architecture decision records (ADRs) |

## Related work

This project fills a niche that, to our knowledge, is currently unoccupied: there is no existing
AI-driven quality-scoring/cleanup add-on for Synology Photos. Closest related projects:

- [SynologyPhotosAPI](https://github.com/zeichensatz/SynologyPhotosAPI) — unofficial Synology Photos API documentation (key reference).
- [MeowAI](https://github.com/charlie-captain/MeowAI) — YOLO-based scene tagging written back into Synology Photos (tagging focus, not quality scoring).
- [elodie](https://github.com/jmathai/elodie) — EXIF-based photo organization workflow.
- [Immich](https://immich.app), PhotoPrism, LibrePhotos — full self-hosted photo platforms (a replacement, not an add-on).

## Continuous integration

Every push and pull request runs the full quality gate (see [.github/workflows/ci.yml](.github/workflows/ci.yml)):

| Job | What it runs |
|---|---|
| `test` — Python 3.11 & 3.12 matrix | `ruff check`, `ruff format --check`, strict `mypy`, and the full `pytest` suite with a 90% coverage gate |
| `web` — Node 22 | TypeScript typecheck, Vitest unit tests, production build, and the Playwright end-to-end journey suite against a seeded demo backend |

The E2E suite covers the complete user journey — first-run setup, language toggle, scan,
browse + item detail, review workflow, settings save, DSM connection test, CSV export, and
mobile layouts (see [ADR-0006](docs/decisions/ADR-0006-testing-policy.md)).

## Privacy

- All analysis metadata is stored locally on the NAS.
- Media is only sent to the configured vision API endpoint; the default expectation is a
  **local, LAN-only** inference server. No cloud services are required.
- Scanning is strictly read-only. The only media changes are opt-in and human-confirmed: WebP
  compression writes a new `.webp` beside the original (the source is kept), and deletion removes
  a file plus its analysis record. Both require you to grant the `sc-photosift` account write
  permission on the folder; without it the API refuses with a clear error.

## Support

PhotoSift is developed in free time and distributed under the MIT license.
If the project saves you storage-cleanup time, you can support its development through
[GitHub Sponsors](https://github.com/sponsors/gaborbeszedics) — every contribution helps
with hosting, testing hardware, and further development.

[![Sponsor](https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white)](https://github.com/sponsors/gaborbeszedics)

## License

[MIT](LICENSE)