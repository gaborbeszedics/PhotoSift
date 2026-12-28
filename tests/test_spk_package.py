"""Static validation of the SPK package files (ADR-0006, ADR-0013).

The real SPK build runs inside the spksrc Docker dev environment (Phase 5);
these tests keep the package metadata, service script, and wizard files
consistent so regressions are caught without a NAS.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

SPK_DIR = Path(__file__).resolve().parents[1] / "spk" / "photosift"


@pytest.fixture(scope="module")
def makefile_text() -> str:
    return (SPK_DIR / "Makefile").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def service_setup_text() -> str:
    return (SPK_DIR / "src" / "service-setup.sh").read_text(encoding="utf-8")


def _makefile_var(text: str, name: str) -> str | None:
    match = re.search(rf"^{name}\s*=\s*(.+)$", text, re.MULTILINE)
    return match.group(1).strip() if match else None


def test_makefile_exists() -> None:
    assert (SPK_DIR / "Makefile").is_file()


@pytest.mark.parametrize(
    ("var", "expected"),
    [
        ("SPK_NAME", "photosift"),
        ("SPK_VERS", "0.1.0"),
        ("SPK_REV", "16"),
        ("SPK_ICON", "src/photosift.png"),
        ("PYTHON_PACKAGE", "python314"),
        ("STARTABLE", "yes"),
        ("SERVICE_USER", "auto"),
        ("SERVICE_SETUP", "src/service-setup.sh"),
        ("WIZARDS_DIR", "src/wizard/"),
        ("POST_STRIP_TARGET", "photosift_extra_install"),
        ("LICENSE", "MIT"),
    ],
)
def test_makefile_required_vars(makefile_text: str, var: str, expected: str) -> None:
    assert _makefile_var(makefile_text, var) == expected


def test_makefile_is_noarch(makefile_text: str) -> None:
    assert "override ARCH=noarch" in makefile_text


def test_makefile_depends_on_python_and_ffmpeg_spks(makefile_text: str) -> None:
    depends = _makefile_var(makefile_text, "SPK_DEPENDS") or ""
    assert "python314" in depends
    # ffmpeg8 is the current SynoCommunity line (jellyfin/immich use it too).
    assert "ffmpeg8" in depends
    # DSM splits install_dep_packages on colons, never spaces: the list must be
    # colon-separated or every name collapses into one (unresolvable) package.
    assert " " not in depends
    assert ":" in depends


def test_makefile_port_in_safe_range(makefile_text: str) -> None:
    port_raw = _makefile_var(makefile_text, "SERVICE_PORT")
    assert port_raw is not None
    port = int(port_raw)
    assert 8000 <= port <= 9999


def test_makefile_includes_spk_meta(makefile_text: str) -> None:
    # PYTHON_PACKAGE packages must use the meta include (spksrc convention).
    assert "include ../../mk/spksrc.spk-meta.mk" in makefile_text


def test_makefile_post_strip_target_defined(makefile_text: str) -> None:
    assert ".PHONY: photosift_extra_install" in makefile_text
    assert "photosift_extra_install:" in makefile_text


def test_service_setup_defines_required_variables(service_setup_text: str) -> None:
    assert re.search(r"^SERVICE_COMMAND=", service_setup_text, re.MULTILINE)
    assert re.search(r"^SVC_BACKGROUND=y", service_setup_text, re.MULTILINE)
    assert re.search(r"^SVC_WRITE_PID=y", service_setup_text, re.MULTILINE)


def test_service_setup_uses_python_package_placeholder(service_setup_text: str) -> None:
    # The spksrc build substitutes @@PYTHON_PACKAGE@@ (spksrc.spk-meta.mk).
    assert "@@PYTHON_PACKAGE@@" in service_setup_text
    assert "/var/packages/" in service_setup_text


def test_service_setup_runs_module_with_data_dir(service_setup_text: str) -> None:
    assert "-m spmanager" in service_setup_text
    assert "SPMANAGER_DATA_DIR=" in service_setup_text
    # State must live under @appdata (SYNOPKG_PKGVAR), never the package dir.
    assert "${SYNOPKG_PKGVAR}/data" in service_setup_text


def test_service_setup_adds_ffmpeg_to_path(service_setup_text: str) -> None:
    # The setup probes community FFmpeg packages newest-first (ffmpeg8 preferred,
    # older ones as fallback) instead of hard-coding a single version.
    assert "ffmpeg8 ffmpeg7 ffmpeg6 ffmpeg5 ffmpeg4" in service_setup_text
    assert "/var/packages/${_ff_pkg}/target/bin" in service_setup_text


@pytest.mark.parametrize("name", ["install_uifile", "upgrade_uifile"])
def test_wizard_files_are_valid_json(name: str) -> None:
    path = SPK_DIR / "src" / "wizard" / name
    assert path.is_file(), f"missing wizard file: {name}"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, list) and payload
    for step in payload:
        assert "step_title" in step
        assert isinstance(step.get("items"), list) and step["items"]
        for item in step["items"]:
            assert "desc" in item


def test_icon_is_valid_png() -> None:
    for name in ("photosift.png", "photosift-128.png"):
        icon = SPK_DIR / "src" / name
        assert icon.is_file(), f"missing icon {name}"
        signature = icon.read_bytes()[:8]
        assert signature == b"\x89PNG\r\n\x1a\n", f"{name} is not a PNG"


def test_icons_have_expected_dimensions() -> None:
    """PACKAGE_ICON.PNG must be 128x128 and PACKAGE_ICON_256.PNG 256x256.

    Reads the IHDR width/height directly — no imaging library needed.
    """
    import struct

    def png_size(path):
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        return struct.unpack(">II", data[16:24])

    small = SPK_DIR / "src" / "photosift-128.png"
    master = SPK_DIR / "src" / "photosift.png"
    assert png_size(small) == (128, 128)
    assert png_size(master) == (256, 256)


def test_cli_entry_point_is_importable() -> None:
    from spmanager.__main__ import load_config, main  # noqa: F401
