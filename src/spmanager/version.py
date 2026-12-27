"""Package version and build metadata for the PhotoSift service.

``VERSION`` is the semantic version (kept in sync with ``spk/photosift/Makefile``).
``BUILD`` and ``BUILD_TIME`` are injected by ``tools/build_spk.py`` into a
``_build_meta`` module inside the packaged SPK; they fall back to safe defaults
when running from source (development), where no build metadata exists.
"""

from __future__ import annotations

VERSION = "0.1.0"

try:  # pragma: no cover - present only inside a built SPK
    from ._build_meta import BUILD, BUILD_TIME  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - development / source checkout
    BUILD = 0
    BUILD_TIME = ""

__all__ = ["VERSION", "BUILD", "BUILD_TIME"]
