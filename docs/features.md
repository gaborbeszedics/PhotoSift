# Feature Guide

A complete tour of everything PhotoSift does today. For the *why* behind design choices see the
[ADRs](decisions/); for the delivery plan see [06-roadmap.md](06-roadmap.md).

## 1. Scanning your library

- **Two media sources** — the official Synology Photos DSM API, or a **local folder** (an SMB
  mount of the photo library) for setups where the API is unavailable. Configurable in
  Settings → *Synology Photos connection*, with an inline **Test connection** button.
- **Incremental by design** — every item is fingerprinted by path + size + mtime. Unchanged
  items are skipped entirely; only new or changed media is analyzed. Removed files are marked
  missing, never deleted.
- **Two-pass scan** — pass one filters unchanged items cheaply; pass two runs the expensive
  analysis (FFmpeg probes, AI vision) only where needed.
- **Parallel analysis** — items are analyzed concurrently in a thread pool. The worker count is
  user-configurable in Settings → *Scoring* → *Parallel analysis workers* (1–32, default 4).
- **Live progress** — the dashboard shows processed/total counts, an ETA estimate, and the
  current stage (probe / analyze / score) streamed over Server-Sent Events.
- **Synology housekeeping folders** (`@eaDir`, `#recycle`, …) are pruned automatically.

## 2. Technical quality checks (FFmpeg, on the NAS)

| Check | What it catches |
|---|---|
| Black / very dark frame | near-black photos and video segments |
| Blur | out-of-focus or motion-blurred items |
| Exposure | over/underexposed histograms |
| Corruption | undecodable or truncated files (hard rule) |
| Very short video | accidental pocket videos (hard rule) |
| Low resolution | tiny or suspiciously inflated files |
| Near-duplicate | 64-bit dHash perceptual hashing + clustering into duplicate groups |

Each check emits a normalized sub-score and a pass/fail status; results are stored per item and
shown in the UI with full explanations.

## 3. Semantic AI layer (optional)

- Any **OpenAI-compatible vision API** (base URL + optional key + model name), tested inline from
  Settings → *Vision endpoint*.
- One downscaled JPEG frame per item is sent to the model, which returns structured JSON:
  description, tags, issues, quality and relevance scores.
- **Per-item cache** — unchanged items are never re-analyzed; corrupt cache entries trigger a
  transparent re-analysis.
- **Graceful degradation** — if the endpoint is down or returns garbage, scoring falls back to
  technical checks only; scans never fail because of the AI layer.

## 4. Scoring & categories

- Weighted aggregation of technical + semantic sub-scores with renormalization.
- **Hard rules** override the weighted score (undecodable file, black frame, too-short video,
  accidental shot) and cap the category at `discard-candidate`.
- Categories: **Keep** / **Review** / **Discard candidate**, driven by two configurable
  thresholds (defaults: keep ≥ 0.65, review ≥ 0.40) plus a configurable semantic weight
  (default 0.30). All sliders live in Settings → *Scoring* with explanatory tooltips.

## 5. Web UI (port 8715)

Dark theme, mobile-first layout, English + Hungarian with an instant language switcher.
Local account system: first-run admin setup, PBKDF2-hashed passwords, session tokens.

### Dashboard

- Library stats: total items and per-category counts.
- Scan panel: start/stop, live progress bar, ETA, stage indicator, last report summary.
- **Review queue** — thumbnail cards for every item awaiting a human decision (review +
  discard-candidate categories), lazily loaded while scrolling. Each card shows the score bar,
  category chip, a **view media** button, and a delete placeholder (deletion is intentionally
  not implemented — see the privacy guarantee below).
- CSV export of the current analysis.

### Browse

- Filterable, paginated table: path search, category filter, review-state filter.
- Long paths are middle-truncated with the full path in a tooltip; type, category and review
  values are fully translated.
- Per-row **view media** button opens the full-screen viewer without leaving the list.

### Item detail

- Score headline + category chip + hard-rule badge.
- Score breakdown table (per-check contributions), technical check results, semantic analysis
  (description, tags, issues, quality/relevance), duplicate group members.
- Review actions — **Mark reviewed**, **Mark ignored**, **Reset review** — each confirmed with a
  transient toast message.

### Media viewer

- Full-screen dialog: images displayed at native aspect ratio, videos played in the browser's
  native player.
- For images, a **WebP compression estimate** panel shows the current format/size next to the
  estimated WebP size and the savings percentage (computed by an actual FFmpeg conversion).

### Settings

- Synology Photos connection (API or local folder) with connection test.
- Vision endpoint configuration with model discovery and connection test.
- Scoring: keep/review thresholds, semantic weight, parallel analysis workers.
- Two-column card layout on wide screens.

### Logs

- Service log viewer with auto-refresh for troubleshooting on the NAS.

## 6. Review workflow & safety guarantees

- Items carry a review state (`waiting` / `reviewed` / `ignored`) independent of their score
  category; the review queue only shows items still waiting.
- **PhotoSift never modifies, moves, or deletes media files.** There is no destructive endpoint
  by construction; the delete button in the UI explains this and points to File Station.

## 7. API reference

All endpoints require a session token (`Authorization: Bearer …`); media endpoints also accept
`?token=…` because `<img>`/`<video>` tags cannot send headers.

| Method & path | Purpose |
|---|---|
| `GET /api/health` | Liveness probe (public) |
| `GET /api/auth/status` | Is setup/login needed? (public) |
| `POST /api/auth/setup` | First-run admin account creation |
| `POST /api/auth/login` / `logout` | Session management |
| `GET /api/auth/me` | Current user |
| `GET /api/items` | List items (category/score/review filters, search, pagination) |
| `GET /api/items/{id}` | Full detail: metadata, score, checks, semantics, duplicates |
| `PUT /api/items/{id}/review` | Set review state |
| `GET /api/items/{id}/thumbnail` | On-demand JPEG preview frame (FFmpeg) |
| `GET /api/items/{id}/file` | Original media file for full-screen viewing |
| `GET /api/items/{id}/compress-estimate` | WebP compression estimate (images only) |
| `GET /api/stats` | Category counts for the dashboard |
| `POST /api/scan` / `GET /api/scan/status` | Start scan / poll status |
| `GET /api/scan/events` | SSE stream: progress, ETA, stage events |
| `GET /api/settings` / `PUT /api/settings` | Read/write settings sections (`dsm`, `vision`, `scoring`) |
| `POST /api/settings/dsm/test` / `…/vision/test` | Inline connection tests |
| `GET /api/logs` | Service log entries |
| `GET /api/export` | CSV export of scored items |

## 8. Packaging & deployment

- Installable **SPK** for DSM 7.x (x86_64), built locally with `tools/build_spk.py`; current
  revision 10. Runs as the dedicated `sc-photosift` service user on port **8715**.
- Manual install guide with screenshots: [manual-install.md](manual-install.md).
- All state (SQLite DB, settings, logs) lives under the package's `@appdata` area.

## 9. Testing & quality gates

- Backend: pytest with a 90% coverage gate, ruff lint/format, strict mypy — every feature lands
  with its tests ([ADR-0006](decisions/ADR-0006-testing-policy.md)).
- Frontend: TypeScript typecheck, Vitest unit tests, production build, and a Playwright E2E
  journey suite (11 tests) run against a seeded demo backend in CI.