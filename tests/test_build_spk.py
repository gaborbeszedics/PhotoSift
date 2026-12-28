"""Tests for the local SPK builder (``tools/build_spk.py``, ADR-0006).

Uses synthetic inputs in ``tmp_path`` so the suite never needs a real
``web/dist`` build or the spksrc toolchain.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import build_spk  # noqa: E402  (path set up above)


@pytest.fixture
def meta() -> dict[str, str]:
    return {
        "SPK_NAME": "photosift",
        "SPK_VERS": "0.1.0",
        "SPK_REV": "1",
        "DESCRIPTION": 'PhotoSift "test" package.',
        "DISPLAY_NAME": "PhotoSift",
        "MAINTAINER": "tester",
        "HOMEPAGE": "https://example.com/photosift",
        "ADMIN_PORT": "8715",
        "SERVICE_PORT": "8715",
        "SPK_DEPENDS": '"python314:ffmpeg8"',
        "CHANGELOG": "Initial release.",
    }


@pytest.fixture
def fake_inputs(tmp_path: Path) -> dict[str, Path]:
    src = tmp_path / "spmanager"
    src.mkdir()
    (src / "__init__.py").write_text("", encoding="utf-8")
    (src / "__main__.py").write_text("print('hi')\n", encoding="utf-8")
    pycache = src / "__pycache__"
    pycache.mkdir()
    (pycache / "x.pyc").write_bytes(b"\x00")

    web = tmp_path / "web-dist"
    web.mkdir()
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    assets = web / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log(1)", encoding="utf-8")

    wizard = tmp_path / "wizard"
    wizard.mkdir()
    payload = '[{"step_title":"x","items":[{"desc":"y"}]}]'
    (wizard / "install_uifile").write_text(payload, encoding="utf-8")

    icon = tmp_path / "icon.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    icon_small = tmp_path / "icon-128.png"
    icon_small.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x01" * 16)

    license_file = tmp_path / "LICENSE"
    license_file.write_text("MIT", encoding="utf-8")

    return {
        "src_pkg": src,
        "web_dist": web,
        "wizard_dir": wizard,
        "icon": icon,
        "icon_small": icon_small,
        "license_file": license_file,
    }


def _build(tmp_path: Path, meta: dict[str, str], inputs: dict[str, Path]) -> Path:
    out = tmp_path / "out" / "photosift.spk"
    build_spk.build_spk(out, meta=meta, **inputs)  # type: ignore[arg-type]
    return out


def _spk_members(spk_path: Path) -> dict[str, tarfile.TarInfo]:
    with tarfile.open(spk_path) as spk:
        return {m.name: m for m in spk.getmembers()}


def test_load_meta_parses_makefile() -> None:
    meta = build_spk.load_meta(REPO_ROOT / "spk" / "photosift" / "Makefile")
    assert meta["SPK_NAME"] == "photosift"
    assert meta["SPK_VERS"] == "0.1.0"
    assert meta["DISPLAY_NAME"] == "PhotoSift"
    # ADMIN_PORT = $(SERVICE_PORT) must resolve.
    assert meta["ADMIN_PORT"] == "8715"


def test_load_meta_missing_required_raises(tmp_path: Path) -> None:
    bad = tmp_path / "Makefile"
    bad.write_text("SPK_NAME = photosift\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required"):
        build_spk.load_meta(bad)


def test_build_spk_creates_tar_with_required_members(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    out = _build(tmp_path, meta, fake_inputs)
    assert out.is_file()
    members = _spk_members(out)
    for required in (
        "package.tgz",
        "INFO",
        "conf/privilege",
        "scripts/start-stop-status",
        "scripts/postinst",
        "PACKAGE_ICON.PNG",
        "PACKAGE_ICON_256.PNG",
        "WIZARD_UIFILES/install_uifile",
        "LICENSE",
    ):
        assert required in members, f"missing {required}"


def test_privilege_declares_non_root_service_user(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    """DSM 7 refuses root-privileged packages; conf/privilege must declare
    the dedicated sc-<pkgname> service account (spksrc permissions reference)."""
    out = _build(tmp_path, meta, fake_inputs)
    with tarfile.open(out) as spk:
        privilege_text = spk.extractfile("conf/privilege").read().decode("utf-8")  # type: ignore[union-attr]

    privilege = json.loads(privilege_text)
    assert privilege["defaults"]["run-as"] == "package"
    assert privilege["username"] == "sc-photosift"
    # Never declare root explicitly.
    assert privilege["defaults"]["run-as"] != "root"


def test_postinst_creates_data_dir_and_chowns_to_service_user() -> None:
    postinst = build_spk.HOOK_SCRIPTS["postinst"]
    assert postinst.startswith("#!/bin/sh")
    assert "mkdir -p" in postinst
    assert "chown -R sc-photosift" in postinst


def test_spk_is_uncompressed_tar(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    out = _build(tmp_path, meta, fake_inputs)
    # A gzip stream starts with 1f 8b; a plain tar does not.
    assert out.read_bytes()[:2] != b"\x1f\x8b"


def test_scripts_are_executable(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    out = _build(tmp_path, meta, fake_inputs)
    with tarfile.open(out) as spk:
        for name in ("scripts/start-stop-status", "scripts/postinst"):
            member = spk.getmember(name)
            assert member.mode & 0o111, f"{name} is not executable"


def test_info_contains_fields_and_matching_checksum(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    out = _build(tmp_path, meta, fake_inputs)
    with tarfile.open(out) as spk:
        info_text = spk.extractfile("INFO").read().decode("utf-8")  # type: ignore[union-attr]
        package_bytes = spk.extractfile("package.tgz").read()  # type: ignore[union-attr]

    assert 'package="photosift"' in info_text
    assert 'version="0.1.0-1"' in info_text
    assert 'arch="noarch"' in info_text
    assert 'displayname="PhotoSift"' in info_text
    assert 'adminport="8715"' in info_text
    # Runtime dependencies are colon-separated (DSM's delimiter; spksrc passes
    # SPK_DEPENDS through verbatim). A space-separated value would be read as a
    # single package name and the precondition could never be satisfied.
    assert 'install_dep_packages="python314:ffmpeg8"' in info_text
    # Quotes inside the description must be escaped.
    assert '\\"test\\"' in info_text

    expected_md5 = hashlib.md5(package_bytes).hexdigest()  # noqa: S324
    assert f'checksum="{expected_md5}"' in info_text


def test_info_normalizes_space_separated_depends_to_colons(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    """DSM splits install_dep_packages on colons; a space-separated SPK_DEPENDS
    must still be emitted colon-separated so each package is checked separately."""
    meta = dict(meta)
    meta["SPK_DEPENDS"] = '"python314 ffmpeg8"'
    out = _build(tmp_path, meta, fake_inputs)
    with tarfile.open(out) as spk:
        info_text = spk.extractfile("INFO").read().decode("utf-8")  # type: ignore[union-attr]
    assert 'install_dep_packages="python314:ffmpeg8"' in info_text


def test_package_tgz_payload_layout(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    out = _build(tmp_path, meta, fake_inputs)
    with tarfile.open(out) as spk:
        package_bytes = spk.extractfile("package.tgz").read()  # type: ignore[union-attr]

    import io

    with tarfile.open(fileobj=io.BytesIO(package_bytes)) as payload:
        names = set(payload.getnames())
    assert "./share/photosift/spmanager/__main__.py" in names
    assert "./share/photosift/web/index.html" in names
    assert "./share/photosift/web/assets/app.js" in names
    # __pycache__ must be excluded.
    assert not any("__pycache__" in n for n in names)


def test_build_spk_requires_web_dist(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    inputs = dict(fake_inputs)
    inputs["web_dist"] = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError, match="web/dist"):
        build_spk.build_spk(tmp_path / "out.spk", meta=meta, **inputs)  # type: ignore[arg-type]


def test_generated_text_files_use_lf_line_endings(
    tmp_path: Path, meta: dict[str, str], fake_inputs: dict[str, Path]
) -> None:
    """CRLF line endings break the shell scripts DSM executes on Linux
    (the ``#!/bin/sh\\r`` shebang is invalid) and cause 'Failed to install'."""
    out = _build(tmp_path, meta, fake_inputs)
    with tarfile.open(out) as spk:
        for name in (
            "INFO",
            "conf/privilege",
            "scripts/start-stop-status",
            "scripts/preinst",
            "scripts/postinst",
            "scripts/preuninst",
            "scripts/postuninst",
            "scripts/preupgrade",
            "scripts/postupgrade",
            # The fake wizard file is written with CRLF on Windows; the builder
            # must normalize it to LF inside the SPK.
            "WIZARD_UIFILES/install_uifile",
        ):
            data = spk.extractfile(name).read()  # type: ignore[union-attr]
            assert b"\r" not in data, f"{name} contains CR (CRLF line endings)"


def test_start_stop_status_script_contract() -> None:
    script = build_spk.START_STOP_STATUS
    assert script.startswith("#!/bin/sh")
    for action in ("start)", "stop)", "status)", "purge)"):
        assert action in script
    assert "-m spmanager" in script
    assert "SPMANAGER_DATA_DIR" in script
    # The service must serve the built web UI from the same origin as the API.
    assert "SPMANAGER_WEB_DIR" in script
    # The service log path is exposed so the web UI can show live logs.
    assert "SPMANAGER_LOG_FILE" in script
    # The service must fail fast with a clear message if the python3 runtime
    # is missing.
    assert "python3 not found" in script
    assert "python314" in script
    # Python is located by probing several common locations (SynoCommunity
    # package path, Entware, /usr/local, PATH) so the service also starts on
    # NAS models where Python lives outside the package directory.
    assert "/opt/bin/python3" in script
    assert "find_python" in script
    # FFmpeg is located by probing the community packages newest-first, so the
    # service works with ffmpeg8 or any older fallback.
    assert "ffmpeg8 ffmpeg7 ffmpeg6 ffmpeg5 ffmpeg4" in script
    # Post-start health check: a python that dies during boot must surface as
    # a failed start (with log tail) instead of a fake "started" while nothing
    # listens on the port. The check polls for up to ~15s and probes
    # /api/health via curl/wget when available (best-effort, never fatal).
    assert "exited during startup" in script
    assert "/api/health" in script
    assert "command -v curl" in script
    # purge = complete uninstall: removes the whole var directory.
    assert 'rm -rf "${PKG_VAR}"' in script


def test_preuninst_backs_up_data_when_wizard_says_keep() -> None:
    """The uninstall wizard checkbox drives an optional data backup (DSM
    exports ``wizard_*`` keys as environment variables to preuninst)."""
    script = build_spk.HOOK_SCRIPTS["preuninst"]
    assert script.startswith("#!/bin/sh")
    assert "wizard_keep_data" in script
    assert "photosift-backup" in script
    # Only on real uninstall, never during an upgrade.
    assert "UNINSTALL" in script
    # A failed backup must not abort the uninstall.
    assert script.rstrip().endswith("exit 0")


def test_preuninst_deletes_data_when_wizard_says_no_keep() -> None:
    """DSM does NOT remove ${SYNOPKG_PKGVAR} on uninstall, so when the user
    unchecks 'keep data' the preuninst hook must delete it explicitly."""
    script = build_spk.HOOK_SCRIPTS["preuninst"]
    # The explicit opt-out branch deletes the package var directory.
    assert '"${wizard_keep_data}" = "false"' in script
    assert 'rm -rf "${PKG_VAR}"' in script
    # Deletion only happens on real uninstall (inside the UNINSTALL guard).
    uninstall_idx = script.index('"UNINSTALL"')
    delete_idx = script.index('rm -rf "${PKG_VAR}"')
    assert uninstall_idx < delete_idx


def test_uninstall_wizard_ships_keep_data_checkbox() -> None:
    wizard = (build_spk.WIZARD_DIR / "uninstall_uifile").read_text(encoding="utf-8")
    assert "wizard_keep_data" in wizard
