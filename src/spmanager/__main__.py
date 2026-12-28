"""Service entry point: ``python -m spmanager`` (ADR-0013).

Wires the stores, scanner factory, and HTTP server from environment variables
so the SPK service script stays declarative and this module is testable.

Environment:
    SPMANAGER_DATA_DIR   directory for SQLite state files (required)
    SPMANAGER_HOST       bind address (default 0.0.0.0 on NAS, 127.0.0.1 locally)
    SPMANAGER_PORT       listen port (default 8715; 0 picks a free port)
    SPMANAGER_WEB_DIR    built web UI directory (optional; when set, the
                         server serves it for non-/api paths with SPA fallback)
    SPMANAGER_DSM_HOST   DSM host for the Photos API (optional; enables scanning)
    SPMANAGER_DSM_ACCOUNT / SPMANAGER_DSM_PASSWORD
    SPMANAGER_DSM_FOLDER_ID   Synology Photos album/folder id
    SPMANAGER_DSM_HTTPS  "0" to use plain HTTP (default: HTTPS)

The ``dsm`` settings section saved via the web UI takes precedence over these
environment variables, so the connection can be reconfigured without a restart.
"""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .api.app import App
from .api.auth import AuthStore
from .api.server import AppServer
from .api.settings import SettingsStore, parse_bool
from .checks import CheckConfig
from .dsm.client import DsmClient, DsmCredentials
from .dsm.photos import SynologyPhotosSource
from .ffmpeg import SubprocessRunner
from .local_source import LocalFolderSource
from .scanner import IncrementalScanner, ScanReport
from .scoring import ScoringConfig
from .storage import ScanStore
from .vision.analysis import VisionAnalyzer
from .vision.client import VisionClient, VisionConfig
from .vision.prompts import LANGUAGE_NAMES

logger = logging.getLogger(__name__)

DEFAULT_PORT = 8715


class EmptySource:
    """Placeholder source used until the DSM connection is configured.

    Scans complete immediately with an empty report so the service starts
    cleanly before first-run setup in the web UI.
    """

    def list_items(self) -> list[Any]:
        return []

    def scan(
        self,
        progress: Callable[..., Any] | None = None,
        on_event: Callable[..., Any] | None = None,
        *,
        force_full: bool = False,
    ) -> ScanReport:
        # Signature must match the Scannable protocol used by ScanService —
        # a missing parameter here crashes every scan before first-run setup.
        return ScanReport()


@dataclass(frozen=True)
class RuntimeConfig:
    """Resolved service configuration (from environment or explicit mapping)."""

    data_dir: Path
    host: str
    port: int
    web_dir: Path | None = None
    log_file: Path | None = None
    dsm_host: str | None = None
    dsm_account: str | None = None
    dsm_password: str | None = None
    dsm_folder_id: str | None = None
    dsm_https: bool = True


def _env_str(env: Mapping[str, str], key: str) -> str | None:
    value = env.get(key)
    if value is None or not value.strip():
        return None
    return value.strip()


def load_config(env: Mapping[str, str] | None = None) -> RuntimeConfig:
    """Build :class:`RuntimeConfig` from an environment mapping.

    Raises ``ValueError`` when the data directory is missing — the service
    must never guess where to write state.
    """
    source: Mapping[str, str] = env if env is not None else os.environ
    data_dir_raw = _env_str(source, "SPMANAGER_DATA_DIR")
    if data_dir_raw is None:
        raise ValueError("SPMANAGER_DATA_DIR is required")

    host = _env_str(source, "SPMANAGER_HOST") or "0.0.0.0"
    port_raw = _env_str(source, "SPMANAGER_PORT") or str(DEFAULT_PORT)
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ValueError(f"SPMANAGER_PORT must be an integer: {port_raw!r}") from exc
    if not 0 <= port <= 65535:
        raise ValueError(f"SPMANAGER_PORT out of range: {port}")

    dsm_host = _env_str(source, "SPMANAGER_DSM_HOST")
    dsm_account = _env_str(source, "SPMANAGER_DSM_ACCOUNT")
    dsm_password = _env_str(source, "SPMANAGER_DSM_PASSWORD")
    dsm_folder_id = _env_str(source, "SPMANAGER_DSM_FOLDER_ID")
    dsm_https_raw = (_env_str(source, "SPMANAGER_DSM_HTTPS") or "1").lower()
    dsm_https = dsm_https_raw not in ("0", "false", "no")

    web_dir_raw = _env_str(source, "SPMANAGER_WEB_DIR")
    log_file_raw = _env_str(source, "SPMANAGER_LOG_FILE")

    return RuntimeConfig(
        data_dir=Path(data_dir_raw),
        host=host,
        port=port,
        web_dir=Path(web_dir_raw) if web_dir_raw is not None else None,
        log_file=Path(log_file_raw) if log_file_raw is not None else None,
        dsm_host=dsm_host,
        dsm_account=dsm_account,
        dsm_password=dsm_password,
        dsm_folder_id=dsm_folder_id,
        dsm_https=dsm_https,
    )


def _dsm_configured(config: RuntimeConfig) -> bool:
    required = (
        config.dsm_host,
        config.dsm_account,
        config.dsm_password,
        config.dsm_folder_id,
    )
    return all(value is not None for value in required)


def _resolve_dsm_settings(
    config: RuntimeConfig, settings_store: SettingsStore
) -> tuple[str, str, str, str, bool, int | None] | None:
    """Resolve the DSM connection: web-UI settings win over environment.

    Returns ``(host, account, password, folder_id, use_https, port)`` or
    ``None`` when no complete connection is configured anywhere.
    """
    stored = settings_store.get("dsm")
    if isinstance(stored, dict):
        host = stored.get("host")
        account = stored.get("account")
        folder_id = stored.get("folder_id")
        if (
            isinstance(host, str)
            and host.strip()
            and isinstance(account, str)
            and account.strip()
            and isinstance(folder_id, str)
            and folder_id.strip()
        ):
            password = stored.get("password")
            # parse_bool keeps a string "false" from becoming True (bool() would).
            use_https = parse_bool(stored.get("https", True))
            port_raw = stored.get("port")
            port: int | None = None
            if isinstance(port_raw, str) and port_raw.strip().isdigit():
                candidate = int(port_raw.strip())
                if 1 <= candidate <= 65535:
                    port = candidate
            elif isinstance(port_raw, int) and not isinstance(port_raw, bool) and port_raw > 0:
                port = port_raw if port_raw <= 65535 else None
            return (
                host.strip(),
                account.strip(),
                password if isinstance(password, str) else "",
                folder_id.strip(),
                use_https,
                port,
            )
    if _dsm_configured(config):
        return (
            str(config.dsm_host),
            str(config.dsm_account),
            str(config.dsm_password or ""),
            str(config.dsm_folder_id),
            config.dsm_https,
            None,
        )
    return None


def _local_folder_setting(settings_store: SettingsStore) -> str | None:
    """Return the local folder path when ``dsm.source_type`` is ``local``.

    Local mode scans a mounted directory (e.g. an SMB mount of the Synology
    ``photo`` share) and needs no DSM API credentials at all.
    """
    stored = settings_store.get("dsm")
    if not isinstance(stored, dict):
        return None
    if stored.get("source_type") != "local":
        return None
    folder = stored.get("folder_id")
    if isinstance(folder, str) and folder.strip():
        return folder.strip()
    return None


def _resolve_response_language(vision: dict[str, Any], settings_store: SettingsStore) -> str | None:
    """Resolve the language code for vision free-text fields (description, tags).

    ``vision["response_language"]`` may be ``"auto"`` (follow the interface
    locale last reported by the web UI via ``POST /api/scan?lang=…``) or a fixed
    code such as ``"en"``/``"hu"``. Returns a supported language code, or None to
    let the model fall back to its default (English).
    """
    preference = str(vision.get("response_language", "auto")).strip().lower()
    if preference in LANGUAGE_NAMES:
        return preference
    locale = settings_store.get("ui_locale")
    if isinstance(locale, str) and locale.strip().lower() in LANGUAGE_NAMES:
        return locale.strip().lower()
    return None


def _build_scanner_factory(
    config: RuntimeConfig, scan_store: ScanStore, settings_store: SettingsStore
) -> Callable[[], Any]:
    """Return a scanner factory; falls back to :class:`EmptySource` pre-config."""

    def factory() -> Any:
        local_folder = _local_folder_setting(settings_store)
        if local_folder is not None:
            logger.info("Scanning local folder %s (no DSM API)", local_folder)
            source: Any = LocalFolderSource(local_folder)
        else:
            dsm = _resolve_dsm_settings(config, settings_store)
            if dsm is None:
                logger.info("DSM connection not configured; scans are no-ops until setup")
                return EmptySource()

            host, account, password, folder_id, use_https, port = dsm
            credentials = DsmCredentials(
                host=host,
                account=account,
                password=password,
                use_https=use_https,
                port=port,
            )
            client = DsmClient(credentials)
            source = SynologyPhotosSource(client, folder_id)

        analyzer: VisionAnalyzer | None = None
        vision = settings_store.get("vision")
        if isinstance(vision, dict) and vision.get("base_url"):
            vision_config = VisionConfig(
                base_url=str(vision["base_url"]),
                api_key=vision.get("api_key") or None,
                model=str(vision.get("model", "local-vision-model")),
            )
            analyzer = VisionAnalyzer(
                VisionClient(config=vision_config),
                response_language=_resolve_response_language(vision, settings_store),
            )

        scoring_config: ScoringConfig | None = None
        check_config = CheckConfig()
        scoring = settings_store.get("scoring")
        if isinstance(scoring, dict):
            scoring_config = ScoringConfig(
                semantic_weight=float(scoring.get("semantic_weight", 0.30)),
                keep_threshold=float(scoring.get("keep_threshold", 0.65)),
                review_threshold=float(scoring.get("review_threshold", 0.40)),
            )
            # Blur sharpness threshold (Laplacian variance) is resolution-
            # dependent; expose it so users can tune it from observed values.
            raw_blur = scoring.get("blur_variance_threshold")
            if (
                isinstance(raw_blur, (int, float))
                and not isinstance(raw_blur, bool)
                and raw_blur > 0
            ):
                check_config = CheckConfig(blur_variance_threshold=float(raw_blur))

        workers = _scan_workers_setting(settings_store)
        logger.info("Scan analysis workers: %d", workers)
        return IncrementalScanner(
            source,
            scan_store,
            config=check_config,
            probe_runner=SubprocessRunner(),
            analyzer=analyzer,
            scoring_config=scoring_config,
            max_workers=workers,
        )

    return factory


def _scan_workers_setting(settings_store: SettingsStore) -> int:
    """Resolve the analysis worker count from settings (default 4).

    Reads ``scoring.scan_workers`` when present and valid; falls back to 4.
    Analysis is I/O-bound (ffprobe/ffmpeg subprocesses, vision HTTP calls),
    so a small pool gives a large speedup without stressing the NAS.
    """
    stored = settings_store.get("scoring")
    if isinstance(stored, dict):
        raw = stored.get("scan_workers")
        if isinstance(raw, int) and 1 <= raw <= 32:
            return raw
    return 4


def build_app(config: RuntimeConfig) -> tuple[App, list[Any]]:
    """Create the :class:`App` plus closable stores (for clean shutdown)."""
    config.data_dir.mkdir(parents=True, exist_ok=True)
    scan_store = ScanStore(config.data_dir / "scan.db")
    auth_store = AuthStore(config.data_dir / "auth.db")
    settings_store = SettingsStore(config.data_dir / "settings.db")
    app = App(
        scan_store=scan_store,
        auth_store=auth_store,
        settings_store=settings_store,
        scanner_factory=_build_scanner_factory(config, scan_store, settings_store),
        log_file=config.log_file,
        thumbnail_runner=SubprocessRunner(),
    )
    return app, [scan_store, auth_store, settings_store]


def main(argv: list[str] | None = None) -> int:
    """Run the service until SIGINT/SIGTERM; returns a process exit code."""
    del argv  # reserved for future subcommands
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        config = load_config()
    except ValueError as exc:
        print(f"photosift: {exc}", file=sys.stderr)
        return 2

    app, stores = build_app(config)
    server = AppServer(app, host=config.host, port=config.port, web_dir=config.web_dir)
    logger.info("PhotoSift listening on %s:%d", config.host, server.port)

    stopping = {"flag": False}

    def _shutdown(signum: int, _frame: Any) -> None:  # noqa: ARG001
        logger.info("received signal %d; shutting down", signum)
        stopping["flag"] = True

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    server.start()
    try:
        while not stopping["flag"]:
            time.sleep(0.5)
    finally:
        server.stop()
        for store in stores:
            store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
