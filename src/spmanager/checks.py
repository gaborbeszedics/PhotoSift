"""Technical quality checks (docs/04-scoring-system.md, layer 1).

Checks operate on lightweight numeric summaries of media items so they can run
on the NAS without heavy native dependencies (ADR-0009). Pixel-level analysis
is delegated to FFmpeg in later steps; this module implements the pure-logic
core that is fully unit-testable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .models import CheckResult, MediaType

# --- defaults (conservative v1 values, see Q07) ---------------------------

DEFAULT_MIN_VIDEO_DURATION_SECONDS = 5.0
DEFAULT_MAX_VIDEO_DURATION_SECONDS = 3 * 3600.0
DEFAULT_MIN_DIMENSION_PX = 64


@dataclass(frozen=True)
class CheckConfig:
    """Tunable thresholds for the technical checks."""

    min_video_duration_seconds: float = DEFAULT_MIN_VIDEO_DURATION_SECONDS
    max_video_duration_seconds: float = DEFAULT_MAX_VIDEO_DURATION_SECONDS
    min_dimension_px: int = DEFAULT_MIN_DIMENSION_PX


def check_video_duration(
    duration_seconds: float | None, config: CheckConfig = CheckConfig()
) -> CheckResult:
    """Flag very short (accidental) or implausibly long videos.

    Videos with unknown duration are passed through with a neutral score so
    they are not silently discarded.
    """
    if duration_seconds is None:
        return CheckResult(
            "video_duration", passed=True, score=0.5, details={"reason": "unknown_duration"}
        )
    if duration_seconds < config.min_video_duration_seconds:
        return CheckResult(
            "video_duration",
            passed=False,
            score=0.0,
            details={"duration_seconds": duration_seconds, "reason": "too_short"},
        )
    if duration_seconds > config.max_video_duration_seconds:
        return CheckResult(
            "video_duration",
            passed=False,
            score=0.25,
            details={"duration_seconds": duration_seconds, "reason": "suspiciously_long"},
        )
    # Longer videos score higher up to a plateau at 60 s.
    score = min(1.0, duration_seconds / 60.0)
    return CheckResult(
        "video_duration", passed=True, score=score, details={"duration_seconds": duration_seconds}
    )


def check_resolution(
    width: int | None, height: int | None, config: CheckConfig = CheckConfig()
) -> CheckResult:
    """Flag degenerate resolutions (tiny thumbnails saved as originals, etc.)."""
    if width is None or height is None:
        return CheckResult(
            "resolution", passed=True, score=0.5, details={"reason": "unknown_resolution"}
        )
    min_side = min(width, height)
    if min_side < config.min_dimension_px:
        return CheckResult(
            "resolution",
            passed=False,
            score=0.0,
            details={"width": width, "height": height, "reason": "too_small"},
        )
    # Scale confidence with the smaller side; plateau at 1080 px.
    score = min(1.0, min_side / 1080.0)
    return CheckResult(
        "resolution", passed=True, score=score, details={"width": width, "height": height}
    )


def check_black_frame(luma_mean: float | None, luma_std: float | None) -> CheckResult:
    """Detect near-black frames from FFmpeg signalstats output.

    A frame is considered black when its mean luma is very low AND its
    standard deviation is very low (uniform darkness). Inputs come from the
    FFmpeg layer; ``None`` means "not measured" and passes neutrally.
    """
    if luma_mean is None or luma_std is None:
        return CheckResult(
            "black_frame", passed=True, score=0.5, details={"reason": "not_measured"}
        )
    is_black = luma_mean < 16.0 and luma_std < 4.0
    if is_black:
        return CheckResult(
            "black_frame",
            passed=False,
            score=0.0,
            details={"luma_mean": luma_mean, "luma_std": luma_std},
        )
    return CheckResult(
        "black_frame",
        passed=True,
        score=1.0,
        details={"luma_mean": luma_mean, "luma_std": luma_std},
    )


def check_blur(laplacian_variance: float | None) -> CheckResult:
    """Detect blurry images from the variance of the Laplacian.

    Higher variance = sharper. Threshold is configurable by the caller via
    the returned score curve; below ``BLUR_VARIANCE_THRESHOLD`` the image is
    flagged. ``None`` passes neutrally.
    """
    if laplacian_variance is None:
        return CheckResult("blur", passed=True, score=0.5, details={"reason": "not_measured"})
    threshold = 100.0
    if laplacian_variance < threshold:
        # Score ramps from 0 at variance 0 to 1 at 4x the threshold.
        score = min(1.0, laplacian_variance / (threshold * 4))
        return CheckResult(
            "blur",
            passed=False,
            score=score,
            details={"laplacian_variance": laplacian_variance},
        )
    score = min(1.0, 0.5 + math.log1p(laplacian_variance / threshold) / 2.0)
    return CheckResult(
        "blur", passed=True, score=score, details={"laplacian_variance": laplacian_variance}
    )


def run_technical_checks(
    media_type: MediaType,
    *,
    duration_seconds: float | None = None,
    width: int | None = None,
    height: int | None = None,
    luma_mean: float | None = None,
    luma_std: float | None = None,
    laplacian_variance: float | None = None,
    config: CheckConfig = CheckConfig(),
) -> list[CheckResult]:
    """Run all applicable technical checks for one item."""
    results = [check_resolution(width, height, config)]
    if media_type is MediaType.VIDEO:
        results.append(check_video_duration(duration_seconds, config))
    results.append(check_black_frame(luma_mean, luma_std))
    results.append(check_blur(laplacian_variance))
    return results
