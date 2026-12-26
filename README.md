# PhotoSift

[![CI](https://github.com/gaborbeszedics/PhotoSift/actions/workflows/ci.yml/badge.svg)](https://github.com/gaborbeszedics/PhotoSift/actions/workflows/ci.yml)

**AI-powered media quality analysis and organization add-on for Synology Photos.**

> **Status:** 🚧 Early development. The analysis core, AI semantic layer, web UI, and a local
> test SPK build are implemented; official SynoCommunity packaging is next —
> see [docs/06-roadmap.md](docs/06-roadmap.md) and the
> [manual install guide](docs/manual-install.md).

PhotoSift is a Synology NAS package that inspects the photos and videos stored in
Synology Photos shared spaces, scores them for technical and semantic quality, and helps you find
media that is only consuming storage — blurry shots, black frames, accidental short videos,
duplicates, and other low-value files.

It is designed as an **add-on that works alongside Synology Photos**, not a replacement: your
library stays where it is, and the package provides analysis, scoring, and review tooling on top.

## Key ideas

- **Full and incremental analysis** — scheduled scans of selected shared spaces, plus detection of
  newly uploaded media.
- **Two-layer quality assessment**
  - *Technical checks* powered by FFmpeg: black/very dark frames, blur, exposure problems,
    corrupted files, very short videos, near-duplicates.
  - *Semantic checks* powered by AI vision models: content relevance, scene understanding,
    subject quality — via any OpenAI-compatible vision API.
- **Weighted scoring** — every item receives a transparent, configurable score and a category
  (`keep` / `review` / `discard-candidate`).
- **Web UI** — browse, filter, and review scored media in your own browser.
- **Human-in-the-loop by design** — the package **never deletes or moves files automatically**.
  It prepares suggestions; a human decides.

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
browse + item detail, review workflow, settings save, and CSV export (see
[ADR-0006](docs/decisions/ADR-0006-testing-policy.md)).

## Privacy

- All analysis metadata is stored locally on the NAS.
- Media is only sent to the configured vision API endpoint; the default expectation is a
  **local, LAN-only** inference server. No cloud services are required.
- The package never modifies, moves, or deletes your media files.

## Support

PhotoSift is developed in free time and distributed under the MIT license.
If the project saves you storage-cleanup time, you can support its development through
[GitHub Sponsors](https://github.com/sponsors/gaborbeszedics) — every contribution helps
with hosting, testing hardware, and further development.

[![Sponsor](https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white)](https://github.com/sponsors/gaborbeszedics)

## License

[MIT](LICENSE)