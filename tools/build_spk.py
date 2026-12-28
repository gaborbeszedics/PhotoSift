"""Build a locally-installable PhotoSift SPK for testing on a DSM NAS.

This is **not** the official SynoCommunity build (that runs inside the spksrc
Docker toolchain, Phase 5). It assembles the same SPK container format by hand
so the package can be installed via *Package Center → Manual Install* (or
``synopkg create``) on a test NAS.

SPK container layout (matches spksrc ``mk/spksrc.spk.mk``):

    photosift.spk            plain tar (no compression)
    ├── INFO                 key="value" package metadata (+ package.tgz md5)
    ├── package.tgz          gzip tar of the payload → /var/packages/photosift/target
    │   └── share/photosift/{spmanager,web}/...
    ├── scripts/             start-stop-status + install hooks (mode 755)
    ├── conf/privilege       JSON: run-as service user (required on DSM 7 —
    │                        root-privileged packages are refused)
    ├── PACKAGE_ICON.PNG     small icon
    ├── PACKAGE_ICON_256.PNG large icon
    ├── WIZARD_UIFILES/      install/upgrade wizard text
    └── LICENSE

Usage:
    python tools/build_spk.py [--out dist/photosift.spk]

Requires ``web/dist`` to exist (run ``npm run build`` in ``web/`` first).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SPK_DIR = REPO_ROOT / "spk" / "photosift"
MAKEFILE = SPK_DIR / "Makefile"
SRC_PKG = REPO_ROOT / "src" / "spmanager"
WEB_DIST = REPO_ROOT / "web" / "dist"
WIZARD_DIR = SPK_DIR / "src" / "wizard"
#: 256x256 master icon (PACKAGE_ICON_256.PNG) and 128x128 small icon.
ICON = SPK_DIR / "src" / "photosift.png"
ICON_SMALL = SPK_DIR / "src" / "photosift-128.png"
LICENSE_FILE = REPO_ROOT / "LICENSE"

#: Minimum DSM for this package. Pure-Python payload, so any DSM 7.x works;
#: 7.0-40000 is the most permissive value spksrc uses for noarch builds.
OS_MIN_VER = "7.0-40000"

_VAR_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
_REF_RE = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_]*)\)")


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def load_meta(makefile_path: Path = MAKEFILE) -> dict[str, str]:
    """Parse the SPK Makefile into a metadata dict (resolves ``$(VAR)`` refs)."""
    raw: dict[str, str] = {}
    for line in makefile_path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _VAR_RE.match(line)
        if match:
            raw[match.group(1)] = _strip_quotes(match.group(2))

    def resolve(value: str, depth: int = 0) -> str:
        if depth > 5:
            return value

        def sub(m: re.Match[str]) -> str:
            return resolve(raw.get(m.group(1), ""), depth + 1)

        return _REF_RE.sub(sub, value)

    meta = {key: resolve(value) for key, value in raw.items()}
    required = ("SPK_NAME", "SPK_VERS", "SPK_REV", "DESCRIPTION", "DISPLAY_NAME")
    missing = [key for key in required if not meta.get(key)]
    if missing:
        raise ValueError(f"Makefile is missing required variables: {', '.join(missing)}")
    return meta


def _add_tree(tar: tarfile.TarFile, root: Path, arc_prefix: str) -> None:
    """Add every file under ``root`` to the open tar, preserving relative paths."""
    for path in sorted(root.rglob("*")):
        if "__pycache__" in path.parts or path.name.endswith((".pyc", ".pyo")):
            continue
        arcname = f"{arc_prefix}/{path.relative_to(root).as_posix()}"
        if path.is_dir():
            info = tarfile.TarInfo(arcname)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            tar.addfile(info)
        else:
            tar.add(path, arcname=arcname, filter=_tar_filter)


def _tar_filter(tarinfo: tarfile.TarInfo) -> tarfile.TarInfo:
    tarinfo.uid = 0
    tarinfo.gid = 0
    tarinfo.uname = "root"
    tarinfo.gname = "root"
    return tarinfo


def _script_filter(tarinfo: tarfile.TarInfo) -> tarfile.TarInfo:
    """Force mode 755 on script members (Windows has no POSIX modes)."""
    tarinfo = _tar_filter(tarinfo)
    if tarinfo.isfile():
        tarinfo.mode = 0o755
    return tarinfo


def _write_lf(path: Path, content: str) -> None:
    """Write ``content`` to ``path`` with guaranteed LF line endings.

    Python text-mode writes translate ``\\n`` to ``os.linesep`` (CRLF on
    Windows). CRLF breaks the shell scripts DSM executes on Linux (the
    ``#!/bin/sh\\r`` shebang is invalid), causing 'Failed to install the
    package'. Writing raw bytes avoids any newline translation.
    """
    path.write_bytes(content.encode("utf-8"))


def build_package_tgz(staging: Path, out_path: Path) -> str:
    """Create ``package.tgz`` from the staging dir; returns its md5 hex digest."""
    with tarfile.open(out_path, "w:gz") as tar:
        _add_tree(tar, staging, ".")
    return hashlib.md5(out_path.read_bytes()).hexdigest()  # noqa: S324 - INFO checksum field


def build_info(meta: dict[str, str], package_md5: str) -> str:
    """Render the INFO file content (key="value" lines, spksrc format)."""
    name = meta["SPK_NAME"]
    version = f"{meta['SPK_VERS']}-{meta['SPK_REV']}"
    description = meta["DESCRIPTION"].replace("\\", "").replace('"', '\\"')
    maintainer = meta.get("MAINTAINER", "unknown")
    homepage = meta.get("HOMEPAGE", "")
    lines = [
        f'package="{name}"',
        f'version="{version}"',
        f'description="{description}"',
        'arch="noarch"',
        f'maintainer="{maintainer}"',
        f'maintainer_url="https://github.com/{maintainer}"',
        f'distributor="{maintainer}"',
        f'distributor_url="https://github.com/{maintainer}"',
        f'os_min_ver="{OS_MIN_VER}"',
    ]
    if homepage:
        lines.append(f'helpurl="{homepage}"')
    lines += [
        f'displayname="{meta["DISPLAY_NAME"]}"',
        f'dsmappname="com.github.{maintainer}.{name}"',
    ]
    admin_port = meta.get("ADMIN_PORT") or meta.get("SERVICE_PORT", "")
    if admin_port:
        lines.append(f'adminport="{admin_port}"')
    changelog = meta.get("CHANGELOG", "").replace('"', '\\"')
    if changelog:
        lines.append(f'changelog="{changelog}"')
    # Declare runtime dependencies. DSM splits install_dep_packages on
    # COLONS, not spaces (spksrc convention: SPK_DEPENDS = "a:b:c", passed
    # through verbatim by mk/spksrc.spk.mk). A space-separated value is read
    # as ONE package name and the check can never be satisfied. Strip quotes,
    # then normalize any whitespace/colon mix into a clean colon-separated list.
    depends = ":".join(
        t for t in re.split(r"[\s:]+", meta.get("SPK_DEPENDS", "").replace('"', "")) if t
    )
    if depends:
        lines.append(f'install_dep_packages="{depends}"')
    lines.append(f'checksum="{package_md5}"')
    return "\n".join(lines) + "\n"


def build_privilege(meta: dict[str, str]) -> str:
    """Render ``conf/privilege`` (DSM 7 JSON format).

    DSM 7 refuses to install packages that run with root privileges. The
    ``run-as: package`` default makes the service run under the dedicated
    ``sc-<pkgname>`` system account, which DSM creates automatically during
    installation and removes on uninstall (see spksrc permissions reference).
    """
    name = meta["SPK_NAME"]
    privilege = {
        "defaults": {"run-as": "package"},
        "username": f"sc-{name}",
    }
    return json.dumps(privilege, indent=4) + "\n"


START_STOP_STATUS = """\
#!/bin/sh
# PhotoSift service control (local test build).
# DSM invokes: start-stop-status {start|stop|status}
# Manual purge (complete uninstall): start-stop-status purge
# On DSM 6+ this script already runs as the conf/privilege service user
# (sc-photosift), so no su/user switching is needed here.

PKG_NAME="photosift"
PKG_ROOT="/var/packages/${PKG_NAME}"
PKG_DEST="${SYNOPKG_PKGDEST:-${PKG_ROOT}/target}"
PKG_VAR="${SYNOPKG_PKGVAR:-${PKG_ROOT}/var}"

# Pick the newest installed SynoCommunity FFmpeg package (ffmpeg8 preferred,
# older ones as fallback) so the service works regardless of which is present.
FFMPEG_DIR=""
for _ff_pkg in ffmpeg8 ffmpeg7 ffmpeg6 ffmpeg5 ffmpeg4; do
    if [ -d "/var/packages/${_ff_pkg}/target/bin" ]; then
        FFMPEG_DIR="/var/packages/${_ff_pkg}/target/bin"
        break
    fi
done
SHARE_DIR="${PKG_DEST}/share/photosift"
PID_FILE="${PKG_VAR}/${PKG_NAME}.pid"
LOG_FILE="${PKG_VAR}/${PKG_NAME}.log"
DATA_DIR="${PKG_VAR}/data"

# Locate a usable python3 (>= 3.11). The SynoCommunity package path is tried
# first, then common alternative locations (Entware, /usr/local) and finally
# whatever is on PATH — NAS models differ in where their Python lives, and a
# hard-coded single path leaves the service unable to start on those machines.
find_python() {
    for _cand in \
        "/var/packages/python314/target/bin/python3" \
        "/opt/bin/python3" \
        "/usr/local/bin/python3"; do
        if [ -x "${_cand}" ]; then
            echo "${_cand}"
            return 0
        fi
    done
    command -v python3 2>/dev/null
}

is_running() {
    [ -f "${PID_FILE}" ] || return 1
    PID="$(cat "${PID_FILE}" 2>/dev/null)"
    [ -n "${PID}" ] && kill -0 "${PID}" 2>/dev/null
}

start_service() {
    if is_running; then
        echo "already running (pid ${PID})"
        return 0
    fi
    PYTHON_BIN="$(find_python)"
    if [ -z "${PYTHON_BIN}" ]; then
        echo "ERROR: python3 not found. Tried /var/packages/python314/target/bin/python3," >&2
        echo "/opt/bin/python3, /usr/local/bin/python3 and PATH." >&2
        echo "Install the 'python314' package (SynoCommunity) first." >&2
        exit 1
    fi
    mkdir -p "${DATA_DIR}"
    export PATH="$(dirname "${PYTHON_BIN}"):${FFMPEG_DIR}:${PATH}"
    export PYTHONPATH="${SHARE_DIR}"
    export SPMANAGER_DATA_DIR="${DATA_DIR}"
    export SPMANAGER_HOST="0.0.0.0"
    export SPMANAGER_PORT="8715"
    export SPMANAGER_WEB_DIR="${SHARE_DIR}/web"
    export SPMANAGER_LOG_FILE="${LOG_FILE}"
    nohup "${PYTHON_BIN}" -m spmanager >>"${LOG_FILE}" 2>&1 &
    echo $! >"${PID_FILE}"
    # Health check: poll for up to ~15s so a crash slightly after boot is
    # still caught, breaking out early once /api/health answers. A python
    # that crashes on startup (wrong runtime version, corrupt database, port
    # already taken) would otherwise look "started" in Package Center while
    # nothing listens on the port — the user only sees an empty browser page
    # with no clue why. The HTTP probe is best-effort: when neither curl nor
    # wget exists we fall back to a plain liveness wait and never fail the
    # start just because the probe tool is missing.
    i=0
    while [ "${i}" -lt 15 ]; do
        if ! kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
            echo "ERROR: service exited during startup. Last log lines:" >&2
            tail -n 15 "${LOG_FILE}" >&2 2>/dev/null
            rm -f "${PID_FILE}"
            exit 1
        fi
        if command -v curl >/dev/null 2>&1; then
            curl -fsS -o /dev/null \\
                "http://127.0.0.1:${SPMANAGER_PORT}/api/health" 2>/dev/null && break
        elif command -v wget >/dev/null 2>&1; then
            wget -q -O /dev/null \\
                "http://127.0.0.1:${SPMANAGER_PORT}/api/health" 2>/dev/null && break
        else
            [ "${i}" -ge 2 ] && break
        fi
        sleep 1
        i=$((i + 1))
    done
    echo "started (pid $(cat "${PID_FILE}"))"
}

stop_service() {
    if ! is_running; then
        echo "not running"
        return 0
    fi
    PID="$(cat "${PID_FILE}")"
    kill "${PID}" 2>/dev/null
    i=0
    while kill -0 "${PID}" 2>/dev/null && [ "${i}" -lt 20 ]; do
        sleep 0.5
        i=$((i + 1))
    done
    kill -9 "${PID}" 2>/dev/null
    rm -f "${PID_FILE}"
    echo "stopped"
}

status_service() {
    if is_running; then
        echo "running (pid ${PID})"
        return 0
    fi
    echo "not running"
    return 3
}

purge_service() {
    # Complete uninstall: stop the service and delete ALL package state
    # (SQLite databases, admin account, settings, logs). DSM's own uninstall
    # is deliberately cautious and keeps ${PKG_VAR}; run this manually over
    # SSH when a clean slate is needed between test runs:
    #   sudo /var/packages/photosift/scripts/start-stop-status purge
    stop_service
    rm -rf "${PKG_VAR}"
    echo "purged ${PKG_VAR} (all data removed)"
}

case "$1" in
    start) start_service ;;
    stop) stop_service ;;
    status) status_service ;;
    purge) purge_service ;;
    *) echo "usage: $0 {start|stop|status|purge}" >&2; exit 1 ;;
esac
"""

# Minimal standalone install hooks. DSM executes each script if present; a
# non-zero exit aborts the operation, so these stay trivial and safe.
# Install hooks run as root; start-stop-status runs as the service user.
HOOK_SCRIPTS = {
    "preinst": "#!/bin/sh\nexit 0\n",
    "postinst": (
        "#!/bin/sh\n"
        "# Create the mutable data directory under @appdata (var) and make it\n"
        "# writable by the service account declared in conf/privilege.\n"
        'PKG_VAR="${SYNOPKG_PKGVAR:-/var/packages/photosift/var}"\n'
        'mkdir -p "${PKG_VAR}/data"\n'
        'chown -R sc-photosift "${PKG_VAR}" 2>/dev/null || true\n'
        "exit 0\n"
    ),
    "preuninst": (
        "#!/bin/sh\n"
        "# On uninstall, honor the ``wizard_keep_data`` checkbox from\n"
        "# WIZARD_UIFILES/uninstall_uifile (DSM exports wizard keys as env vars).\n"
        "# DSM itself does NOT remove ${SYNOPKG_PKGVAR} on uninstall, so when the\n"
        "# user unchecks 'keep data' this script deletes it explicitly. When the\n"
        "# checkbox is checked, the data directory is backed up next to the package\n"
        "# volume instead. This script must NEVER fail the uninstall: every step is\n"
        "# best-effort and the script always exits 0.\n"
        'PKG_VAR="${SYNOPKG_PKGVAR:-/var/packages/photosift/var}"\n'
        "# Back up next to the package volume when possible, else fall back to /volume1.\n"
        'BACKUP_ROOT="${SYNOPKG_PKGDEST_VOL:-/volume1}/@appdata/photosift-backup"\n'
        'LOG="${SYNOPKG_TEMP_LOGFILE:-/tmp/photosift-preuninst.log}"\n'
        'log() { echo "$1" >>"${LOG}" 2>/dev/null || true; }\n'
        'if [ "${SYNOPKG_PKG_STATUS}" = "UNINSTALL" ]; then\n'
        '    if [ "${wizard_keep_data}" = "true" ]; then\n'
        '        STAMP="$(date +%Y%m%d-%H%M%S 2>/dev/null)"\n'
        '        DEST="${BACKUP_ROOT}/photosift-${STAMP}"\n'
        '        if mkdir -p "${DEST}" 2>/dev/null \\\n'
        '            && cp -a "${PKG_VAR}/." "${DEST}/" 2>/dev/null; then\n'
        '            log "PhotoSift data backed up to ${DEST}"\n'
        "        else\n"
        '            log "WARNING: PhotoSift data backup failed; data will be removed"\n'
        '            rm -rf "${DEST}" 2>/dev/null || true\n'
        "        fi\n"
        '    elif [ "${wizard_keep_data}" = "false" ]; then\n'
        "        # Explicit opt-out: remove the package data directory completely.\n"
        '        rm -rf "${PKG_VAR}" 2>/dev/null || true\n'
        '        log "PhotoSift data removed (keep-data unchecked)"\n'
        "    fi\n"
        "fi\n"
        "exit 0\n"
    ),
    "postuninst": "#!/bin/sh\nexit 0\n",
    "preupgrade": "#!/bin/sh\nexit 0\n",
    "postupgrade": "#!/bin/sh\nexit 0\n",
}


def _write_build_meta(pkg_dir: Path, meta: dict[str, str]) -> None:
    """Write ``_build_meta.py`` into the packaged ``spmanager`` package.

    Injects the SPK revision as ``BUILD`` and the current UTC time as
    ``BUILD_TIME`` so the web UI can display the exact build in the header.
    """
    build = meta.get("SPK_REV", "0")
    built_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")
    content = (
        '"""Build metadata injected by tools/build_spk.py (do not edit)."""\n'
        f"BUILD = {int(build) if build.isdigit() else 0}\n"
        f'BUILD_TIME = "{built_at}"\n'
    )
    (pkg_dir / "_build_meta.py").write_text(content, encoding="utf-8")


def build_spk(
    out_path: Path,
    *,
    meta: dict[str, str],
    src_pkg: Path = SRC_PKG,
    web_dist: Path = WEB_DIST,
    wizard_dir: Path = WIZARD_DIR,
    icon: Path = ICON,
    icon_small: Path = ICON_SMALL,
    license_file: Path | None = LICENSE_FILE,
) -> Path:
    """Assemble the full SPK at ``out_path`` and return it."""
    if not src_pkg.is_dir():
        raise FileNotFoundError(f"source package not found: {src_pkg}")
    if not web_dist.is_dir():
        raise FileNotFoundError(
            f"web/dist not found: {web_dist} — run 'npm run build' in web/ first"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="photosift-spk-") as tmp:
        work = Path(tmp)
        staging = work / "staging"
        (staging / "share" / "photosift").mkdir(parents=True)
        shutil.copytree(src_pkg, staging / "share" / "photosift" / "spmanager")
        shutil.copytree(web_dist, staging / "share" / "photosift" / "web")
        _write_build_meta(staging / "share" / "photosift" / "spmanager", meta)

        package_tgz = work / "package.tgz"
        package_md5 = build_package_tgz(staging, package_tgz)

        info_path = work / "INFO"
        _write_lf(info_path, build_info(meta, package_md5))

        conf_dir = work / "conf"
        conf_dir.mkdir()
        _write_lf(conf_dir / "privilege", build_privilege(meta))

        scripts_dir = work / "scripts"
        scripts_dir.mkdir()
        sss = scripts_dir / "start-stop-status"
        _write_lf(sss, START_STOP_STATUS)
        sss.chmod(0o755)
        for name, body in HOOK_SCRIPTS.items():
            script = scripts_dir / name
            _write_lf(script, body)
            script.chmod(0o755)

        # Final SPK: plain tar (no compression), members at the archive root.
        # Adding scripts_dir recursively includes start-stop-status + hooks.
        with tarfile.open(out_path, "w") as spk:
            spk.add(package_tgz, arcname="package.tgz", filter=_tar_filter)
            spk.add(info_path, arcname="INFO", filter=_tar_filter)
            spk.add(conf_dir / "privilege", arcname="conf/privilege", filter=_tar_filter)
            spk.add(scripts_dir, arcname="scripts", filter=_script_filter)
            if icon.is_file():
                spk.add(icon, arcname="PACKAGE_ICON_256.PNG", filter=_tar_filter)
            small = icon_small if icon_small.is_file() else icon
            if small.is_file():
                spk.add(small, arcname="PACKAGE_ICON.PNG", filter=_tar_filter)
            if wizard_dir.is_dir():
                for wiz in sorted(wizard_dir.iterdir()):
                    if wiz.is_file():
                        # Normalize to LF: a Windows checkout may carry CRLF
                        # wizard files; the SPK should always ship LF.
                        data = wiz.read_bytes().replace(b"\r\n", b"\n")
                        member = tarfile.TarInfo(f"WIZARD_UIFILES/{wiz.name}")
                        member.size = len(data)
                        _tar_filter(member)
                        spk.addfile(member, io.BytesIO(data))
            if license_file is not None and license_file.is_file():
                spk.add(license_file, arcname="LICENSE", filter=_tar_filter)

    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output .spk path (default: dist/photosift_<vers>-<rev>.spk)",
    )
    args = parser.parse_args(argv)

    try:
        meta = load_meta()
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    out = args.out
    if out is None:
        out = REPO_ROOT / "dist" / f"{meta['SPK_NAME']}_{meta['SPK_VERS']}-{meta['SPK_REV']}.spk"

    try:
        build_spk(out, meta=meta)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    size_kb = out.stat().st_size / 1024
    print(f"built {out} ({size_kb:.1f} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
