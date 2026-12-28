"""Technical quality checks (docs/04-scoring-system.md, layer 1).

Checks operate on lightweight numeric summaries of media items so they can run
on the NAS without heavy native dependencies (ADR-0009). Pixel-level inputs
(luma statistics, Laplacian variance) are computed from a single small
grayscale frame extracted via FFmpeg; this module implements the pure-logic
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

#: Geometry of the grayscale frame used for pixel-level checks. One FFmpeg
#: pass produces this frame; its statistics feed black_frame, blur and
#: exposure, and (block-averaged to 9x8) the duplicate dHash. 480x360 keeps
#: the pure-Python Laplacian pass well under a second even on slow NAS CPUs.
PIXEL_FRAME_WIDTH = 480
PIXEL_FRAME_HEIGHT = 360

#: Laplacian-variance cutoff for the blur check. Calibrated for the 480x360
#: pixel frame (a common practice: resize before measuring); real per-item
#: values are stored in the check details so the threshold can be tuned from
#: observed data.
DEFAULT_BLUR_VARIANCE_THRESHOLD = 100.0


@dataclass(frozen=True)
class CheckConfig:
    """Tunable thresholds for the technical checks."""

    min_video_duration_seconds: float = DEFAULT_MIN_VIDEO_DURATION_SECONDS
    max_video_duration_seconds: float = DEFAULT_MAX_VIDEO_DURATION_SECONDS
    min_dimension_px: int = DEFAULT_MIN_DIMENSION_PX
    blur_variance_threshold: float = DEFAULT_BLUR_VARIANCE_THRESHOLD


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


def check_blur(
    laplacian_variance: float | None,
    threshold: float = DEFAULT_BLUR_VARIANCE_THRESHOLD,
) -> CheckResult:
    """Detect blurry images from the variance of the Laplacian.

    Higher variance = sharper. Below ``threshold`` the image is flagged; the
    score ramps smoothly towards 1 at 4x the threshold. ``None`` (frame not
    measurable) passes neutrally.
    """
    if laplacian_variance is None:
        return CheckResult("blur", passed=True, score=0.5, details={"reason": "not_measured"})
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


def check_exposure(y_min: float | None, y_max: float | None) -> CheckResult:
    """Detect severely under/over-exposed media from luma range (0-255).

    A usable image normally spans a wide luma range. Media whose maximum is
    very low is underexposed; media whose minimum is very high is blown out.
    ``None`` inputs pass neutrally.
    """
    if y_min is None or y_max is None:
        return CheckResult("exposure", passed=True, score=0.5, details={"reason": "not_measured"})
    span = y_max - y_min
    if y_max < 64.0:
        return CheckResult(
            "exposure",
            passed=False,
            score=0.0,
            details={"y_min": y_min, "y_max": y_max, "reason": "underexposed"},
        )
    if y_min > 220.0:
        return CheckResult(
            "exposure",
            passed=False,
            score=0.0,
            details={"y_min": y_min, "y_max": y_max, "reason": "overexposed"},
        )
    # Score ramps with the used luma span; plateau at 192 levels.
    score = min(1.0, span / 192.0)
    return CheckResult(
        "exposure", passed=True, score=score, details={"y_min": y_min, "y_max": y_max}
    )


def check_corruption(probe_ok: bool | None) -> CheckResult:
    """Flag files that FFmpeg/ffprobe cannot decode at all."""
    if probe_ok is None:
        return CheckResult("corruption", passed=True, score=0.5, details={"reason": "not_probed"})
    if not probe_ok:
        return CheckResult("corruption", passed=False, score=0.0, details={"reason": "undecodable"})
    return CheckResult("corruption", passed=True, score=1.0)


def run_technical_checks(
    media_type: MediaType,
    *,
    duration_seconds: float | None = None,
    width: int | None = None,
    height: int | None = None,
    luma_mean: float | None = None,
    luma_std: float | None = None,
    laplacian_variance: float | None = None,
    y_min: float | None = None,
    y_max: float | None = None,
    probe_ok: bool | None = None,
    config: CheckConfig = CheckConfig(),
) -> list[CheckResult]:
    """Run all applicable technical checks for one item."""
    results = [check_resolution(width, height, config), check_corruption(probe_ok)]
    if media_type is MediaType.VIDEO:
        results.append(check_video_duration(duration_seconds, config))
    results.append(check_black_frame(luma_mean, luma_std))
    results.append(check_blur(laplacian_variance, config.blur_variance_threshold))
    results.append(check_exposure(y_min, y_max))
    return results


def frame_luma_stats(gray: bytes) -> tuple[float, float, int, int]:
    """Compute ``(mean, std, min, max)`` of a raw 8-bit grayscale frame.

    These are the luma statistics consumed by :func:`check_black_frame`
    (mean + std) and :func:`check_exposure` (min + max). Raises ``ValueError``
    on an empty frame so callers cannot silently score garbage.
    """
    if not gray:
        raise ValueError("empty grayscale frame")
    count = len(gray)
    mean = sum(gray) / count
    variance = sum((value - mean) ** 2 for value in gray) / count
    return mean, math.sqrt(variance), min(gray), max(gray)


def laplacian_variance(gray: bytes, width: int, height: int) -> float:
    """Variance of the 3x3 Laplacian response — a sharpness (blur) metric.

    Applies the kernel ``[[0,1,0],[1,-4,1],[0,1,0]]`` to every interior pixel
    and returns the variance of the response: sharp images produce large
    values, blurry or smooth images near zero. Border pixels are skipped.
    Pure Python by design (ADR-0009: no native image libraries); the frame is
    small enough (see ``PIXEL_FRAME_WIDTH/HEIGHT``) to stay fast on NAS CPUs.
    """
    if width < 3 or height < 3:
        raise ValueError("frame too small for a Laplacian pass")
    expected = width * height
    if len(gray) < expected:
        raise ValueError(f"expected at least {expected} bytes, got {len(gray)}")
    total = 0.0
    total_sq = 0.0
    count = 0
    for y in range(1, height - 1):
        row = y * width
        for x in range(1, width - 1):
            i = row + x
            value = 4 * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - width] - gray[i + width]
            total += value
            total_sq += value * value
            count += 1
    mean = total / count
    return total_sq / count - mean * mean
