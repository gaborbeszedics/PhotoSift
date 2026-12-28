"""Near-duplicate detection via difference hashing (Q16).

Pure-Python dHash over a 9x8 grayscale frame extracted by FFmpeg — no native
image libraries required (ADR-0009). Clustering is O(n^2) over hashes which
is acceptable for MVP library sizes; an index-based approach can replace it
later if benchmarks demand (tracked in Q16).
"""

from __future__ import annotations

from dataclasses import dataclass


def dhash_from_gray(gray: bytes, *, width: int = 9, height: int = 8) -> int:
    """Compute a 64-bit difference hash from raw grayscale bytes.

    Compares each pixel with its right neighbour; bit is set when the left
    pixel is brighter. Requires ``width * height`` bytes of input.
    """
    expected = width * height
    if len(gray) < expected:
        raise ValueError(f"expected at least {expected} bytes, got {len(gray)}")
    bits = 0
    for row in range(height):
        row_offset = row * width
        for col in range(width - 1):
            left = gray[row_offset + col]
            right = gray[row_offset + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def gray_block_average(gray: bytes, src_width: int, src_height: int) -> bytes:
    """Downscale a raw grayscale frame to the 9x8 dHash grid by block averaging.

    Lets one larger FFmpeg frame (see ``checks.PIXEL_FRAME_WIDTH/HEIGHT``)
    serve both the pixel-level checks and the duplicate hash without a second
    decode pass. Block boundaries use integer division, so edge blocks may
    absorb a remainder column/row; the result is exactly 72 bytes.
    """
    dst_width, dst_height = 9, 8
    expected = src_width * src_height
    if len(gray) < expected:
        raise ValueError(f"expected at least {expected} bytes, got {len(gray)}")
    out = bytearray(dst_width * dst_height)
    for dy in range(dst_height):
        y0 = dy * src_height // dst_height
        y1 = (dy + 1) * src_height // dst_height
        for dx in range(dst_width):
            x0 = dx * src_width // dst_width
            x1 = (dx + 1) * src_width // dst_width
            total = 0
            count = 0
            for y in range(y0, y1):
                row = y * src_width
                block = gray[row + x0 : row + x1]
                total += sum(block)
                count += len(block)
            out[dy * dst_width + dx] = total // count if count else 0
    return bytes(out)


def to_signed64(value: int) -> int:
    """Reinterpret an unsigned 64-bit hash as a signed integer.

    SQLite INTEGER is signed 64-bit, so hashes with the top bit set (>= 2**63)
    must be converted before storage.
    """
    if value >= 1 << 63:
        return value - (1 << 64)
    return value


def from_signed64(value: int) -> int:
    """Inverse of :func:`to_signed64` — restore the unsigned hash."""
    return value & ((1 << 64) - 1)


def hamming_distance(a: int, b: int) -> int:
    """Number of differing bits between two hashes."""
    return bin(a ^ b).count("1")


@dataclass(frozen=True)
class DuplicateGroup:
    """A cluster of near-identical items (first item is the group anchor)."""

    anchor_id: str
    member_ids: tuple[str, ...]


def cluster_duplicates(hashes: dict[str, int], *, threshold: int = 5) -> list[DuplicateGroup]:
    """Group item ids whose hashes are within ``threshold`` bits of each other.

    Uses single-linkage clustering: items chain together when each is close
    to some member of the group. Deterministic by insertion order.
    """
    ids = list(hashes)
    parent = {item_id: item_id for item_id in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    items = list(hashes.items())
    for i, (id_a, hash_a) in enumerate(items):
        for id_b, hash_b in items[i + 1 :]:
            if hamming_distance(hash_a, hash_b) <= threshold:
                union(id_a, id_b)

    groups: dict[str, list[str]] = {}
    for item_id in ids:
        groups.setdefault(find(item_id), []).append(item_id)

    return [
        DuplicateGroup(anchor_id=members[0], member_ids=tuple(members))
        for members in groups.values()
        if len(members) > 1
    ]
