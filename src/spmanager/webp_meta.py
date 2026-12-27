"""Preserve original photo metadata when converting images to WebP.

FFmpeg's ``libwebp`` encoder does not copy EXIF metadata, so a freshly
compressed WebP would carry "today" as its date and Synology Photos would push
it to the top of the timeline. These helpers extract the raw Exif/TIFF block
from the source image (JPEG APP1 or PNG eXIf) and inject it into the WebP's
RIFF container as an ``EXIF`` chunk, plus copy the source file's timestamps so
the compressed file keeps the original capture date.

All functions are pure / best-effort: callers must never let a metadata failure
break the compression itself.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

#: JPEG marker for an APP1 segment carrying Exif data.
_JPEG_APP1 = b"\xff\xe1"
#: Prefix that introduces the TIFF block inside a JPEG APP1 Exif segment.
_EXIF_PREFIX = b"Exif\0\0"
#: PNG chunk type holding raw Exif (TIFF) data.
_PNG_EXIF_CHUNK = b"eXIf"


def extract_jpeg_exif(data: bytes) -> bytes | None:
    """Return the raw TIFF block from a JPEG's APP1 Exif segment, or None."""
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    i = 2
    n = len(data)
    while i + 4 <= n:
        if data[i] != 0xFF:
            i += 1  # skip fill bytes between markers
            continue
        marker = data[i : i + 2]
        # Standalone markers carry no length field.
        if marker[1] == 0x01 or 0xD0 <= marker[1] <= 0xD9:
            i += 2
            continue
        seg_len = int.from_bytes(data[i + 2 : i + 4], "big")
        if seg_len < 2:
            break
        payload = data[i + 4 : i + 2 + seg_len]
        if marker == _JPEG_APP1 and payload.startswith(_EXIF_PREFIX):
            return payload[len(_EXIF_PREFIX) :]
        i += 2 + seg_len
    return None


def extract_png_exif(data: bytes) -> bytes | None:
    """Return the raw TIFF block from a PNG ``eXIf`` chunk, or None."""
    if len(data) < 8 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    i = 8
    n = len(data)
    while i + 8 <= n:
        length = int.from_bytes(data[i : i + 4], "big")
        ctype = data[i + 4 : i + 8]
        if length > n:
            break
        if ctype == _PNG_EXIF_CHUNK:
            return data[i + 8 : i + 8 + length]
        i += 12 + length  # length + type + data + crc
    return None


def extract_exif(path: Path) -> bytes | None:
    """Best-effort Exif/TIFF extraction from a JPEG or PNG file on disk."""
    ext = path.suffix.lower()
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if ext in (".jpg", ".jpeg"):
        return extract_jpeg_exif(data)
    if ext == ".png":
        return extract_png_exif(data)
    return None


def inject_webp_exif(webp: bytes, tiff: bytes) -> bytes | None:
    """Insert an ``EXIF`` chunk into a WebP RIFF container.

    Returns the rewritten bytes, or None when ``webp`` is not a valid RIFF/WEBP
    container. The chunk is placed after the first (image) chunk and the RIFF
    size field is updated accordingly.
    """
    if len(webp) < 12 or webp[:4] != b"RIFF" or webp[8:12] != b"WEBP":
        return None
    # Locate the end of the first chunk (VP8 / VP8L / VP8X) to insert after it.
    pos = 12
    if pos + 8 > len(webp):
        return None
    size = int.from_bytes(webp[pos + 4 : pos + 8], "little")
    first_chunk_end = pos + 8 + size + (size & 1)
    if first_chunk_end > len(webp):
        return None

    exif_chunk = b"EXIF" + len(tiff).to_bytes(4, "little") + tiff
    if len(tiff) % 2:
        exif_chunk += b"\0"  # RIFF chunks are padded to an even size

    body = webp[12:first_chunk_end] + exif_chunk + webp[first_chunk_end:]
    riff_size = (len(webp) - 8) + len(exif_chunk)
    return webp[:4] + riff_size.to_bytes(4, "little") + b"WEBP" + body


def inherit_metadata(src_path: Path, webp_path: Path) -> bool:
    """Copy Exif (when extractable) and timestamps from ``src_path`` to ``webp_path``.

    Best-effort: returns True when at least the timestamps were copied. Never
    raises — a metadata failure must not break compression.
    """
    try:
        tiff = extract_exif(src_path)
        if tiff:
            webp = webp_path.read_bytes()
            injected = inject_webp_exif(webp, tiff)
            if injected is not None:
                webp_path.write_bytes(injected)
    except OSError:
        pass
    try:
        st = src_path.stat()
        # Preserve the source's modification time — that is what drives timeline
        # ordering in Synology Photos. Access time is irrelevant (and unreliable
        # to copy, since reading the source bumps it), so stamp it as "now".
        os.utime(webp_path, (time.time(), st.st_mtime))
    except OSError:
        return False
    return True


__all__ = [
    "extract_jpeg_exif",
    "extract_png_exif",
    "extract_exif",
    "inject_webp_exif",
    "inherit_metadata",
]
