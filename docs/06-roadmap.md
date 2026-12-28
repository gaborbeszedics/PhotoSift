# Roadmap

Phased delivery plan. Each phase ends with verifiable artifacts; open questions
([05-open-questions.md](05-open-questions.md)) are resolved as they block a phase.

## Phase 0 — Foundation ✅ (this commit)

- Repository initialized (public, MIT).
- Full documentation set: charter, architecture, package research, scoring draft, open
  questions, roadmap, ADRs.
- **Exit criteria:** docs reviewed; no personal/environment-specific values in the repo.

## Phase 1 — Analysis core (headless)

- [x] Python project skeleton (`src/spmanager` package, pytest + coverage gate at 90%, ruff,
      mypy strict, GitHub Actions CI on Python 3.11/3.12).
- [x] `MediaSource` protocol abstraction (ADR-0007); official DSM API client is next.
- [x] Incremental scan orchestrator with SQLite persistence and fingerprint change detection
      (ADR-0008): new / changed / unchanged / removed item accounting.
- [x] Technical check core: video duration, resolution, black frame, blur — pure logic with
      pluggable measurement inputs (FFmpeg signalstats layer comes next).
- [x] DSM official API client (`spmanager.dsm`): auth session, entry.cgi calls, injectable
      transport; Synology Photos source with fixture-tested response mapping (Q08).
- [x] FFmpeg integration layer (`spmanager.ffmpeg`): ffprobe parsing, blackdetect intervals,
      grayscale frame extraction — pure parsers + injectable runner; exposure and corruption
      checks added to the check suite.
- [x] Duplicate detection (`spmanager.duplicates`): pure-Python 64-bit dHash over FFmpeg-extracted
      9x8 grayscale frames, Hamming distance, single-linkage clustering (Q16).
- [x] Measurements wired into the scanner: optional FFmpeg probe per analyzed item (measured
      duration/dimensions/corruption), dHash computation and storage, duplicate clustering with
      persisted groups (`duplicate_groups` table).
- [x] Pixel-level checks live: one 480x360 grayscale frame per item feeds luma statistics
      (black frame, exposure) and a pure-Python Laplacian variance (blur); the same frame is
      block-averaged to 9x8 for the duplicate dHash — a single FFmpeg decode per item. The blur
      threshold is configurable (`CheckConfig.blur_variance_threshold`) and the measured values
      are stored in the check details for field tuning.
- **Exit criteria:** headless scan of a real library produces scored items in SQLite;
  re-scan is incremental; unit tests for each check.

## Phase 2 — AI semantic layer ✅

- [x] OpenAI-compatible vision client (`spmanager.vision`): stdlib-only HTTP transport,
      bounded retries with linear backoff, injectable transport for tests (Q04, Q05).
- [x] Frame extraction for analysis: single downscaled JPEG frame per item via FFmpeg
      (`extract_jpeg_frame`); video multi-frame sampling deferred to calibration (Q06).
- [x] Structured JSON responses: strict prompt contract, deterministic parsing with
      clamping, tag normalization, and issue allow-list validation.
- [x] Caching: per-item semantic cache in SQLite (`semantic_cache` table) so unchanged
      items are never re-analyzed; corrupt cache entries trigger transparent re-analysis.
- [x] Scoring engine v1 (`spmanager.scoring`): weighted aggregation with renormalization,
      hard rules (undecodable file, black frame, too-short video, accidental shot), and
      keep/review/discard-candidate categories; scores persisted in `item_scores`.
- [x] Technical-only fallback: when the endpoint is down or returns garbage, analysis
      degrades gracefully to technical checks only (tested).
- **Exit criteria:** end-to-end run with a local vision server (on-device validation);
  technical-only fallback mode works when the endpoint is down. ✅ (fallback covered by tests)

## Phase 3 — Web UI

Delivered in three committed sub-steps: **3a backend API → 3b frontend → 3c i18n/auth/E2E**.

### 3a — Backend API ✅

- [x] Stdlib HTTP API layer (`spmanager.api`, ADR-0012): pure request→response `App` logic
      behind a thin `ThreadingHTTPServer` adapter; path router with `{param}` support.
- [x] REST endpoints: items (filter/paginate/search), item detail, review workflow, stats,
      scan control, settings (with API-key masking), CSV export (Q19).
- [x] Local auth v1 (ADR-0010): first-run setup, PBKDF2 password hashing, session tokens.
- [x] Scan service: background-thread scans with SSE live progress (`/api/scan/events`).
- [x] Thread-safe SQLite access (`spmanager.db.LockedConnection`) shared by API + scan worker.
- [x] Storage additions: review status (with migration), list/count/detail/stats queries.
- **Exit criteria:** endpoint suite green over real sockets; 270 tests, 94% coverage.

### 3b — Frontend ✅

- [x] React/Vite/TS/MUI SPA: dashboard, item browser, detail view with score explanation, review
      workflow, settings (Q10, Q11, Q14, Q19).
- [x] Typed API client with unit tests (Vitest); i18n scaffolding with EN catalog.
- [x] Vite dev proxy to the local API; production build typechecked and verified in a browser.
- **Exit criteria:** 17 frontend tests green; full-stack smoke test (setup → dashboard → browse →
      detail → review → settings) passed against the real backend.

### 3c — i18n, auth UI, E2E ✅

- [x] EN + HU message catalogs at launch with a language switcher (ADR-0010); catalog-parity tests.
- [x] Login/setup screens (local auth v1) verified end-to-end.
- [x] Playwright E2E suite (ADR-0006): 7 tests covering the full journey — first-run setup,
      language toggle, scan, browse + detail, review workflow, settings save, CSV export —
      run against a seeded demo backend (`tests/e2e/serve_demo.py`) and the production build.
- [x] CI: dedicated `web` job runs typecheck, unit tests, build, and the E2E suite on every push.

- **Exit criteria:** full user journey usable in a browser: configure → scan → review → export. ✅

## Phase 4 — SPK packaging

- [x] Packaging decisions settled: noarch, `ffmpeg7` SPK dependency, port 8715,
      `SERVICE_USER = auto`, minimal wizard (Q01, Q02, Q10, Q13) —
      [ADR-0013](decisions/ADR-0013-spk-packaging.md).
- [x] Service entry point `spmanager/__main__.py`: env-driven configuration
      (`SPMANAGER_DATA_DIR`/`HOST`/`PORT`, optional `SPMANAGER_DSM_*`), graceful
      pre-config fallback (empty source until DSM connection is set up), tested.
- [x] spksrc package directory `spk/photosift/`: Makefile (INFO is generated from it by
      the build), `src/service-setup.sh`, minimal install/upgrade wizard, placeholder icon.
- [x] Static package validation tests (ADR-0006): Makefile variables, service script
      contract, wizard JSON validity, PNG signature — 25 tests.
- [x] Local test SPK builder `tools/build_spk.py` assembles an installable `.spk`
      (plain tar container, INFO + package.tgz + scripts + icons + wizard) without the
      spksrc toolchain; 9 validation tests. Manual install guide:
      [docs/manual-install.md](manual-install.md).
- [x] Web UI redesign: dark theme with green primary and rounded surfaces
      (`web/src/theme.ts`), mobile-first layout pass, mobile-viewport E2E coverage.
- [x] Synology Photos connection panel in Settings (host/account/password/folder
      id/HTTPS): stored in the settings DB with password masking, takes effect on
      the next scan without a restart; env vars remain as a fallback.
- [x] **NAS verification** — SPK installed and running on a real DSM 7.x NAS (DS923+,
      `sc-photosift` service user, port 8715); local-folder source scanning a 155-item
      library; manual install guide with permission screenshots:
      [docs/manual-install.md](manual-install.md).
- **Exit criteria:** SPK installs cleanly from a local build; service survives reboot;
  uninstall leaves no residue outside `@appdata`. ✅ (install + scan verified on real NAS)

## Phase 4b — Feature expansion & hardening ✅

Delivered after the first successful NAS deployment, driven by real-library usage:

- [x] **Scan observability** — progress counts, ETA estimate, and stage events (probe /
      analyze / score) streamed over SSE; dashboard scan panel with live progress bar.
- [x] **Parallel analysis** — two-pass scanner (fingerprint filter → concurrent analysis)
      using a `ThreadPoolExecutor`; worker count configurable via `scoring.scan_workers`
      (1–32, default 4) with a Settings slider.
- [x] **Review queue on the dashboard** — lazy-loading thumbnail cards for items awaiting a
      human decision, with score bars, category chips, view-media and delete buttons; real
      offset-based pagination (fixed an infinite-request loop found in testing).
- [x] **Thumbnail endpoint** — `GET /api/items/{id}/thumbnail` extracts JPEG preview frames
      on demand via FFmpeg; query-token auth for `<img>` tags.
- [x] **Full-screen media viewer** — `GET /api/items/{id}/file` serves original images/videos;
      `MediaViewer` dialog with native video playback, reachable from review-queue cards and
      browser rows.
- [x] **WebP compression estimate** — `GET /api/items/{id}/compress-estimate` performs a real
      FFmpeg conversion and reports current vs. estimated size + savings; shown in the viewer.
- [x] **Review feedback & i18n polish** — toast confirmation on review-state changes;
      middle-truncated paths with tooltips; type/category/review table values translated (EN+HU).
- [x] **Thread-safety hardening** — `LockedConnection.query_one/query_all` hold the lock across
      execute+fetch, fixing a cursor race exposed by concurrent UI requests.
- [x] **Settings layout** — full-width two-column card grid on wide screens.
- [x] **Guarded destructive operations** — real WebP compression (`POST /api/items/{id}/compress`)
      and permanent deletion (`DELETE /api/items/{id}`), each behind a write-permission probe and a
      confirmation dialog; plus a visual folder picker (`GET /api/fs/browse`) for the local-folder
      setting.
- [x] **Localized AI output** — vision descriptions/tags follow the interface language, with an
      `Auto` / `English` / `Magyar` selector in Settings → *Vision endpoint*.
- **Exit criteria:** all gates green (backend 90% coverage, ruff/mypy strict, frontend
  typecheck/unit/build/E2E); feature set documented in [docs/features.md](features.md). ✅

## Phase 4c — Field feedback & duplicate workspace ✅

Driven by real-NAS field reports (DS218play startup, HEIC previews) and library cleanup needs:

- [x] **Fault-tolerant scans** — per-item try/except with a failed-items report; DSM pagination
      fallback; throttled session cleanup (rev-14).
- [x] **Re-analysis on demand** — `POST /api/items/{id}/reanalyze` for single checks, vision
      (cache-bypassing), or the full set; honest partial-score chips (rev-14/16).
- [x] **Startup robustness** — `find_python()` probes multiple runtime locations; post-start
      health check surfaces early crashes with a log tail instead of a fake "started" (rev-15/17).
- [x] **Pixel-level technical checks** — one 480x360 grayscale frame per item feeds luma
      statistics (black frame, exposure) and a pure-Python Laplacian variance (blur); the same
      frame block-averages to 9x8 for the duplicate dHash. Blur threshold configurable via
      `scoring.blur_variance_threshold` with a Settings slider (rev-16/17).
- [x] **HEIC preview fallback chain** — viewer falls back file → thumbnail → error; FFmpeg
      failures log their stderr tail; `-pix_fmt yuv420p` for 10-bit HEIC (rev-16).
- [x] **Duplicates comparison workspace** — dedicated tab (`GET /api/duplicates`): layered
      (opacity blend) and slider (wipe) comparison modes, per-side metadata panels, candidate
      pickers for larger groups, and keep-left/keep-right actions that delete the other copy
      behind the usual confirmation + write-permission gate; `delete_item` now also prunes the
      item from other duplicate groups (rev-17).
- [x] **WebP-aware compression UX** — files already in WebP never get a compression estimate or
      button (the backend rejects them anyway) (rev-17).

## Phase 5 — SynoCommunity publication

- GitHub Actions build pipeline; release artifacts.
- PR against SynoCommunity/spksrc following community conventions (Q17, Q20).
- **Exit criteria:** PR merged (or manual-install path documented as fallback); package appears
  in the SynoCommunity repository.

## Phase 6 — Hardening & polish

- Calibration helper, performance tuning for large libraries, additional community languages
  beyond EN/HU (Q14), documentation site, screenshots/GIFs for the README.

## Working agreements

- Every phase updates [05-open-questions.md](05-open-questions.md) and adds ADRs for decisions.
- Destructive operations (WebP compression, deletion) are allowed only as explicit, human-confirmed
  actions gated by a write-permission probe; scanning stays read-only. Enforced by design and review.
- Public repository hygiene: no environment-specific values, secrets, or personal identifiers.
- **Tests are mandatory with every implementation step** — no code lands without its test suite;
  comprehensive coverage is a phase exit criterion (unit + integration for backend, Playwright
  E2E for the web UI in Phase 3). See [ADR-0006](decisions/ADR-0006-testing-policy.md).
  in commits, docs, or issues.