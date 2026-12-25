# ADR-0001: Distribution route — SynoCommunity spksrc

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The project must be published as an installable Synology package. Three routes exist: the
official Synology Dev Center program (application + verification), a self-hosted SPK with manual
installation, and the SynoCommunity community repository (PR-based, spksrc build framework).

## Decision

Primary distribution route: **SynoCommunity (spksrc) pull request**. The same SPK remains
installable manually ("Package Center → Manual install" with developer trust enabled) for
personal and testing use.

## Consequences

- We must follow SynoCommunity conventions (naming, ports, permissions, update policy) and pass
  maintainer review.
- Build tooling: spksrc cross-compilation framework in a Docker/VM/LXC environment.
- No Synology approval gate; faster iteration and a established user base via the community
  package source.
- Fallback preserved: manual SPK installation works regardless of PR outcome.