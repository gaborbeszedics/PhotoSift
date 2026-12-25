# ADR-0002: AI inference on an external LAN vision server

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

Semantic quality analysis requires a vision model. Typical Synology NAS models (including
mainstream x86_64 units) have no GPU and limited CPU/RAM — running a capable vision model on the
NAS is not realistic. The alternative is delegating inference to a separate machine on the local
network.

## Decision

Heavy AI inference runs on an **external server on the local network**, exposed as an
**OpenAI-compatible vision API** (chat/completions with image inputs). The NAS package is only
the orchestrator: it extracts frames/thumbnails, calls the endpoint, and stores structured
results.

## Consequences

- The package stays lightweight and installable on modest NAS hardware.
- Model choice is fully decoupled from the package — any OpenAI-compatible vision server works
  (local GPU stack or, if the user explicitly chooses, a cloud provider).
- Dependency: semantic checks require the endpoint to be reachable. Mitigation: technical-only
  scoring mode works without it; semantic results are queued and retried.
- Privacy: media frames leave the NAS only to the user-configured endpoint; documentation
  recommends LAN-only deployment. No telemetry, no mandatory cloud.