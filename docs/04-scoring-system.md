# Scoring System (Draft)

> Status: draft for discussion. Thresholds and weights are placeholders pending calibration
> (see [05-open-questions.md](05-open-questions.md)).

## Design goals

- **Explainable**: every score decomposes into named checks with visible contributions.
- **Configurable**: weights, thresholds, and enabled checks are user-tunable.
- **Layered**: cheap technical checks run first; expensive AI checks only where they add value.
- **Conservative**: the system flags candidates for review; it never asserts "delete this".

## Layer 1 — Technical checks (FFmpeg / image metrics, run on NAS)

| Check | Method (indicative) | Flags |
|---|---|---|
| Black / very dark frame | Mean & percentile luminance histogram | near-black images, dark video segments |
| Blur | Variance of Laplacian (or equivalent focus measure) | out-of-focus / motion-blurred items |
| Exposure | Histogram clipping analysis | over/underexposed items |
| Low resolution / upscaling | Pixel dimensions vs. file size heuristics | tiny or suspiciously inflated files |
| Corruption | Decode errors, truncated containers | unreadable/partial files |
| Very short video | Duration threshold (configurable, e.g. < 3 s) | accidental pocket videos |
| Static video | Frame-difference sampling | near-static "videos" |
| Near-duplicate | Perceptual hash (pHash/dHash) clustering | burst shots, repeated uploads |
| Screenshot / document detection | Aspect ratio + edge/color statistics (optional, cheap) | non-photographic captures |

Each check emits: `pass | warn | fail` + a normalized sub-score in `[0, 1]` + a human-readable
explanation string.

## Layer 2 — Semantic checks (AI vision, remote endpoint)

Sent as downscaled image(s) / sampled video frames to the configured OpenAI-compatible vision
endpoint; responses requested as structured JSON.

| Check | Question asked of the model | Flags |
|---|---|---|
| Content relevance | Is there a clear, meaningful subject? | empty scenes, accidental shots |
| Subject quality | Is the main subject recognizable and in focus? | poor-quality captures |
| Scene classification | Indoor/outdoor, event type, people/pets/food/etc. | categorization metadata |
| Text/screenshot detection | Is this a screenshot or text-dominated image? | non-photo captures |
| Duplicate semantics | Same scene/moment as another item? (batch context) | burst redundancy |
| Value hint | Overall "worth keeping?" signal (0–10) | ranking input |

## Aggregation

```
score = 100 × Σ (w_i × sub_score_i) / Σ w_i
```

- Weights per check are configurable; defaults favor technical failures (a black frame is
  disqualifying regardless of semantics).
- Hard rules can override the weighted score (e.g. `fail` on corruption or black frame caps the
  category at `discard-candidate`).

## Categories

| Category | Meaning | Default rule (illustrative) |
|---|---|---|
| `keep` | Healthy, relevant media | score ≥ 70, no hard failures |
| `review` | Ambiguous — human should look | 40 ≤ score < 70, or conflicting signals |
| `discard-candidate` | Likely low-value | score < 40, or hard failure (black/blur/corrupt/too short) |

Categories are **suggestions only**. The UI supports marking items as reviewed/ignored; exports
(CSV) feed the user's own cleanup workflow outside the package.

## Calibration

- Thresholds must be calibrated on real libraries: run scans, sample items per score band,
  adjust weights/thresholds until precision on `discard-candidate` is acceptable to the user.
- A calibration helper (sampled review queue) is a candidate feature.
- Per-library calibration profiles are stored in settings; defaults ship generic.

## Cost control

- Technical checks are cheap and always run.
- Semantic checks are the expensive layer: batched, concurrency-limited, resumable; skipped
  entirely if no vision endpoint is configured (technical-only mode).
- Results are cached per item content hash — re-scans never re-analyze unchanged media.