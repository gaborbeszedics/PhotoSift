### service-setup.sh — PhotoSift service definition (ADR-0013)

# @@PYTHON_PACKAGE@@ is substituted by the spksrc build (spksrc.spk-meta.mk).
PYTHON_DIR="/var/packages/@@PYTHON_PACKAGE@@/target/bin"
# Pick the newest installed SynoCommunity FFmpeg package (ffmpeg8 preferred,
# older ones as fallback) so the service works regardless of which is present.
FFMPEG_DIR=""
for _ff_pkg in ffmpeg8 ffmpeg7 ffmpeg6 ffmpeg5 ffmpeg4; do
    if [ -d "/var/packages/${_ff_pkg}/target/bin" ]; then
        FFMPEG_DIR="/var/packages/${_ff_pkg}/target/bin"
        break
    fi
done
PATH="${SYNOPKG_PKGDEST}/bin:${PYTHON_DIR}:${FFMPEG_DIR}:${PATH}"
export PATH

PYTHON="${PYTHON_DIR}/python3"
SHARE_DIR="${SYNOPKG_PKGDEST}/share/photosift"

SVC_BACKGROUND=y
SVC_WRITE_PID=y
SVC_CWD="${SYNOPKG_PKGVAR}"

SERVICE_COMMAND="env SPMANAGER_DATA_DIR=${SYNOPKG_PKGVAR}/data SPMANAGER_HOST=0.0.0.0 SPMANAGER_PORT=${SERVICE_PORT} PYTHONPATH=${SHARE_DIR} ${PYTHON} -m spmanager"

service_postinst ()
{
    # Mutable state lives under @appdata (var); never inside the package dir.
    install -m 755 -d "${SYNOPKG_PKGVAR}/data"
}