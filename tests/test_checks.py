"""Tests for the technical quality checks."""

from __future__ import annotations

import pytest

from spmanager.checks import (
    CheckConfig,
    check_black_frame,
    check_blur,
    check_corruption,
    check_exposure,
    check_resolution,
    check_video_duration,
    frame_luma_stats,
    laplacian_variance,
    run_technical_checks,
)
from spmanager.models import MediaType


class TestVideoDuration:
    def test_none_passes_neutrally(self):
        r = check_video_duration(None)
        assert r.passed is True
        assert r.score == 0.5
        assert r.details["reason"] == "unknown_duration"

    @pytest.mark.parametrize("duration", [0.1, 1.0, 4.9])
    def test_too_short_fails(self, duration):
        r = check_video_duration(duration)
        assert r.passed is False
        assert r.score == 0.0
        assert r.details["reason"] == "too_short"

    def test_suspiciously_long_fails(self):
        r = check_video_duration(4 * 3600)
        assert r.passed is False
        assert r.score == 0.25
        assert r.details["reason"] == "suspiciously_long"

    @pytest.mark.parametrize("duration,expected_min", [(5.0, 0.0), (30.0, 0.4), (60.0, 1.0)])
    def test_normal_scores_ramp(self, duration, expected_min):
        r = check_video_duration(duration)
        assert r.passed is True
        assert r.score >= expected_min - 1e-9

    def test_custom_threshold(self):
        cfg = CheckConfig(min_video_duration_seconds=30.0)
        assert check_video_duration(10.0, cfg).passed is False
        assert check_video_duration(45.0, cfg).passed is True


class TestResolution:
    def test_none_passes_neutrally(self):
        r = check_resolution(None, None)
        assert r.passed is True and r.score == 0.5

    @pytest.mark.parametrize("w,h", [(10, 10), (63, 5000), (5000, 20)])
    def test_too_small_fails(self, w, h):
        r = check_resolution(w, h)
        assert r.passed is False
        assert r.score == 0.0

    def test_full_hd_passes_with_high_score(self):
        r = check_resolution(1920, 1080)
        assert r.passed is True
        assert r.score == pytest.approx(1.0)

    def test_score_scales_with_smaller_side(self):
        small = check_resolution(540, 960)
        large = check_resolution(1080, 1920)
        assert small.score < large.score


class TestBlackFrame:
    def test_none_passes_neutrally(self):
        r = check_black_frame(None, None)
        assert r.passed is True and r.score == 0.5

    def test_uniform_darkness_is_black(self):
        r = check_black_frame(luma_mean=8.0, luma_std=1.0)
        assert r.passed is False
        assert r.score == 0.0

    def test_dark_but_varied_passes(self):
        # Low mean but high std => real content in shadow, not a black frame.
        r = check_black_frame(luma_mean=8.0, luma_std=30.0)
        assert r.passed is True

    def test_bright_frame_passes(self):
        r = check_black_frame(luma_mean=128.0, luma_std=60.0)
        assert r.passed is True and r.score == 1.0


class TestBlur:
    def test_none_passes_neutrally(self):
        r = check_blur(None)
        assert r.passed is True and r.score == 0.5

    @pytest.mark.parametrize("variance", [0.0, 10.0, 99.0])
    def test_low_variance_fails(self, variance):
        r = check_blur(variance)
        assert r.passed is False
        assert 0.0 <= r.score < 1.0

    def test_sharp_passes_with_high_score(self):
        r = check_blur(5000.0)
        assert r.passed is True
        assert r.score > 0.9

    def test_score_monotonic_in_variance(self):
        scores = [check_blur(v).score for v in (1, 50, 100, 500, 5000)]
        assert scores == sorted(scores)


class TestExposure:
    def test_none_passes_neutrally(self):
        r = check_exposure(None, None)
        assert r.passed is True and r.score == 0.5

    def test_underexposed_fails(self):
        r = check_exposure(y_min=0.0, y_max=40.0)
        assert r.passed is False
        assert r.details["reason"] == "underexposed"

    def test_overexposed_fails(self):
        r = check_exposure(y_min=235.0, y_max=255.0)
        assert r.passed is False
        assert r.details["reason"] == "overexposed"

    def test_normal_passes_with_span_score(self):
        r = check_exposure(y_min=10.0, y_max=240.0)
        assert r.passed is True
        assert r.score == pytest.approx(1.0)

    def test_narrow_span_scores_lower(self):
        wide = check_exposure(10.0, 240.0)
        narrow = check_exposure(100.0, 150.0)
        assert narrow.score < wide.score


class TestCorruption:
    def test_none_passes_neutrally(self):
        r = check_corruption(None)
        assert r.passed is True and r.score == 0.5

    def test_undecodable_fails(self):
        r = check_corruption(False)
        assert r.passed is False and r.score == 0.0

    def test_decodable_passes(self):
        r = check_corruption(True)
        assert r.passed is True and r.score == 1.0


class TestRunTechnicalChecks:
    def test_photo_skips_duration_check(self):
        names = {r.check_name for r in run_technical_checks(MediaType.PHOTO)}
        assert "video_duration" not in names
        assert {"resolution", "black_frame", "blur", "exposure", "corruption"} <= names

    def test_video_includes_duration_check(self):
        results = run_technical_checks(MediaType.VIDEO, duration_seconds=2.0)
        names = {r.check_name for r in results}
        assert "video_duration" in names
        duration_result = next(r for r in results if r.check_name == "video_duration")
        assert duration_result.passed is False

    def test_all_results_have_valid_scores(self):
        results = run_technical_checks(
            MediaType.VIDEO, duration_seconds=30.0, width=1920, height=1080
        )
        for r in results:
            assert 0.0 <= r.score <= 1.0

    def test_blur_threshold_comes_from_config(self):
        # Variance 150 passes the default threshold (100) but fails a strict one.
        default = run_technical_checks(MediaType.PHOTO, laplacian_variance=150.0)
        strict = run_technical_checks(
            MediaType.PHOTO,
            laplacian_variance=150.0,
            config=CheckConfig(blur_variance_threshold=200.0),
        )
        default_blur = next(r for r in default if r.check_name == "blur")
        strict_blur = next(r for r in strict if r.check_name == "blur")
        assert default_blur.passed is True
        assert strict_blur.passed is False


class TestFrameLumaStats:
    def test_uniform_frame(self):
        mean, std, y_min, y_max = frame_luma_stats(bytes([120]) * 16)
        assert mean == pytest.approx(120.0)
        assert std == pytest.approx(0.0)
        assert (y_min, y_max) == (120, 120)

    def test_two_level_frame(self):
        # Half black, half white: mean 127.5, std ~127.5, full range.
        mean, std, y_min, y_max = frame_luma_stats(bytes([0] * 8 + [255] * 8))
        assert mean == pytest.approx(127.5)
        assert std == pytest.approx(127.5)
        assert (y_min, y_max) == (0, 255)

    def test_empty_frame_raises(self):
        with pytest.raises(ValueError):
            frame_luma_stats(b"")


class TestLaplacianVariance:
    @staticmethod
    def _checkerboard(width: int, height: int) -> bytes:
        return bytes(255 if (x + y) % 2 == 0 else 0 for y in range(height) for x in range(width))

    @staticmethod
    def _smooth_gradient(width: int, height: int) -> bytes:
        # Vertical ramp with unit steps: the Laplacian response is exactly 0.
        return bytes(y for y in range(height) for x in range(width))

    def test_sharp_frame_has_high_variance(self):
        sharp = laplacian_variance(self._checkerboard(32, 32), 32, 32)
        assert sharp > 1000.0

    def test_blurry_frame_has_low_variance(self):
        blurry = laplacian_variance(self._smooth_gradient(32, 32), 32, 32)
        assert blurry < 1.0

    def test_sharp_scores_above_blurry(self):
        sharp = laplacian_variance(self._checkerboard(32, 32), 32, 32)
        blurry = laplacian_variance(self._smooth_gradient(32, 32), 32, 32)
        assert sharp > blurry

    def test_uniform_frame_has_zero_variance(self):
        assert laplacian_variance(bytes([77]) * 25, 5, 5) == pytest.approx(0.0)

    def test_too_small_frame_raises(self):
        with pytest.raises(ValueError):
            laplacian_variance(bytes(9), 2, 2)

    def test_short_data_raises(self):
        with pytest.raises(ValueError):
            laplacian_variance(bytes(10), 5, 5)
