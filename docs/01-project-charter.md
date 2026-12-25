# Project Charter

## Problem statement

Synology Photos libraries grow organically: phone auto-uploads, burst shots, accidental pocket
videos, blurry or black frames, and duplicates accumulate over years. Synology Photos itself does
not tell you which items are low-value or safe to remove. Storage grows, but the library does not
get more useful.

Existing answers are all-or-nothing: either you do nothing, or you migrate your entire library to
a different platform (Immich, PhotoPrism, …). There is no lightweight add-on that **stays inside
Synology Photos** and answers the question: *which of my media is worth keeping?*

## Goal

Build a Synology NAS package that:

1. Scans photos and videos in selected Synology Photos shared spaces (full scan + incremental).
2. Assesses each item on two layers:
   - **Technical quality** (FFmpeg-based): black frames, blur, exposure, corruption, duration,
     near-duplicates.
   - **Semantic quality** (AI vision): content relevance and subject quality via an
     OpenAI-compatible vision API.
3. Produces a transparent, configurable **score** and category per item.
4. Presents results in a **web UI** for browsing, filtering, and human review.
5. Packages as a proper Synology package (SPK), published through the SynoCommunity route.

## Non-goals

- **Not** a replacement for Synology Photos (no timeline app, no backup client, no mobile app).
- **Not** an automatic cleanup tool — the package never deletes, moves, or renames user media.
- **Not** a general-purpose AI agent platform.
- **Not** tied to any specific AI vendor, model, or cloud service.
- **Not** a multi-user SaaS — it targets home/prosumer NAS deployments.

## Target users

- Synology NAS owners with Synology Photos libraries that have grown large and messy.
- Users who want AI-assisted library hygiene **without** migrating to another platform.
- Users who prefer local-first processing (LAN inference, no mandatory cloud).

## Guiding principles

1. **Local-first & privacy-preserving.** All state lives on the NAS. Media leaves the NAS only to
   a user-configured vision endpoint; the documented default is a LAN-only server.
2. **Human-in-the-loop.** Every destructive outcome is a *suggestion* executed by a human outside
   the package. The package is read-only with respect to user media.
3. **Generic by configuration.** No hardcoded hostnames, paths, ports, or model names. Everything
   environment-specific is configuration with sane defaults.
4. **Transparent scoring.** Scores are explainable: every contributing check and its weight is
   visible and configurable. No black-box verdicts.
5. **Good Synology citizenship.** Follow SynoCommunity packaging conventions, respect DSM
   conventions for services, ports, users, and storage layout.
6. **Incremental by design.** A first full scan must be tolerable; subsequent runs must be cheap
   (change detection, caching, resumable jobs).

## Scope (v1)

- Single NAS, single Synology Photos instance.
- Selected shared spaces (e.g. `photo`) as scan roots.
- Photos (common formats incl. HEIC) and videos (common containers).
- Technical checks + AI semantic checks + scoring + web UI + SPK packaging.

## Out of scope (v1, candidates for later)

- Writing tags/albums back into Synology Photos.
- Multi-user permission models beyond basic DSM integration.
- Automatic re-compression or deduplication actions.
- Mobile UI.

## Success criteria

- A user can point the package at a shared space and, after the first scan, get a ranked list of
  `discard-candidate` items with per-item explanations.
- Incremental scans pick up new uploads without re-analyzing the whole library.
- The package installs, upgrades, and uninstalls cleanly as an SPK.
- The whole pipeline works with a local vision server; no internet dependency at runtime.