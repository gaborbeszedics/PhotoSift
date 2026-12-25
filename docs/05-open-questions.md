# Open Questions Register

All questions that must be resolved before or during implementation. Status: `open` /
`investigating` / `decided` / `deferred`. Decided items link to an ADR in [decisions/](decisions/).

| ID | Question | Area | Status | Notes |
|---|---|---|---|---|
| Q01 | Exact spksrc architecture name(s) for target x86_64 DSM 7.x NAS models | Packaging | open | Verify against docs.synocommunity.com model↔architecture reference before writing the package Makefile |
| Q02 | FFmpeg strategy: bundle static build vs. depend on community FFmpeg package | Packaging | open | Bundling = self-contained but larger SPK; dependency = cleaner but install-order coupling |
| Q03 | Python version & wheel strategy for cross-compiled backend | Packaging | open | spksrc Python package conventions; avoid heavy native deps in-process |
| Q04 | Which vision model(s) to document/recommend for the inference endpoint | AI | open | Must be OpenAI-compatible vision; local-first recommendation; model-agnostic adapter |
| Q05 | Auth & network model between NAS package and vision endpoint | AI / Security | open | API key in package config; LAN-only recommendation; TLS considerations |
| Q06 | Video frame sampling strategy (count, placement, resolution) | AI | open | Balance payload size vs. semantic accuracy; configurable |
| Q07 | Default scoring thresholds & weights; calibration methodology | Scoring | open | Draft in docs/04; needs real-library calibration |
| Q08 | Synology Photos API endpoints to use (list/thumbnail/metadata); API vs. filesystem traversal split | Integration | open | Reference: zeichensatz/SynologyPhotosAPI; verify against current DSM |
| Q09 | Tag/album write-back into Synology Photos — ever? | Integration | deferred | Explicitly out of v1 scope; opt-in future extension |
| Q10 | Web UI port allocation & DSM reverse-proxy integration | Packaging / UI | open | Must avoid Synology-used ports (see SynoCommunity port reference) |
| Q11 | Authentication for the web UI (DSM account? local users? token?) | Security | open | Options: DSM SSO integration vs. simple local auth |
| Q12 | Incremental detection mechanism: Synology API events vs. polling (mtime/size/hash) | Integration | open | Polling is simplest and robust; events nicer if API supports them |
| Q13 | Service user & permission model (which DSM user/group, shared space ACLs) | Packaging | open | Follow SynoCommunity permission conventions |
| Q14 | UI language support: English-only vs. i18n (incl. Hungarian) | UI | open | Charter says docs English; UI i18n decision pending |
| Q15 | HEIC/large-file handling strategy on NAS (decode cost, thumbnail reuse) | Technical | open | Reuse Synology Photos thumbnails where possible |
| Q16 | Duplicate clustering scale: pHash index size & performance for 100k+ items | Technical | open | Needs benchmark on realistic library sizes |
| Q17 | Release/versioning policy aligned with SynoCommunity update policy | Packaging | open | See docs.synocommunity.com publishing/update-policy |
| Q18 | ARM model support (later phase?) | Packaging | deferred | v1 targets x86_64 only |
| Q19 | Export format for discard candidates (CSV columns, album links) | UI | open | Feeds user's manual cleanup workflow |
| Q20 | License compatibility of all bundled third-party components | Legal | open | MIT project; FFmpeg licensing (LGPL/GPL build flags) must be checked |

## Decided (see ADRs)

| ID | Decision | ADR |
|---|---|---|
| D01 | Distribution route: SynoCommunity spksrc PR (primary) | [ADR-0001](decisions/ADR-0001-distribution-route.md) |
| D02 | AI inference location: external LAN vision server (OpenAI-compatible) | [ADR-0002](decisions/ADR-0002-ai-inference-location.md) |
| D03 | Tech stack: Python backend + React/Vite/TS/MUI web UI | [ADR-0003](decisions/ADR-0003-tech-stack.md) |
| D04 | Documentation language: English | [ADR-0004](decisions/ADR-0004-documentation-language.md) |
| D05 | Testing policy: tests mandatory with every implementation step; Playwright for web UI E2E | [ADR-0006](decisions/ADR-0006-testing-policy.md) |
| D05 | Repository name & license: SynologyPhotosManager, MIT | [ADR-0005](decisions/ADR-0005-repository-and-license.md) |