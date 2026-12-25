# Synology Package Research

Research notes on how to build and publish a community Synology package (SPK), compiled 2026-12.
Sources: Synology Dev Center, SynoCommunity documentation (docs.synocommunity.com), SynoCommunity
spksrc repository.

## Two distribution routes

### Route A — Official Synology Dev Center

- Apply via Synology's developer program; receive the Dev SDK with build tools and documentation.
- Synology performs package verification; accepted packages appear in the official Package Center.
- Pros: official listing, huge exposure. Cons: application + verification process, slower
  iteration, less control.

### Route B — SynoCommunity (chosen primary route)

- SynoCommunity is the de-facto community package repository for DSM.
- Packages are built with **spksrc**, a cross-compilation framework, and distributed via the
  SynoCommunity package server; users add the SynoCommunity package source in Package Center.
- Contribution is PR-based against [SynoCommunity/spksrc](https://github.com/SynoCommunity/spksrc).
- Pros: active maintainers, established conventions, GitHub-Actions-based publishing, no Synology
  approval gate. Cons: must follow community conventions; review by maintainers.

**Decision:** Route B primary; the same SPK can also be installed manually (Route: "Package
Center → Manual install" with developer trust enabled) for personal/test use. See
[ADR-0001](decisions/ADR-0001-distribution-route.md).

## spksrc development environment

- Cross-compilation framework targeting many Synology CPU architectures from one codebase.
- Supported dev environments: **Docker** (recommended; Linux/macOS), **Debian 13 VM**, or **LXC**
  container. Windows is not supported natively (filesystem limitations) — use Docker Desktop/WSL2.
- Current framework baseline: DSM 7.x toolchains; DSM 7.2+ feature set documented.
- Key docs: <https://docs.synocommunity.com/developer-guide/>
  - Setup: Docker / VM / LXC
  - Basics: first package, package anatomy, build workflow
  - Packaging: Makefile variables, build rules, patches, PLIST, service scripts, wizards,
    help pages, resource files
  - Package types: Python, Go, Rust, **web applications**
  - Publishing: GitHub Actions, manual publishing, repository activation, update policy

## SPK anatomy (what a package must contain)

- **`INFO` file** — package metadata consumed by Package Center. Key fields:
  - `package` (internal name), `version`, `displayname`/`dname`, `description` (+ per-locale
    `description_enu`, `description_hun`, …), `maintainer`
  - `arch` — target architecture list (e.g. x86_64 families)
  - `firmware` — minimum DSM version
  - `deppkgs` — dependent packages that must be installed; `depsers` — services that must run
  - `icon` (256px PNG), `wizard` (install wizard UI), `startable`, reload-UI flags
- **PLIST files** — per-user/per-group file permission templates installed with the package.
- **Service scripts** — start/stop scripts following DSM service conventions (run as a dedicated
  user, PID handling, logging under `/var/log/packages/`).
- **Install wizard** — optional UI steps during installation (configuration prompts).
- **Package layout** — files installed under `@appstore/<package>/` (or `packages/`), mutable
  state under `@appdata/<package>/` (or `var/packages/<package>/`).

## Architecture considerations

- SPKs are **architecture-specific**: one build per target arch family.
- Primary target for this project: **x86_64** Synology models (DSM 7.x). The exact spksrc
  architecture name for a given NAS model must be verified against the
  [model ↔ architecture reference](https://docs.synocommunity.com/reference/model-architecture/)
  before writing the package Makefile. *(Open question — see docs/05.)*
- Python packages are built via spksrc's Python conventions (cross-compiled wheels); heavy native
  dependencies (FFmpeg) should be avoided in-process — prefer a static FFmpeg binary or a
  dependency on the community FFmpeg package. *(Open question — see docs/05.)*

## Trust & installation model

- Packages from unofficial sources require the user to enable **"trust level: Any publisher"**
  (or install manually and accept the developer prompt) in Package Center.
- SynoCommunity packages are signed/distributed through the community package server; users add
  the SynoCommunity source URL in Package Center → Package Source.
- Documentation must clearly explain this to end users (security implications, how to verify).

## Publishing workflow (SynoCommunity)

1. Fork `SynoCommunity/spksrc`, add the package directory (`spk/<package>/`) with Makefile,
   sources, patches, INFO/wizard assets.
2. Build locally in the Docker/VM environment; iterate.
3. Publish releases via GitHub Actions (community pattern: build SPKs on tag, attach to release).
4. Open a PR against spksrc; maintainers review against community conventions
   (naming, ports, permissions, update policy).
5. After merge, the package appears in the SynoCommunity repository for users.

## References

- Synology Dev Center: <https://www.synology.com/support/developer>
- SynoCommunity Developer Guide: <https://docs.synocommunity.com/developer-guide/>
- spksrc repository: <https://github.com/SynoCommunity/spksrc>
- Synology Package Center help (trust levels): Synology Knowledge Center
- Unofficial Synology Photos API docs: <https://github.com/zeichensatz/SynologyPhotosAPI>