"""Demo backend server for Playwright end-to-end tests.

Seeds a small, generic demo library into a temporary SQLite database and
serves the API on localhost. Used by ``web/playwright.config.ts`` via
``web/e2e/start-backend.mjs``; never part of a production install.

Environment:
    SPMANAGER_PORT  port to listen on (default 8715)
"""

# ruff: noqa: E402  (imports follow the sys.path fallback below)

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

# Make the package importable when running from a source checkout without an
# editable install (CI installs the package, so this is only a fallback).
_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from spmanager.api.app import App
from spmanager.api.auth import AuthStore
from spmanager.api.server import AppServer
from spmanager.api.settings import SettingsStore
from spmanager.models import MediaType
from spmanager.scanner import ScanReport
from spmanager.storage import ScanStore


class EmptySource:
    """Scanner source with no media; scans complete immediately."""

    def list_items(self):
        return []

    def scan(self, progress=None, on_event=None, *, force_full=False):
        return ScanReport()


def seed(store: ScanStore) -> None:
    """Insert a fixed demo library covering every category and hard rule."""
    now = datetime.now(UTC)
    demo = [
        ("sunset-beach", MediaType.PHOTO, 4_200_000, 0.92, "keep", None),
        ("family-dinner", MediaType.PHOTO, 3_100_000, 0.85, "keep", None),
        ("blurry-test", MediaType.PHOTO, 2_400_000, 0.31, "review", None),
        ("black-frame", MediaType.PHOTO, 1_800_000, 0.0, "discard-candidate", "black_frame"),
        (
            "accidental-clip",
            MediaType.VIDEO,
            15_000_000,
            0.12,
            "discard-candidate",
            "too_short_video",
        ),
        ("screenshot-doc", MediaType.PHOTO, 900_000, 0.45, "review", None),
    ]
    # A realistic score breakdown for the item opened in the E2E detail test,
    # so the "What it means" column has rows to render.
    demo_details = {
        "sunset-beach": {
            "black_frame": 0.200,
            "blur": 0.138,
            "corruption": 0.200,
            "exposure": 0.075,
            "resolution": 0.150,
        },
    }
    for item_id, media_type, size, score, category, hard_rule in demo:
        ext = "jpg" if media_type is MediaType.PHOTO else "mp4"
        store.upsert_item(
            item_id,
            f"/photos/demo/{item_id}.{ext}",
            media_type,
            size,
            now,
            width=4000,
            height=3000,
            duration_seconds=8.0 if media_type is MediaType.VIDEO else None,
        )
        store.save_item_score(
            item_id, score, category, hard_rule, json.dumps(demo_details.get(item_id, {}))
        )
        store.save_check_result(item_id, "resolution", True, 1.0)
        store.save_check_result(item_id, "blur", score > 0.5, score)
    store.save_semantic_cache(
        "sunset-beach",
        '{"quality_score": 0.9, "relevance_score": 0.95, '
        '"description": "A sunset over the beach with warm colors.", '
        '"tags": ["sunset", "beach", "nature"], "issues": []}',
    )
    # A duplicate pair so the Duplicates tab has something to compare.
    for item_id in ("burst-01", "burst-02"):
        store.upsert_item(
            item_id,
            f"/photos/demo/{item_id}.jpg",
            MediaType.PHOTO,
            3_500_000,
            now,
            width=4000,
            height=3000,
        )
        store.save_item_score(item_id, 0.7, "review", None, "{}")
    store.replace_duplicate_groups([("burst-01", ["burst-01", "burst-02"])])


def main() -> None:
    port = int(os.environ.get("SPMANAGER_PORT", "8715"))
    data_dir = Path(tempfile.mkdtemp(prefix="spm-e2e-"))
    scan_store = ScanStore(data_dir / "scan.db")
    seed(scan_store)
    app = App(
        scan_store=scan_store,
        auth_store=AuthStore(data_dir / "auth.db"),
        settings_store=SettingsStore(data_dir / "settings.db"),
        scanner_factory=lambda: EmptySource(),
    )
    server = AppServer(app, host="127.0.0.1", port=port)
    print(f"demo API listening on http://127.0.0.1:{server.port}", flush=True)
    server.start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
