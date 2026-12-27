"""Unit tests for WebP/Exif metadata preservation (pure functions + helpers)."""

from __future__ import annotations

import os
from pathlib import Path

from spmanager.webp_meta import (
    extract_exif,
    extract_jpeg_exif,
    extract_png_exif,
    inherit_metadata,
    inject_webp_exif,
)

TIFF = b"II*\x00" + bytes(range(24))


def make_jpeg(tiff: bytes | None) -> bytes:
    """Build a minimal JPEG; include an APP1 Exif segment when ``tiff`` given."""
    body = b"\xff\xd8"
    if tiff is not None:
        payload = b"Exif\0\0" + tiff
        body += b"\xff\xe1" + (len(payload) + 2).to_bytes(2, "big") + payload
    return body + b"\xff\xd9"


def make_png(tiff: bytes | None) -> bytes:
    def chunk(ctype: bytes, data: bytes) -> bytes:
        return len(data).to_bytes(4, "big") + ctype + data + b"\x00\x00\x00\x00"

    body = b"\x89PNG\r\n\x1a\n"
    if tiff is not None:
        body += chunk(b"eXIf", tiff)
    return body + chunk(b"IEND", b"")


def make_webp() -> bytes:
    vp8 = b"\x9d\x01\x2a" + b"\x00" * 10
    chunk = b"VP8 " + len(vp8).to_bytes(4, "little") + vp8
    if len(vp8) % 2:
        chunk += b"\0"
    body = b"WEBP" + chunk
    return b"RIFF" + len(body).to_bytes(4, "little") + body


class TestExtractJpegExif:
    def test_roundtrip(self):
        assert extract_jpeg_exif(make_jpeg(TIFF)) == TIFF

    def test_none_when_no_app1(self):
        assert extract_jpeg_exif(make_jpeg(None)) is None

    def test_none_for_non_jpeg(self):
        assert extract_jpeg_exif(b"\x00\x01\x02\x03") is None


class TestExtractPngExif:
    def test_roundtrip(self):
        assert extract_png_exif(make_png(TIFF)) == TIFF

    def test_none_when_no_exif_chunk(self):
        assert extract_png_exif(make_png(None)) is None

    def test_none_for_non_png(self):
        assert extract_png_exif(b"\x00\x01\x02\x03") is None


class TestExtractExif:
    def test_dispatches_by_extension(self, tmp_path: Path):
        jpg = tmp_path / "a.jpg"
        jpg.write_bytes(make_jpeg(TIFF))
        assert extract_exif(jpg) == TIFF
        png = tmp_path / "b.png"
        png.write_bytes(make_png(TIFF))
        assert extract_exif(png) == TIFF

    def test_unsupported_extension_returns_none(self, tmp_path: Path):
        gif = tmp_path / "a.gif"
        gif.write_bytes(b"GIF89a")
        assert extract_exif(gif) is None


class TestInjectWebpExif:
    def test_inserts_chunk_and_updates_riff_size(self):
        webp = make_webp()
        injected = inject_webp_exif(webp, TIFF)
        assert injected is not None
        assert injected[:4] == b"RIFF" and injected[8:12] == b"WEBP"
        assert b"EXIF" in injected
        # RIFF size field must equal total file size minus 8.
        riff_size = int.from_bytes(injected[4:8], "little")
        assert riff_size == len(injected) - 8
        # The original image chunk survives.
        assert b"VP8 " in injected

    def test_odd_tiff_is_padded(self):
        odd = b"II*\x00" + b"\x01" * 9  # odd length
        injected = inject_webp_exif(make_webp(), odd)
        assert injected is not None
        riff_size = int.from_bytes(injected[4:8], "little")
        assert riff_size == len(injected) - 8

    def test_invalid_container_returns_none(self):
        assert inject_webp_exif(b"not a webp at all", TIFF) is None


class TestInheritMetadata:
    def test_copies_mtime_and_injects_exif(self, tmp_path: Path):
        src = tmp_path / "orig.jpg"
        src.write_bytes(make_jpeg(TIFF))
        old = 1_600_000_000
        os.utime(src, (old, old))

        webp = tmp_path / "orig.webp"
        webp.write_bytes(make_webp())

        assert inherit_metadata(src, webp) is True

        # The modification time (timeline driver) must match the source; access
        # time is intentionally stamped "now" and is not asserted.
        st = webp.stat()
        assert int(st.st_mtime) == old
        data = webp.read_bytes()
        assert b"EXIF" in data

    def test_still_copies_mtime_without_exif(self, tmp_path: Path):
        src = tmp_path / "orig.gif"  # unsupported for Exif extraction
        src.write_bytes(b"GIF89a")
        old = 1_500_000_000
        os.utime(src, (old, old))

        webp = tmp_path / "out.webp"
        webp.write_bytes(make_webp())

        assert inherit_metadata(src, webp) is True
        assert int(webp.stat().st_mtime) == old
