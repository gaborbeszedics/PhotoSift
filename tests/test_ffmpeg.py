"""Tests for the FFmpeg layer: parsers with recorded output, fake runners."""

from __future__ import annotations

import json
import subprocess

from spmanager.ffmpeg import (
    MediaProbe,
    SubprocessRunner,
    detect_black_intervals,
    extract_gray_bytes,
    extract_jpeg_frame,
    parse_blackdetect,
    parse_probe_output,
    probe_media,
)


class FakeRunner:
    def __init__(
        self, text_result=(0, "", ""), bytes_result=(0, b"", b""), raises: Exception | None = None
    ) -> None:
        self._text = text_result
        self._bytes = bytes_result
        self._raises = raises
        self.text_calls: list[list[str]] = []
        self.bytes_calls: list[list[str]] = []

    def run(self, args):
        self.text_calls.append(args)
        if self._raises:
            raise self._raises
        return self._text

    def run_bytes(self, args):
        self.bytes_calls.append(args)
        if self._raises:
            raise self._raises
        return self._bytes


def probe_json(duration="12.5", width=1920, height=1080) -> str:
    return json.dumps(
        {
            "streams": [
                {"codec_type": "video", "width": width, "height": height, "duration": duration},
                {"codec_type": "audio"},
            ],
            "format": {"duration": duration},
        }
    )


class TestParseProbeOutput:
    def test_valid_probe(self):
        probe = parse_probe_output(0, probe_json())
        assert probe == MediaProbe(ok=True, duration_seconds=12.5, width=1920, height=1080)

    def test_nonzero_exit_is_corrupt(self):
        assert parse_probe_output(1, "").ok is False

    def test_invalid_json_is_corrupt(self):
        assert parse_probe_output(0, "not json").ok is False

    def test_missing_duration_is_none(self):
        payload = json.dumps(
            {"streams": [{"codec_type": "video", "width": 10, "height": 10}], "format": {}}
        )
        probe = parse_probe_output(0, payload)
        assert probe.ok is True and probe.duration_seconds is None

    def test_audio_only_file(self):
        payload = json.dumps({"streams": [{"codec_type": "audio"}], "format": {"duration": "3.0"}})
        probe = parse_probe_output(0, payload)
        assert probe.width is None and probe.height is None


class TestProbeMedia:
    def test_success(self):
        runner = FakeRunner(text_result=(0, probe_json(), ""))
        probe = probe_media("/p/a.mp4", runner)
        assert probe.ok is True
        assert runner.text_calls[0][0] == "ffprobe"

    def test_os_error_maps_to_corrupt(self):
        runner = FakeRunner(raises=OSError("missing binary"))
        assert probe_media("/p/a.mp4", runner).ok is False

    def test_timeout_maps_to_corrupt(self):
        runner = FakeRunner(raises=subprocess.TimeoutExpired(cmd="ffprobe", timeout=1))
        assert probe_media("/p/a.mp4", runner).ok is False


class TestParseBlackdetect:
    SAMPLE = (
        "[blackdetect @ 0x55f1] black_start:0.500 black_end:3.250 "
        "black_duration:2.750\n"
        "frame=100 fps=100 q=-0.0 size=N/A time=00:00:05.00 bitrate=N/A\n"
        "[blackdetect @ 0x55f1] black_start:4.000 black_end:4.800 "
        "black_duration:0.800\n"
    )

    def test_extracts_intervals(self):
        assert parse_blackdetect(self.SAMPLE) == [(0.5, 3.25), (4.0, 4.8)]

    def test_no_matches(self):
        assert parse_blackdetect("nothing here") == []


class TestDetectBlackIntervals:
    def test_parses_stderr(self):
        runner = FakeRunner(text_result=(0, "", TestParseBlackdetect.SAMPLE))
        intervals = detect_black_intervals("/p/a.mp4", runner)
        assert intervals == [(0.5, 3.25), (4.0, 4.8)]
        assert "-vf" in runner.text_calls[0]

    def test_failure_returns_empty(self):
        runner = FakeRunner(raises=OSError("no ffmpeg"))
        assert detect_black_intervals("/p/a.mp4", runner) == []


class TestExtractGrayBytes:
    def test_returns_expected_length(self):
        runner = FakeRunner(bytes_result=(0, bytes(range(72)), b""))
        data = extract_gray_bytes("/p/a.jpg", runner)
        assert data is not None and len(data) == 72

    def test_truncates_to_geometry(self):
        runner = FakeRunner(bytes_result=(0, bytes(100), b""))
        data = extract_gray_bytes("/p/a.jpg", runner)
        assert data is not None and len(data) == 72

    def test_short_output_is_none(self):
        runner = FakeRunner(bytes_result=(0, bytes(10), b""))
        assert extract_gray_bytes("/p/a.jpg", runner) is None

    def test_nonzero_exit_is_none(self):
        runner = FakeRunner(bytes_result=(1, b"", b"error"))
        assert extract_gray_bytes("/p/a.jpg", runner) is None

    def test_os_error_is_none(self):
        runner = FakeRunner(raises=OSError("nope"))
        assert extract_gray_bytes("/p/a.jpg", runner) is None


class TestExtractJpegFrame:
    def test_success_returns_bytes_and_forces_8bit_output(self):
        runner = FakeRunner(bytes_result=(0, b"\xff\xd8jpegdata", b""))
        data = extract_jpeg_frame("/p/a.heic", runner)
        assert data == b"\xff\xd8jpegdata"
        args = runner.bytes_calls[0]
        # 10-bit HEIC input breaks the mjpeg encoder; force an 8-bit format.
        assert "-pix_fmt" in args and "yuv420p" in args

    def test_nonzero_exit_returns_none_and_logs_stderr(self, caplog):
        runner = FakeRunner(bytes_result=(1, b"", b"Decoder (codec hevc) not found"))
        with caplog.at_level("WARNING", logger="spmanager.ffmpeg"):
            assert extract_jpeg_frame("/p/a.heic", runner) is None
        # The failure reason must reach the service log, not vanish silently.
        assert "hevc" in caplog.text

    def test_empty_output_returns_none(self):
        runner = FakeRunner(bytes_result=(0, b"", b""))
        assert extract_jpeg_frame("/p/a.heic", runner) is None


def test_subprocess_runner_constructible():
    # Smoke test only: real invocation is covered by integration on a NAS.
    runner = SubprocessRunner()
    assert hasattr(runner, "run") and hasattr(runner, "run_bytes")
