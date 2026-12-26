# ADR-0013: SPK packaging decisions (arch, FFmpeg, port, service user)

- **Status:** Accepted
- **Date:** 2026-12-26
- **Resolves:** Q01, Q02, Q10, Q13

## Context

Phase 4 packages PhotoSift as a Synology package (SPK) following the SynoCommunity
spksrc conventions ([ADR-0001](ADR-0001-distribution-route.md)). Four open questions
had to be settled before writing the package Makefile and service scripts.

## Decision

### Q01 — Architecture: `noarch`

The backend is pure Python (stdlib only, ADR-0009/ADR-0012) and the web UI is a static
build artifact. There are no compiled components, so the package is declared with
`override ARCH=noarch` — one SPK serves every DSM 7.x model regardless of CPU
architecture. This also future-proofs ARM support (Q18) at zero cost.

### Q02 — FFmpeg: depend on the community `ffmpeg7` SPK

FFmpeg is **not** bundled. The package declares `SPK_DEPENDS = "python314 ffmpeg7"` and
the service script puts `/var/packages/ffmpeg7/target/bin` on `PATH`. Rationale:

- Bundling a static FFmpeg build would drag LGPL/GPL licensing questions (Q20) into the
  MIT-licensed project and enlarge the SPK significantly.
- SynoCommunity already ships and maintains `ffmpeg7`; depending on it is the established
  community pattern (e.g. bazarr).
- Install-order coupling is handled by DSM's package dependency enforcement.

### Q10 — Port: 8715

`SERVICE_PORT = 8715` (also exposed as `ADMIN_PORT` for the DSM UI shortcut). The port is
in the 8000–9999 range, matches the development/E2E configuration, and avoids the ports
Synology reserves on DSM 7.x (5000/5001, 443, 80, 22, etc.). The web UI binds to
`0.0.0.0` inside the package so DSM's reverse proxy can front it later if desired.

### Q13 — Service user: `SERVICE_USER = auto`

DSM 7 convention: the package framework creates a dedicated `sc-photosift` user/group and
runs the service under it. The service only reads media via the DSM HTTP API (never the
filesystem) and writes state to `$SYNOPKG_PKGVAR`, so no shared-folder ACLs are needed.

### Additional decisions

- **Python runtime:** `PYTHON_PACKAGE = python314` with `spksrc.spk-meta.mk`; the service
  invokes `/var/packages/python314/target/bin/python3 -m spmanager`. No wheels are needed
  (pure stdlib), so `WHEELS` is intentionally unset.
- **Wizard:** minimal install/upgrade UI files that point users at the web UI — all real
  configuration (DSM connection, vision endpoint, scoring) happens there after install.
- **CLI entry point:** `spmanager/__main__.py` reads its configuration from environment
  variables (`SPMANAGER_DATA_DIR`, `SPMANAGER_HOST`, `SPMANAGER_PORT`, optional
  `SPMANAGER_DSM_*`), so the service script stays declarative and the CLI is testable.
- **Web UI artifact:** `web/dist` must be built before packaging; the Makefile's
  post-strip target installs it into `share/photosift/web`. Building Node assets inside
  the spksrc toolchain is out of scope for v1.

## Consequences

- One universal SPK; no per-arch builds, no cross-compiled dependencies.
- Users must have `python314` and `ffmpeg7` installed — DSM enforces this automatically.
- Port 8715 is fixed for v1; a future revision can make it configurable via the wizard.
- Real NAS install/upgrade/uninstall testing still requires the spksrc Docker dev
  environment and target hardware (Phase 5); Phase 4 validates package files statically.