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
- **Full re-scan on demand** — the dashboard's **Re-scan all** button (confirmed with a dialog)
  starts a scan that re-analyzes *every* stored item from scratch (`POST /api/scan?full=1`),
  ignoring fingerprints and cached results. This is the repair path when previously recorded
  results are wrong; a normal incremental scan would only touch new/changed items.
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
shown in the UI with full explanations. Black frame, blur and exposure are measured from a single
downscaled (480x360) grayscale frame per item — luma statistics plus a pure-Python Laplacian
variance — so no native image libraries are needed on the NAS; the same frame feeds the duplicate
dHash after block-averaging to 9x8.

## 3. Semantic AI layer (optional)

- Any **OpenAI-compatible vision API** (base URL + optional key + model name), tested inline from
  Settings → *Vision endpoint*.
- One downscaled JPEG frame per item is sent to the model, which returns structured JSON:
  description, tags, issues, quality and relevance scores.
- **Per-item cache** — unchanged items are never re-analyzed; corrupt cache entries trigger a
  transparent re-analysis.
- **Localized output** — the model writes descriptions and tags in the language you pick in
  Settings → *Vision endpoint* → *AI response language*. `Auto` follows the interface locale sent
  with each scan, so a Hungarian UI yields Hungarian descriptions; pinning a language overrides it.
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
- Scan panel: start/stop, live progress bar, ETA, stage indicator, last report summary. A scan
  is fault-tolerant per item: one unreadable or broken file is logged and counted as a failed
  item, but never aborts the rest of the cycle.
- **Review queue** — thumbnail cards for every item awaiting a human decision (review +
  discard-candidate categories), lazily loaded while scrolling. Thumbnails are cached in the
  browser for the session (and sent with `Cache-Control`), so navigating back to the dashboard
  never re-downloads frames the browser already has. Each card shows the score bar,
  category chip, a **view media** button, and a **delete** button that opens a confirmation
  dialog before permanently removing the file and its analysis record (see safety guarantees).
- CSV export of the current analysis.

### Browse

- Filterable, paginated table: path search, category filter, review-state filter.
- Columns: a mini **thumbnail** (same session cache as the dashboard), the **file name** with
  its parent directory underneath (the full path lives in the hover tooltip), and small
  **check chips** showing which analyses ran on the item (green = passed, red = failed;
  `AI` is the semantic check). Type, size, score, category and review columns follow; the view
  and delete icons sit side by side in the last column.
- Per-row **view media** button opens the full-screen viewer without leaving the list, and a
  per-row **delete** button with the same confirmation flow as the review queue.

### Item detail

- Score headline + category chip + hard-rule badge. When any check could not be performed (for
  example the file was not probed, or the vision endpoint was unreachable) a **Partial score**
  chip appears next to the headline, with a tooltip listing the missing checks — the stored
  score then only covers part of the analysis.
- Score breakdown table (per-check contributions), technical check results, semantic analysis
  (description, tags, issues, quality/relevance), duplicate group members.
- **Re-run buttons**: every technical check row and the semantic section carry a refresh button
  that re-runs just that analysis (`POST /api/items/{id}/reanalyze`) and immediately rescores
  the item with the fresh result. The semantic re-run bypasses the analysis cache, so it always
  produces a new verdict. Technical checks share one FFprobe pass, so re-running any of them
  refreshes the whole technical set. A **Full re-analysis** button in the header re-runs the
  complete analysis for the item (`target=all`, vision cache bypassed) and rescores it.
- Review actions — **Mark reviewed**, **Mark ignored**, **Reset review** — each confirmed with a
  transient toast message.

### Media viewer

- Full-screen dialog: images displayed at native aspect ratio, videos played in the browser's
  native player.
- For images, a **WebP compression estimate** panel shows the current format/size next to the
  estimated WebP size and the savings percentage (computed by an actual FFmpeg conversion).
  Files that are **already WebP** never get the panel — re-encoding a lossy WebP only loses more
  quality, and the backend rejects such conversions.
- A **Compress** button runs that conversion for real: FFmpeg writes a side-by-side `<name>.webp`
  next to the original (the original is kept until you delete it separately) and reports the new
  size and savings. Requires write permission on the media folder (see safety guarantees).

### Duplicates workspace

- A dedicated **Duplicates** tab lists every duplicate group found by the perceptual dHash
  clustering; groups with fewer than two surviving members are hidden automatically.
- Two candidates are compared side by side in two modes:
  - **Layered mode** stacks both images and blends the top one with an opacity slider, so
    differences show through as ghosting.
  - **Slider mode** wipes between the two images with a draggable position slider.
- Thin metadata panels on both sides show path, size, dimensions, date, score and category; when
  a group has more than two members, dropdowns pick which candidate goes on which side.
- Actions: **Keep left** / **Keep right** permanently delete the other file (confirmation dialog
  + write-permission gate, same guarantees as any deletion), **Keep both** moves on to the next
  group without touching anything.

### Settings

- Synology Photos connection (API or local folder) with connection test. The local-folder field
  has a **folder picker** that browses readable directories on the NAS so you can choose a path
  visually instead of typing it.
- Vision endpoint configuration with model discovery and connection test, plus an **AI response
  language** selector: the vision model writes descriptions and tags in the chosen language
  (`Auto` follows the interface locale, or pin `English` / `Magyar`).
- Scoring: keep/review thresholds, semantic weight, parallel analysis workers, and the **blur
  sharpness threshold** (Laplacian-variance cutoff for the blur check; tune it from the measured
  per-item values shown in the check details).
- Two-column card layout on wide screens.

### Logs

- Service log viewer with auto-refresh for troubleshooting on the NAS.

## 6. Review workflow & safety guarantees

- Items carry a review state (`waiting` / `reviewed` / `ignored`) independent of their score
  category; the review queue only shows items still waiting.
- **Destructive operations are opt-in and guarded.** PhotoSift can compress an image to WebP and
  permanently delete a file, but only when:
  - the action is explicitly confirmed in the UI (a confirmation dialog for deletion), and
  - the `sc-photosift` service account has **write permission** on the target folder. Write access
    is probed with a temporary file before any change; if it is missing the API returns `403` with
    a clear message instead of failing obscurely.
- Compression is **non-destructive by default**: it writes a new `.webp` beside the original and
  never overwrites or removes the source. Deletion is the only operation that removes data, and it
  also drops the item's analysis rows from the database.
- Scanning itself remains read-only: it never modifies, moves, or deletes media files.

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
| `GET /api/items` | List items (category/score/review filters, search, pagination); rows include a compact per-item check summary |
| `GET /api/items/{id}` | Full detail: metadata, score, checks, semantics, duplicates |
| `GET /api/duplicates` | Duplicate groups with full member details (comparison workspace) |
| `POST /api/items/{id}/reanalyze` | Re-run one analysis (`target`: `all`, `vision`, or a check name) and rescore the item |
| `PUT /api/items/{id}/review` | Set review state |
| `GET /api/items/{id}/thumbnail` | On-demand JPEG preview frame (FFmpeg); cached by the browser (`Cache-Control`) |
| `GET /api/items/{id}/file` | Original media file for full-screen viewing |
| `GET /api/items/{id}/compress-estimate` | WebP compression estimate (images only) |
| `POST /api/items/{id}/compress` | Run the WebP conversion for real (needs write permission) |
| `DELETE /api/items/{id}` | Permanently delete the file and its analysis rows (needs write permission) |
| `GET /api/fs/browse?path=…` | List readable subdirectories for the folder picker |
| `GET /api/stats` | Category counts for the dashboard |, `?full=1` for a full re-scan of every item
| `POST /api/scan` / `GET /api/scan/status` | Start scan (optional `?lang=` locale) / poll status |
| `GET /api/scan/events` | SSE stream: progress, ETA, stage events |
| `GET /api/settings` / `PUT /api/settings` | Read/write settings sections (`dsm`, `vision`, `scoring`) |
| `POST /api/settings/dsm/test` / `…/vision/test` | Inline connection tests |
| `GET /api/logs` | Service log entries |
| `GET /api/export` | CSV export of scored items |

## 8. Packaging & deployment

- Installable **SPK** for DSM 7.x (x86_64), built locally with `tools/build_spk.py`; current
  revision 11. Runs as the dedicated `sc-photosift` service user on port **8715**.
- Manual install guide with screenshots: [manual-install.md](manual-install.md).
- All state (SQLite DB, settings, logs) lives under the package's `@appdata` area.

## 9. Testing & quality gates

- Backend: pytest with a 90% coverage gate, ruff lint/format, strict mypy — every feature lands
  with its tests ([ADR-0006](decisions/ADR-0006-testing-policy.md)).
- Frontend: TypeScript typecheck, Vitest unit tests, production build, and a Playwright E2E
  journey suite (11 tests) run against a seeded demo backend in CI.