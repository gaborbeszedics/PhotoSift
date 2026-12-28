SPK_NAME = photosift
SPK_VERS = 0.1.0
SPK_REV = 17
SPK_ICON = src/photosift.png

# Pure-Python package (stdlib only, ADR-0012): one universal SPK for every
# DSM 7.x model regardless of CPU architecture (ADR-0013 / Q01).
override ARCH=noarch

PYTHON_PACKAGE = python314
# FFmpeg is provided by a SynoCommunity SPK, never bundled (Q02/ADR-0013).
# ffmpeg8 is the current community line (jellyfin/immich already use it); the
# service script also falls back to ffmpeg7/6/5/4 if only an older one exists.
# DSM splits install_dep_packages on COLONS (spksrc convention), never spaces.
SPK_DEPENDS = "python314:ffmpeg8"

MAINTAINER = gaborbeszedics
DESCRIPTION = PhotoSift inspects Synology Photos media, scores it with technical checks and an optional LAN vision model, and provides a web UI to review and export low-value files. Read-only by design: it never modifies, moves, or deletes user media.
DISPLAY_NAME = PhotoSift
CHANGELOG = "Pixel-level technical checks, duplicates comparison workspace with keep-left/keep-right actions, configurable blur threshold, post-start health check."

HOMEPAGE = https://github.com/gaborbeszedics/PhotoSift
LICENSE = MIT

STARTABLE = yes
SERVICE_USER = auto
SERVICE_SETUP = src/service-setup.sh

# Port 8715: free on DSM 7.x and consistent with development/E2E config (Q10).
SERVICE_PORT = 8715
SERVICE_PORT_TITLE = $(DISPLAY_NAME)
ADMIN_PORT = $(SERVICE_PORT)

WIZARDS_DIR = src/wizard/

POST_STRIP_TARGET = photosift_extra_install

include ../../mk/spksrc.spk-meta.mk

WEB_DIST = ../../../web/dist

.PHONY: photosift_extra_install
photosift_extra_install:
	@test -d $(WEB_DIST) || (echo "ERROR: web/dist missing — run 'npm run build' in web/ before packaging." && exit 1)
	install -m 755 -d $(STAGING_DIR)/share/photosift
	cp -r ../../../src/spmanager $(STAGING_DIR)/share/photosift/spmanager
	find $(STAGING_DIR)/share/photosift/spmanager -name '__pycache__' -type d -exec rm -rf {} +
	install -m 755 -d $(STAGING_DIR)/share/photosift/web
	cp -r $(WEB_DIST)/* $(STAGING_DIR)/share/photosift/web/