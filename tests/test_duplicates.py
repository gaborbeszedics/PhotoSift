"""Tests for dHash computation and duplicate clustering."""

from __future__ import annotations

import pytest

from spmanager.duplicates import (
    cluster_duplicates,
    dhash_from_gray,
    from_signed64,
    gray_block_average,
    hamming_distance,
    to_signed64,
)


def gradient_frame(step: int = 1) -> bytes:
    """Deterministic 9x8 grayscale frame with horizontal gradient."""
    return bytes((row * 9 + col) * step % 256 for row in range(8) for col in range(9))


class TestSigned64Conversion:
    def test_small_value_unchanged(self):
        assert to_signed64(12345) == 12345

    def test_top_bit_becomes_negative(self):
        assert to_signed64(1 << 63) == -(1 << 63)

    def test_max_value_roundtrip(self):
        big = (1 << 64) - 1
        assert from_signed64(to_signed64(big)) == big

    def test_all_values_roundtrip(self):
        for value in (0, 1, 1 << 62, (1 << 63) - 1, 1 << 63, (1 << 64) - 1):
            assert from_signed64(to_signed64(value)) == value

    def test_signed_stays_in_sqlite_range(self):
        signed = to_signed64((1 << 64) - 1)
        assert -(1 << 63) <= signed <= (1 << 63) - 1


class TestGrayBlockAverage:
    def test_uniform_frame_stays_uniform(self):
        out = gray_block_average(bytes([200]) * (480 * 360), 480, 360)
        assert len(out) == 72
        assert set(out) == {200}

    def test_output_is_exactly_72_bytes(self):
        out = gray_block_average(bytes(range(256)) * 675, 480, 360)
        assert len(out) == 72

    def test_decreasing_ramp_yields_descending_blocks(self):
        # One full ramp across the width: every block average is lower than
        # the previous one, so dHash bits are all set.
        width, height = 480, 360
        gray = bytes(255 - (x * 255) // (width - 1) for y in range(height) for x in range(width))
        out = gray_block_average(gray, width, height)
        assert dhash_from_gray(out) == (1 << 64) - 1

    def test_short_input_raises(self):
        with pytest.raises(ValueError):
            gray_block_average(bytes(10), 480, 360)


class TestDhash:
    def test_output_is_64_bits(self):
        h = dhash_from_gray(gradient_frame())
        assert 0 <= h < (1 << 64)

    def test_identical_input_same_hash(self):
        frame = gradient_frame()
        assert dhash_from_gray(frame) == dhash_from_gray(frame)

    def test_uniform_frame_hashes_to_zero(self):
        # No pixel is brighter than its right neighbour => all bits 0.
        assert dhash_from_gray(bytes(72)) == 0

    def test_decreasing_gradient_sets_all_bits(self):
        # Left pixel brighter than right neighbour everywhere => all bits 1.
        frame = bytes(range(71, -1, -1))
        assert dhash_from_gray(frame) == (1 << 64) - 1

    def test_increasing_gradient_clears_all_bits(self):
        frame = bytes(range(72))
        assert dhash_from_gray(frame) == 0

    def test_short_input_raises(self):
        with pytest.raises(ValueError, match="expected at least"):
            dhash_from_gray(bytes(10))

    def test_extra_bytes_ignored(self):
        frame = gradient_frame()
        assert dhash_from_gray(frame + b"\x00" * 50) == dhash_from_gray(frame)


class TestHamming:
    def test_identical(self):
        assert hamming_distance(0xDEADBEEF, 0xDEADBEEF) == 0

    def test_single_bit(self):
        assert hamming_distance(0b1000, 0b0000) == 1

    def test_all_bits(self):
        assert hamming_distance(0x00, 0xFF) == 8


class TestClusterDuplicates:
    def test_no_duplicates(self):
        hashes = {"a": 0x0000, "b": 0xFFFF, "c": 0x0F0F}
        assert cluster_duplicates(hashes, threshold=1) == []

    def test_exact_duplicates_group(self):
        hashes = {"a": 0x1234, "b": 0x1234, "c": 0xABCD}
        groups = cluster_duplicates(hashes, threshold=0)
        assert len(groups) == 1
        assert set(groups[0].member_ids) == {"a", "b"}
        assert groups[0].anchor_id == "a"

    def test_near_duplicates_within_threshold(self):
        hashes = {"a": 0b0000, "b": 0b0001, "c": 0b1111}
        groups = cluster_duplicates(hashes, threshold=1)
        assert len(groups) == 1
        assert set(groups[0].member_ids) == {"a", "b"}

    def test_single_linkage_chaining(self):
        # a~b (1 bit), b~c (1 bit) but a~c (2 bits): all chain at threshold 1.
        hashes = {"a": 0b00, "b": 0b01, "c": 0b11}
        groups = cluster_duplicates(hashes, threshold=1)
        assert len(groups) == 1
        assert set(groups[0].member_ids) == {"a", "b", "c"}

    def test_empty_input(self):
        assert cluster_duplicates({}, threshold=5) == []

    def test_realistic_hashes_from_frames(self):
        base = gradient_frame()
        noisy = bytearray(base)
        noisy[40] = (noisy[40] + 1) % 256  # tiny perturbation
        hashes = {"a": dhash_from_gray(base), "b": dhash_from_gray(bytes(noisy))}
        groups = cluster_duplicates(hashes, threshold=5)
        assert len(groups) == 1
