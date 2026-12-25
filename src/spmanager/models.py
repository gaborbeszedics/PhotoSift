"""Core domain models shared across the analysis pipeline."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime


class MediaType(enum.Enum):
    """Kind of media item discovered in a shared folder."""

    PHOTO = "photo"
    VIDEO = "video"


@dataclass(frozen=True)
class MediaItem:
    """A single photo or video discovered by a :class:`MediaSource`.

    This is the normalized representation handed to the analysis pipeline;
    concrete sources (DSM API, filesystem, ...) map their native metadata
    onto this structure.
    """

    item_id: str
    path: str
    media_type: MediaType
    size_bytes: int
    modified_at: datetime
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None


@dataclass(frozen=True)
class Fingerprint:
    """Cheap identity used for incremental change detection (ADR-0008)."""

    path: str
    size_bytes: int
    modified_at: datetime

    def as_tuple(self) -> tuple[str, int, float]:
        return (self.path, self.size_bytes, self.modified_at.timestamp())


@dataclass
class CheckResult:
    """Outcome of a single technical check for one media item."""

    check_name: str
    passed: bool
    score: float
    details: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 0.0 <= self.score <= 1.0:
            raise ValueError(f"score must be within [0, 1], got {self.score}")
