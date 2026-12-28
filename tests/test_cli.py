"""Tests for the service entry point (``python -m spmanager``, ADR-0013)."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import pytest

from spmanager.__main__ import (
    DEFAULT_PORT,
    EmptySource,
    RuntimeConfig,
    build_app,
    load_config,
)
from spmanager.api.app import App
from spmanager.api.settings import SettingsStore
from spmanager.scanner import IncrementalScanner
from spmanager.storage import ScanStore

BASE_ENV = {"SPMANAGER_DATA_DIR": "/tmp/photosift-test"}


def test_load_config_defaults() -> None:
    config = load_config(BASE_ENV)
    assert config.data_dir == Path("/tmp/photosift-test")
    assert config.host == "0.0.0.0"
    assert config.port == DEFAULT_PORT
    assert config.web_dir is None
    assert config.dsm_host is None
    assert config.dsm_https is True


def test_load_config_web_dir() -> None:
    env = {**BASE_ENV, "SPMANAGER_WEB_DIR": "/var/packages/photosift/target/share/photosift/web"}
    config = load_config(env)
    assert config.web_dir == Path("/var/packages/photosift/target/share/photosift/web")


def test_load_config_log_file() -> None:
    env = {**BASE_ENV, "SPMANAGER_LOG_FILE": "/var/packages/photosift/var/photosift.log"}
    config = load_config(env)
    assert config.log_file == Path("/var/packages/photosift/var/photosift.log")


def test_load_config_full() -> None:
    env = {
        **BASE_ENV,
        "SPMANAGER_HOST": "127.0.0.1",
        "SPMANAGER_PORT": "9000",
        "SPMANAGER_DSM_HOST": "nas.local",
        "SPMANAGER_DSM_ACCOUNT": "svc",
        "SPMANAGER_DSM_PASSWORD": "secret",
        "SPMANAGER_DSM_FOLDER_ID": "album-1",
        "SPMANAGER_DSM_HTTPS": "0",
    }
    config = load_config(env)
    assert config.host == "127.0.0.1"
    assert config.port == 9000
    assert config.dsm_host == "nas.local"
    assert config.dsm_folder_id == "album-1"
    assert config.dsm_https is False


def test_load_config_requires_data_dir() -> None:
    with pytest.raises(ValueError, match="SPMANAGER_DATA_DIR"):
        load_config({})


def test_load_config_rejects_bad_port() -> None:
    with pytest.raises(ValueError, match="SPMANAGER_PORT"):
        load_config({**BASE_ENV, "SPMANAGER_PORT": "not-a-number"})
    with pytest.raises(ValueError, match="SPMANAGER_PORT"):
        load_config({**BASE_ENV, "SPMANAGER_PORT": "70000"})


def test_load_config_blank_values_are_none() -> None:
    env = {**BASE_ENV, "SPMANAGER_DSM_HOST": "   "}
    config = load_config(env)
    assert config.dsm_host is None


def test_scanner_factory_falls_back_to_empty_source(tmp_path: Path) -> None:
    config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
    settings_store = SettingsStore(tmp_path / "settings.db")
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        from spmanager.__main__ import _build_scanner_factory

        factory = _build_scanner_factory(config, scan_store, settings_store)
        scanner = factory()
        assert isinstance(scanner, EmptySource)
        report = scanner.scan()
        assert report.total_items == 0
        # Regression: ScanService calls scan(progress=..., on_event=...) and
        # scan(..., force_full=True); a missing parameter crashed every scan
        # before first-run setup (rev-14 field report on a fresh install).
        events: list = []
        report = scanner.scan(progress=lambda item: None, on_event=events.append)
        assert report.total_items == 0
        report = scanner.scan(force_full=True)
        assert report.total_items == 0
    finally:
        scan_store.close()
        settings_store.close()


def test_scanner_factory_builds_incremental_scanner(tmp_path: Path) -> None:
    from spmanager.__main__ import _build_scanner_factory

    config = RuntimeConfig(
        data_dir=tmp_path,
        host="127.0.0.1",
        port=0,
        dsm_host="nas.local",
        dsm_account="svc",
        dsm_password="secret",
        dsm_folder_id="album-1",
    )
    settings_store = SettingsStore(tmp_path / "settings.db")
    settings_store.set("vision", {"base_url": "http://vision.lan:8080/v1", "model": "m1"})
    settings_store.set("scoring", {"semantic_weight": 0.4, "keep_threshold": 0.7})
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        factory = _build_scanner_factory(config, scan_store, settings_store)
        scanner = factory()
        assert isinstance(scanner, IncrementalScanner)
        # Scoring config was picked up from settings.
        assert scanner._scoring_config.semantic_weight == 0.4
        assert scanner._scoring_config.keep_threshold == 0.7
    finally:
        scan_store.close()
        settings_store.close()


def test_scanner_factory_picks_up_blur_threshold(tmp_path: Path) -> None:
    """``scoring.blur_variance_threshold`` overrides the default blur cutoff."""
    from spmanager.__main__ import _build_scanner_factory

    config = RuntimeConfig(
        data_dir=tmp_path,
        host="127.0.0.1",
        port=0,
        dsm_host="nas.local",
        dsm_account="svc",
        dsm_password="secret",
        dsm_folder_id="album-1",
    )
    settings_store = SettingsStore(tmp_path / "settings.db")
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        # Default when the setting is absent or invalid.
        factory = _build_scanner_factory(config, scan_store, settings_store)
        assert factory()._config.blur_variance_threshold == 100.0
        settings_store.set("scoring", {"blur_variance_threshold": 250})
        assert factory()._config.blur_variance_threshold == 250.0
        settings_store.set("scoring", {"blur_variance_threshold": 0})  # invalid -> default
        assert factory()._config.blur_variance_threshold == 100.0
        settings_store.set("scoring", {"blur_variance_threshold": "many"})  # wrong type
        assert factory()._config.blur_variance_threshold == 100.0
    finally:
        scan_store.close()
        settings_store.close()


def test_resolve_response_language(tmp_path: Path) -> None:
    from spmanager.__main__ import _resolve_response_language

    settings_store = SettingsStore(tmp_path / "settings.db")
    try:
        # Fixed language wins over the stored locale.
        assert _resolve_response_language({"response_language": "hu"}, settings_store) == "hu"
        assert _resolve_response_language({"response_language": "EN"}, settings_store) == "en"

        # "auto" (or missing) falls back to the last reported UI locale.
        settings_store.set("ui_locale", "hu")
        assert _resolve_response_language({"response_language": "auto"}, settings_store) == "hu"
        assert _resolve_response_language({}, settings_store) == "hu"

        # Unknown locale or no preference at all -> None (model default).
        settings_store.set("ui_locale", "klingon")
        assert _resolve_response_language({"response_language": "auto"}, settings_store) is None
    finally:
        settings_store.close()


def test_scanner_factory_uses_dsm_settings_from_store(tmp_path: Path) -> None:
    """A complete ``dsm`` section in the settings store enables scanning even
    when no environment variables are set."""
    from spmanager.__main__ import _build_scanner_factory

    config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
    settings_store = SettingsStore(tmp_path / "settings.db")
    settings_store.set(
        "dsm",
        {
            "host": "nas.local",
            "account": "svc",
            "password": "hunter2",
            "folder_id": "album-9",
            "https": False,
            "port": 505,
        },
    )
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        factory = _build_scanner_factory(config, scan_store, settings_store)
        scanner = factory()
        assert isinstance(scanner, IncrementalScanner)
        source = scanner._source  # noqa: SLF001 — test wiring
        credentials = source._client.credentials  # noqa: SLF001 — test wiring
        assert credentials.host == "nas.local"
        assert credentials.account == "svc"
        assert credentials.password == "hunter2"
        assert credentials.use_https is False
        assert credentials.port == 505
    finally:
        scan_store.close()
        settings_store.close()


def test_scanner_factory_local_source_mode(tmp_path: Path) -> None:
    """``source_type: local`` scans a mounted folder without DSM credentials."""
    from spmanager.__main__ import _build_scanner_factory
    from spmanager.local_source import LocalFolderSource

    media_dir = tmp_path / "photo"
    media_dir.mkdir()
    (media_dir / "a.jpg").write_bytes(b"x")

    config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
    settings_store = SettingsStore(tmp_path / "settings.db")
    settings_store.set("dsm", {"source_type": "local", "folder_id": str(media_dir)})
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        factory = _build_scanner_factory(config, scan_store, settings_store)
        scanner = factory()
        assert isinstance(scanner, IncrementalScanner)
        source = scanner._source  # noqa: SLF001 — test wiring
        assert isinstance(source, LocalFolderSource)
    finally:
        scan_store.close()
        settings_store.close()


def test_scan_workers_setting_defaults_and_overrides(tmp_path: Path) -> None:
    from spmanager.__main__ import _scan_workers_setting

    settings_store = SettingsStore(tmp_path / "settings.db")
    try:
        assert _scan_workers_setting(settings_store) == 4  # default
        settings_store.set("scoring", {"scan_workers": 8})
        assert _scan_workers_setting(settings_store) == 8
        settings_store.set("scoring", {"scan_workers": 0})  # invalid -> default
        assert _scan_workers_setting(settings_store) == 4
        settings_store.set("scoring", {"scan_workers": "many"})  # wrong type
        assert _scan_workers_setting(settings_store) == 4
    finally:
        settings_store.close()


def test_scanner_factory_uses_configured_worker_count(tmp_path: Path) -> None:
    from spmanager.__main__ import _build_scanner_factory

    media_dir = tmp_path / "photo"
    media_dir.mkdir()
    config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
    settings_store = SettingsStore(tmp_path / "settings.db")
    settings_store.set("dsm", {"source_type": "local", "folder_id": str(media_dir)})
    settings_store.set("scoring", {"scan_workers": 6})
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        factory = _build_scanner_factory(config, scan_store, settings_store)
        scanner = factory()
        assert isinstance(scanner, IncrementalScanner)
        assert scanner._max_workers == 6  # noqa: SLF001 — test wiring
    finally:
        scan_store.close()
        settings_store.close()


def test_scanner_factory_incomplete_dsm_settings_fall_back_to_env(tmp_path: Path) -> None:
    """A partial ``dsm`` section (missing folder id) does not enable scanning."""
    from spmanager.__main__ import _build_scanner_factory

    config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
    settings_store = SettingsStore(tmp_path / "settings.db")
    settings_store.set("dsm", {"host": "nas.local", "account": "svc"})
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        factory = _build_scanner_factory(config, scan_store, settings_store)
        assert isinstance(factory(), EmptySource)
    finally:
        scan_store.close()
        settings_store.close()


def test_scanner_factory_env_dsm_used_when_no_settings(tmp_path: Path) -> None:
    """Environment variables still work when the settings store has no dsm section."""
    from spmanager.__main__ import _build_scanner_factory

    config = RuntimeConfig(
        data_dir=tmp_path,
        host="127.0.0.1",
        port=0,
        dsm_host="nas.local",
        dsm_account="svc",
        dsm_password="secret",
        dsm_folder_id="album-1",
    )
    settings_store = SettingsStore(tmp_path / "settings.db")
    scan_store = ScanStore(tmp_path / "scan.db")
    try:
        factory = _build_scanner_factory(config, scan_store, settings_store)
        scanner = factory()
        assert isinstance(scanner, IncrementalScanner)
    finally:
        scan_store.close()
        settings_store.close()


def test_resolve_dsm_settings_precedence(tmp_path: Path) -> None:
    """Web-UI settings win over environment; env wins over nothing."""
    from spmanager.__main__ import _resolve_dsm_settings

    settings_store = SettingsStore(tmp_path / "settings.db")
    env_config = RuntimeConfig(
        data_dir=tmp_path,
        host="127.0.0.1",
        port=0,
        dsm_host="env.host",
        dsm_account="env-user",
        dsm_password="env-pass",
        dsm_folder_id="env-folder",
    )
    try:
        # No settings → env values.
        assert _resolve_dsm_settings(env_config, settings_store) == (
            "env.host",
            "env-user",
            "env-pass",
            "env-folder",
            True,
            None,
        )
        # Complete settings section overrides env.
        settings_store.set(
            "dsm",
            {"host": "ui.host", "account": "ui-user", "folder_id": "ui-folder"},
        )
        assert _resolve_dsm_settings(env_config, settings_store) == (
            "ui.host",
            "ui-user",
            "",
            "ui-folder",
            True,
            None,
        )
        # Nothing configured anywhere → None.
        empty_config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
        assert _resolve_dsm_settings(empty_config, settings_store) == (
            "ui.host",
            "ui-user",
            "",
            "ui-folder",
            True,
            None,
        )
    finally:
        settings_store.close()


def test_resolve_dsm_settings_includes_port(tmp_path: Path) -> None:
    from spmanager.__main__ import _resolve_dsm_settings

    settings_store = SettingsStore(tmp_path / "settings.db")
    config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
    try:
        settings_store.set(
            "dsm",
            {
                "host": "127.0.0.1",
                "account": "svc",
                "folder_id": "photo",
                "https": False,
                "port": 505,
            },
        )
        assert _resolve_dsm_settings(config, settings_store) == (
            "127.0.0.1",
            "svc",
            "",
            "photo",
            False,
            505,
        )
    finally:
        settings_store.close()


def test_resolve_dsm_settings_parses_string_https_and_port(tmp_path: Path) -> None:
    """Stored string values must not flip via bool(); string ports are accepted."""
    from spmanager.__main__ import _resolve_dsm_settings

    settings_store = SettingsStore(tmp_path / "settings.db")
    config = RuntimeConfig(data_dir=tmp_path, host="127.0.0.1", port=0)
    try:
        # "false" as a string must resolve to use_https=False (H1 regression).
        settings_store.set(
            "dsm",
            {
                "host": "nas.local",
                "account": "svc",
                "folder_id": "photo",
                "https": "false",
                "port": "5001",
            },
        )
        assert _resolve_dsm_settings(config, settings_store) == (
            "nas.local",
            "svc",
            "",
            "photo",
            False,
            5001,
        )
        # Out-of-range string ports are ignored (fall back to scheme default).
        settings_store.set(
            "dsm",
            {
                "host": "nas.local",
                "account": "svc",
                "folder_id": "photo",
                "port": "999999",
            },
        )
        resolved = _resolve_dsm_settings(config, settings_store)
        assert resolved is not None
        assert resolved[5] is None
    finally:
        settings_store.close()


def test_scan_sources_share_protocol_signature() -> None:
    """Every scanner the factory may return must accept ScanService's kwargs.

    ``ScanService._run`` calls ``scan(progress=..., on_event=...)`` and adds
    ``force_full=True`` for full re-scans; a source missing any of these
    parameters crashes every scan before first-run setup (regression guard
    for the rev-15 EmptySource bug).
    """
    import inspect
    from importlib.util import module_from_spec, spec_from_file_location

    from spmanager.__main__ import EmptySource
    from spmanager.scanner import IncrementalScanner

    serve_demo_path = Path(__file__).resolve().parent / "e2e" / "serve_demo.py"
    spec = spec_from_file_location("serve_demo", serve_demo_path)
    assert spec is not None and spec.loader is not None
    serve_demo = module_from_spec(spec)
    spec.loader.exec_module(serve_demo)

    for cls in (EmptySource, serve_demo.EmptySource, IncrementalScanner):
        params = inspect.signature(cls.scan).parameters
        for name in ("progress", "on_event", "force_full"):
            assert name in params, f"{cls.__name__}.scan is missing {name!r}"


def test_build_app_creates_stores_and_serves_health(tmp_path: Path) -> None:
    from spmanager.api.server import AppServer

    config = RuntimeConfig(data_dir=tmp_path / "data", host="127.0.0.1", port=0)
    app, stores = build_app(config)
    assert isinstance(app, App)
    server = AppServer(app, host=config.host, port=0)
    try:
        with server:
            url = f"http://127.0.0.1:{server.port}/api/health"
            with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310
                payload = json.loads(response.read().decode("utf-8"))
            assert payload == {"status": "ok"}
    finally:
        for store in stores:
            store.close()
    assert (tmp_path / "data" / "scan.db").exists()
    assert (tmp_path / "data" / "auth.db").exists()
    assert (tmp_path / "data" / "settings.db").exists()


def test_main_rejects_missing_data_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    from spmanager.__main__ import main

    monkeypatch.delenv("SPMANAGER_DATA_DIR", raising=False)
    assert main([]) == 2
