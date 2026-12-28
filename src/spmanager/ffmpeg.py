"""FFmpeg integration layer.

All parsing logic lives in pure functions so it is fully unit-testable with
recorded output; the subprocess call itself is a thin, injectable glue layer
(ADR-0009: FFmpeg is an external dependency, not a Python package).
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)

#: Tail of FFmpeg stderr kept in log messages (enough to diagnose a failure).
_STDERR_TAIL = 300


class CommandRunner(Protocol):
    """Runs commands; text mode for logs/JSON, binary mode for raw media."""

    def run(self, args: list[str]) -> tuple[int, str, str]: ...

    def run_bytes(self, args: list[str]) -> tuple[int, bytes, bytes]: ...


class SubprocessRunner:
    """Default runner using subprocess."""

    def run(self, args: list[str]) -> tuple[int, str, str]:
        completed = subprocess.run(  # noqa: S603 - args are built internally
            args, capture_output=True, text=True, timeout=300, check=False
        )
        return completed.returncode, completed.stdout, completed.stderr

    def run_bytes(self, args: list[str]) -> tuple[int, bytes, bytes]:
        completed = subprocess.run(  # noqa: S603 - args are built internally
            args, capture_output=True, timeout=300, check=False
        )
        return completed.returncode, completed.stdout, completed.stderr


@dataclass(frozen=True)
class MediaProbe:
    """Result of probing one media file with ffprobe."""

    ok: bool
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None


def parse_probe_output(returncode: int, stdout: str) -> MediaProbe:
    """Parse ``ffprobe -of json`` output. Unparseable/failed probes are corrupt."""
    if returncode != 0:
        return MediaProbe(ok=False)
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return MediaProbe(ok=False)
    streams = payload.get("streams") or []
    format_info = payload.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    duration: float | None = None
    for candidate in (format_info.get("duration"), *(s.get("duration") for s in streams)):
        try:
            duration = float(candidate)  # type: ignore[arg-type]
            break
        except (TypeError, ValueError):
            continue
    return MediaProbe(
        ok=True,
        duration_seconds=duration,
        width=video.get("width") if video else None,
        height=video.get("height") if video else None,
    )


def probe_media(path: str, runner: CommandRunner, ffprobe_bin: str = "ffprobe") -> MediaProbe:
    """Probe one file; never raises — failures map to ``MediaProbe(ok=False)``."""
    try:
        rc, stdout, stderr = runner.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                path,
            ]
        )
    except (OSError, subprocess.TimeoutExpired):
        logger.warning("ffprobe could not run for %s", path)
        return MediaProbe(ok=False)
    if rc != 0:
        # Log the reason: a failed probe marks the item corrupt and is otherwise
        # invisible in the service log.
        logger.warning(
            "ffprobe failed for %s (rc=%d): %s", path, rc, stderr.strip()[-_STDERR_TAIL:]
        )
    return parse_probe_output(rc, stdout)


# blackdetect log lines look like:
# [blackdetect @ 0x...] black_start:1.234 black_end:5.678 black_duration:3.444
_BLACKDETECT_RE = re.compile(r"black_start:(?P<start>[\d.]+)\s+black_end:(?P<end>[\d.]+)")


def parse_blackdetect(stderr: str) -> list[tuple[float, float]]:
    """Extract (start, end) black intervals from an ffmpeg blackdetect log."""
    return [
        (float(m.group("start")), float(m.group("end"))) for m in _BLACKDETECT_RE.finditer(stderr)
    ]


def detect_black_intervals(
    path: str, runner: CommandRunner, ffmpeg_bin: str = "ffmpeg"
) -> list[tuple[float, float]]:
    """Run ffmpeg blackdetect on a video; returns black intervals (seconds)."""
    try:
        _, _, stderr = runner.run(
            [
                ffmpeg_bin,
                "-i",
                path,
                "-vf",
                "blackdetect=d=0.1:pix_th=0.10",
                "-an",
                "-f",
                "null",
                "-",
            ]
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_blackdetect(stderr)


def extract_jpeg_frame(
    path: str, runner: CommandRunner, *, max_width: int = 768, ffmpeg_bin: str = "ffmpeg"
) -> bytes | None:
    """Extract one downscaled JPEG frame as bytes (for vision analysis).

    Returns ``None`` when extraction fails. Used by the semantic layer to send
    a single representative frame per item (video sampling strategy is Q06).
    """
    try:
        rc, data, stderr = runner.run_bytes(
            [
                ffmpeg_bin,
                "-i",
                path,
                "-vf",
                f"scale='min({max_width},iw)':-2",
                "-frames:v",
                "1",
                "-q:v",
                "4",
                # Force an 8-bit output format: the mjpeg encoder cannot take
                # 10-bit input (common for iPhone HEIC), and without this the
                # extraction fails with a pixel-format error.
                "-pix_fmt",
                "yuv420p",
                "-f",
                "image2",
                "-c:v",
                "mjpeg",
                "pipe:1",
            ]
        )
    except (OSError, subprocess.TimeoutExpired):
        logger.warning("frame extraction could not run for %s", path)
        return None
    if rc != 0 or not data:
        # Log the reason: silent failures here cascade into missing thumbnails,
        # skipped semantic analysis and "not performed" checks.
        logger.warning(
            "ffmpeg frame extraction failed for %s (rc=%d): %s",
            path,
            rc,
            stderr.decode("utf-8", "replace").strip()[-_STDERR_TAIL:],
        )
        return None
    return data


def extract_gray_bytes(
    path: str, runner: CommandRunner, *, width: int = 9, height: int = 8, ffmpeg_bin: str = "ffmpeg"
) -> bytes | None:
    """Extract one downscaled grayscale frame as raw bytes.

    Returns ``None`` when extraction fails or the decoder produced too little
    data. The default 9x8 geometry yields 72 bytes (dHash input); the scanner
    requests a larger frame for pixel-level checks (see
    ``checks.PIXEL_FRAME_WIDTH/HEIGHT``).
    """
    try:
        rc, data, stderr = runner.run_bytes(
            [
                ffmpeg_bin,
                "-i",
                path,
                "-vf",
                f"scale={width}:{height},format=gray",
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-",
            ]
        )
    except (OSError, subprocess.TimeoutExpired):
        logger.warning("gray frame extraction could not run for %s", path)
        return None
    if rc != 0:
        logger.warning(
            "ffmpeg gray frame extraction failed for %s (rc=%d): %s",
            path,
            rc,
            stderr.decode("utf-8", "replace").strip()[-_STDERR_TAIL:],
        )
        return None
    expected = width * height
    if len(data) < expected:
        logger.warning("gray frame extraction produced too little data for %s", path)
        return None
    return data[:expected]
