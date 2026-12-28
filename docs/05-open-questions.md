# Open Questions Register

All questions that must be resolved before or during implementation. Status: `open` /
`investigating` / `decided` / `deferred`. Decided items link to an ADR in [decisions/](decisions/).

| ID | Question | Area | Status | Notes |
|---|---|---|---|---|
| Q01 | Exact spksrc architecture name(s) for target x86_64 DSM 7.x NAS models | Packaging | decided | Pure-Python package → `override ARCH=noarch`, one universal SPK — [ADR-0013](decisions/ADR-0013-spk-packaging.md) |
| Q02 | FFmpeg strategy: bundle static build vs. depend on community FFmpeg package | Packaging | decided | Depend on community `ffmpeg7` SPK via `SPK_DEPENDS`; never bundled — [ADR-0013](decisions/ADR-0013-spk-packaging.md) |
| Q03 | Python version & wheel strategy for cross-compiled backend | Packaging | decided | Python 3.11 baseline; wheel-only native deps — [ADR-0009](decisions/ADR-0009-python-baseline.md); verify against current spksrc definitions |
| Q04 | Which vision model(s) to document/recommend for the inference endpoint | AI | open | Must be OpenAI-compatible vision; local-first recommendation; model-agnostic adapter |
| Q05 | Auth & network model between NAS package and vision endpoint | AI / Security | open | API key in package config; LAN-only recommendation; TLS considerations. Vision outages are no longer silent: failed semantic analyses are marked on the item (partial score) and can be re-run from the detail page |
| Q06 | Video frame sampling strategy (count, placement, resolution) | AI | open | Balance payload size vs. semantic accuracy; configurable |
| Q07 | Default scoring thresholds & weights; calibration methodology | Scoring | open | Draft in docs/04; needs real-library calibration |
| Q08 | Synology Photos API endpoints to use (list/thumbnail/metadata); API vs. filesystem traversal split | Integration | decided | v1: official DSM HTTP API only — [ADR-0007](decisions/ADR-0007-media-source-api-first.md); filesystem path (any shared folder) is a future user-selectable option; reference: zeichensatz/SynologyPhotosAPI |
| Q09 | Tag/album write-back into Synology Photos — ever? | Integration | deferred | Explicitly out of v1 scope; opt-in future extension |
| Q10 | Web UI port allocation & DSM reverse-proxy integration | Packaging / UI | decided | `SERVICE_PORT = 8715` (free on DSM 7.x, matches dev/E2E); reverse proxy later — [ADR-0013](decisions/ADR-0013-spk-packaging.md) |
| Q11 | Authentication for the web UI (DSM account? local users? token?) | Security | decided | v1: local auth + session token; DSM SSO planned follow-up — [ADR-0010](decisions/ADR-0010-ui-auth-and-i18n.md) |
| Q12 | Incremental detection mechanism: Synology API events vs. polling (mtime/size/hash) | Integration | decided | Polling only in v1; event-driven is a future option — [ADR-0008](decisions/ADR-0008-incremental-polling.md) |
| Q13 | Service user & permission model (which DSM user/group, shared space ACLs) | Packaging | decided | `SERVICE_USER = auto` (DSM 7 convention); no shared-folder ACLs needed — read-only via API — [ADR-0013](decisions/ADR-0013-spk-packaging.md) |
| Q14 | UI language support: English-only vs. i18n (incl. Hungarian) | UI | decided | EN + HU at launch, i18n-ready for community languages — [ADR-0010](decisions/ADR-0010-ui-auth-and-i18n.md) |
| Q15 | HEIC/large-file handling strategy on NAS (decode cost, thumbnail reuse) | Technical | open | Reuse Synology Photos thumbnails where possible |
| Q16 | Duplicate clustering scale: pHash index size & performance for 100k+ items | Technical | open | Current clustering is O(n²) single-linkage over dHashes, recomputed on every scan — acceptable for MVP library sizes (see `duplicates.py`); needs benchmark on realistic library sizes before scaling up |
| Q17 | Release/versioning policy aligned with SynoCommunity update policy | Packaging | open | See docs.synocommunity.com publishing/update-policy |
| Q18 | ARM model support (later phase?) | Packaging | deferred | v1 targets x86_64 only |
| Q19 | Export format for discard candidates (CSV columns, album links) | UI | decided | v1: CSV via `GET /api/export` — columns: item_id, path, media_type, size_bytes, modified_at (ISO), total_score, category, hard_rule, review_status; album links deferred (read-only v1) |
| Q20 | License compatibility of all bundled third-party components | Legal | open | MIT project; FFmpeg licensing (LGPL/GPL build flags) must be checked |
| Q21 | Official Synology AI Console integration path for PhotoSift | Integration | deferred | Ask Synology whether community packages can become supported AI Console integrations and whether a public developer interface exists; current published integrations do not document Synology Photos or third-party SPKs — see [package research](03-synology-package-research.md#potential-future-integration-synology-ai-console) |
| Q22 | Scan Pause / Cancel / Resume semantics and mid-run settings changes | UI / Technical | open | Recommended design below; not implemented yet |

### Q22 — Pause / Cancel / Resume: recommended behaviour

The incremental design (ADR-0008) already makes **Resume** almost free: a scan only analyzes
items whose fingerprint changed since the last cycle, so "resuming" is simply starting a new
scan — already-analyzed items are skipped. The open decisions are therefore about *stopping*
and *settings freshness*:

- **Cancel (recommended first step).** Cooperative cancellation: a flag checked between items
  in the analysis loop. In-flight FFmpeg/ffprobe/vision calls finish naturally (they are
  bounded by timeouts), then the cycle ends with a `cancelled` state and a partial report.
  No data is lost because every completed item is already persisted.
- **Pause (optional sugar).** A paused scan is a cancelled scan that is not restarted; the UI
  can offer "Resume" as a one-click re-start. True mid-item pausing is not worth the complexity:
  items are analyzed atomically and persisting half-analyzed state would complicate scoring.
- **Settings mid-run.** The scanner factory already rebuilds the scanner (and thus re-reads DSM,
  vision, and scoring settings) at every scan start. Recommendation: keep that behaviour —
  changes made during a running scan apply to the next scan or to an explicit Resume, never to
  items already analyzed in the current cycle. This keeps scores within one cycle consistent
  (same weights for every item) while still letting users react quickly.
- **UI shape.** `Pause`/`Cancel` buttons appear only while `state == running`; after Cancel the
  dashboard shows "cancelled — N of M items analyzed" with a prominent Resume (= Start scan)
  button. The scan report gains `cancelled_items` alongside the existing `failed_items`.

## Decided (see ADRs)

| ID | Decision | ADR |
|---|---|---|
| D01 | Distribution route: SynoCommunity spksrc PR (primary) | [ADR-0001](decisions/ADR-0001-distribution-route.md) |
| D02 | AI inference location: external LAN vision server (OpenAI-compatible) | [ADR-0002](decisions/ADR-0002-ai-inference-location.md) |
| D03 | Tech stack: Python backend + React/Vite/TS/MUI web UI | [ADR-0003](decisions/ADR-0003-tech-stack.md) |
| D04 | Documentation language: English | [ADR-0004](decisions/ADR-0004-documentation-language.md) |
| D05 | Testing policy: tests mandatory with every implementation step; Playwright for web UI E2E | [ADR-0006](decisions/ADR-0006-testing-policy.md) |
| D06 | Media source: official API first (v1); filesystem path later, user-selectable, any shared folder | [ADR-0007](decisions/ADR-0007-media-source-api-first.md) |
| D07 | Incremental detection: polling only in v1; events as future option | [ADR-0008](decisions/ADR-0008-incremental-polling.md) |
| D08 | Python 3.11 baseline; wheel-only native dependencies | [ADR-0009](decisions/ADR-0009-python-baseline.md) |
| D09 | UI auth: local first, DSM SSO later; i18n: EN + HU at launch | [ADR-0010](decisions/ADR-0010-ui-auth-and-i18n.md) |
| D10 | Community funding via GitHub Sponsors only | [ADR-0011](decisions/ADR-0011-community-funding.md) || D12 | SPK packaging: noarch, ffmpeg7 SPK dependency, port 8715, `SERVICE_USER = auto`, minimal wizard | [ADR-0013](decisions/ADR-0013-spk-packaging.md) || D11 | Backend API built on the Python standard library (no web framework) | [ADR-0012](decisions/ADR-0012-backend-api-stdlib.md) |
| D05 | Repository name & license: PhotoSift (renamed from SynologyPhotosManager), MIT | [ADR-0005](decisions/ADR-0005-repository-and-license.md) |