# Manual installation on a test NAS (local builds)

This guide explains how to install a **locally built** PhotoSift SPK on your own
Synology NAS for testing. It is *not* the official SynoCommunity installation
path — that arrives with the Phase 5 packaging work. The package produced here
is unsigned, so DSM will show a trust warning; this is expected and safe to
accept for your own test device.

## 1. Prerequisites on the NAS

PhotoSift depends on two SynoCommunity packages:

| Package | Why |
| --- | --- |
| `python314` | Python runtime (the payload is pure Python) |
| `ffmpeg8` | Technical media probing (`ffprobe`), thumbnails, HEIC display, WebP compression |

Install them first:

1. Add the SynoCommunity repository in **Package Center → Settings → Package
   Sources** (`https://packages.synocommunity.com`).
2. Install **Python 3.14** and **FFmpeg 8** from Package Center.

> The locally built SPK declares these as `install_dep_packages` (the same way
> the official spksrc build does), so Package Center resolves them during
> install. The service script additionally verifies the Python runtime at start
> and locates FFmpeg by probing the community packages newest-first
> (`ffmpeg8` → `ffmpeg7` → …), so an older FFmpeg still works as a fallback.
>
> Verify over SSH that both packages are present under their internal names:
>
> ```bash
> synopkg list | grep -E 'python314|ffmpeg8'
> ls /var/packages/python314/target/bin/python3 \
>    /var/packages/ffmpeg8/target/bin/ffprobe
> ```

> **Note on Python 3.14:** this is a very recent runtime. The payload only uses
> the standard library (it runs on any Python 3.11+), but the package declares
> `python314` as its dependency. If that package is not yet available or stable
> on your NAS model, see the troubleshooting section below — the start script
> additionally probes `/opt/bin`, `/usr/local/bin` and `PATH` for a `python3`.

## 2. Build the SPK

On a development machine with the repo checked out:

```bash
# 1. Build the web UI (required — the SPK embeds web/dist)
cd web && npm ci && npm run build && cd ..

# 2. Assemble the SPK
python tools/build_spk.py
# → dist/photosift_0.1.0-1.spk
```

The builder reads version metadata from `spk/photosift/Makefile`, so bumping
`SPK_VERS`/`SPK_REV` there is enough to produce a new file name.

## 3. Install via Package Center (recommended)

1. Copy `dist/photosift_0.1.0-1.spk` to your computer (or share folder).
2. Open **Package Center → Manual Install** (the gear/menu button).
3. Select the `.spk` file and confirm.
4. DSM shows a warning that the publisher is not verified — click
   **Install anyway** / **Continue**. This always appears for community-built
   packages on DSM 7.x.
5. The install wizard shows a short info page; finish it.
6. PhotoSift starts automatically and listens on **port 8715**.

> **Service account.** DSM 7 refuses to install packages that run with root
> privileges, so the SPK declares a dedicated system account `sc-photosift`
> in `conf/privilege`. DSM creates it automatically during installation and
> removes it on uninstall; it is not manageable from Control Panel. The
> service (and its web UI) runs entirely under this unprivileged account.

### 3.1 Grant `sc-photosift` read access to the Photos folder

The service account is created by the package install, but it has **no access
to any shared folder by default**. In *local folder* source mode (and for DSM
API scans that read files from disk) PhotoSift runs as `sc-photosift`, so you
must grant it read permission on the Photos library folder (e.g. `photo`):

1. Open **File Station**, right-click the `photo` shared folder (or any folder
   you want PhotoSift to scan) and choose **Properties**.

   ![File Station: right-click the photo folder and open Properties](images/perm-01-filestation-properties.png)

2. Switch to the **Permission** tab and click **Create**.

   ![Edit Shared Folder: Permission tab, Create button](images/perm-02-permission-tab-create.png)

3. In the **Permission Editor**, search for the user `sc-photosift`
   (start typing `sc-p` and pick it from the list).

   ![Permission Editor: search for sc-photosift](images/perm-03-permission-editor-search-user.png)

4. Tick all five **Read** checkboxes (Traverse folders/Execute files, List
   folders/Read data, Read attributes, Read extended attributes, Read
   permissions), then click **Done**. For scanning alone this is enough — PhotoSift is
   read-only by default. Only if you also want the in-app **WebP compression** and
   **delete** features, grant the matching **write** permission on the photo folder;
   without it those actions are refused with a clear error.

   ![Permission Editor: tick the Read checkboxes](images/perm-04-read-checkboxes.png)

5. Verify the entry shows **Allow / Read**, and make sure
   **"Apply to this folder, sub-folders and files"** is checked so the
   permission applies recursively to all subfolders. Click **Save**.

   ![Verify Allow + Read and the recursive apply option](images/perm-05-verify-recursive.png)

> **Note:** on libraries with many files and subfolders DSM may take several
> minutes to propagate the permissions to every entry — this is normal. Wait
> until the operation completes before starting a scan; otherwise the service
> may still hit "Permission denied" on some subfolders.

## 4. Install via SSH (fallback)

If Package Center refuses the file, use the Synology package tool directly:

```bash
ssh admin@NAS_IP
# upload the spk first, e.g. with scp:
#   scp dist/photosift_0.1.0-1.spk admin@NAS_IP:/tmp/
sudo synopkg create /tmp/photosift_0.1.0-1.spk
```

## 5. Use the app

Open `http://NAS_IP:8715` in a browser. First launch asks you to create the
admin account, then configure everything in **Settings**:

- **Synology Photos connection** — NAS host, account, password, and the Photos
  folder ID (the shared-folder name; the default Synology Photos library is
  `photo` — no "s"). Saved settings take effect on the next scan without
  restarting the service. The password is stored masked and never returned to
  the browser.
- **Vision endpoint** — base URL, optional API key, and model name of your
  OpenAI-compatible vision server.
- **Scoring** — keep/review thresholds and the semantic weight.

As an alternative to the UI, the DSM connection can also be provided via
environment variables (`SPMANAGER_DSM_HOST`, `SPMANAGER_DSM_ACCOUNT`,
`SPMANAGER_DSM_PASSWORD`, `SPMANAGER_DSM_FOLDER_ID`, `SPMANAGER_DSM_HTTPS`)
exported by the service script; values saved in the UI take precedence.

Until a complete connection is configured, scans finish immediately with an
empty report (0 items) — this is expected pre-setup behavior, not an error.

**Important: the account must not use two-factor authentication.** The DSM web
API cannot perform 2FA logins and rejects them with HTTP 403. Create a
dedicated local account without 2FA (Control Panel → User & Group), grant it
read access to the Photos shared folder, and use those credentials here.

**Tip: connecting from the NAS itself.** When PhotoSift runs on the same NAS
as DSM (the SPK case) and external/LAN access to the DSM web port is blocked
by the firewall or Auto Block, connect through loopback instead: set the host
to `127.0.0.1`, turn HTTPS off, and enter the DSM's local HTTP(S) port in the
**DSM port** field (Control Panel → Network → Login Portal; the default is
500/5001). Loopback traffic never leaves the NAS, so firewall rules do not
apply.

Useful paths on the NAS (SSH):

| What | Path |
| --- | --- |
| Service log | `/var/packages/photosift/var/photosift.log` |
| Data (SQLite stores) | `/var/packages/photosift/var/data/` |
| Installed files | `/var/packages/photosift/target/share/photosift/` |
| Service control | `/var/packages/photosift/scripts/start-stop-status {start\|stop\|status\|purge}` |

## 6. Upgrade / uninstall

- **Upgrade**: build a new SPK with a bumped `SPK_REV`, then Package Center →
  PhotoSift → the update prompt, or `sudo synopkg create` again. The data
  directory under `var/` survives upgrades.
- **Uninstall with a choice**: DSM shows an uninstall wizard step with a
  **"Keep my PhotoSift data?"** checkbox (default: on). When kept, the
  `preuninst` hook copies the whole package data directory to
  `/volume1/@appdata/photosift-backup/photosift-<timestamp>/` before the
  package is removed; reinstalling and copying it back restores settings,
  the admin account, and scan results. Note: DSM itself does **not** delete
  `/var/packages/photosift/` on uninstall — the `preuninst` hook is what
  manages the data directory.
- **Complete wipe**: untick the checkbox in the uninstall wizard and the
  `preuninst` hook deletes the entire package data directory (no backup);
  the next install starts fresh. Alternatively, run the purge action below
  after uninstalling.

  ```bash
  sudo /var/packages/photosift/scripts/start-stop-status purge
  ```

  This stops the service and deletes the entire `var/` directory — admin
  account, settings, scan database, and logs. The next install starts fresh
  (first-run setup again). Note: run `purge` *after* the Package Center
  uninstall; DSM recreates an empty `var/` during install.

## Troubleshooting

Debugging a running install over SSH is the fastest path to an answer:

```bash
# Is the service process alive?
ps | grep spmanager
sudo /var/packages/photosift/scripts/start-stop-status status

# What did the service log? (startup errors, tracebacks)
cat /var/packages/photosift/var/photosift.log

# What does DSM's package manager say about install/upgrade steps?
tail -50 /var/log/packages/photosift.log

# Does the API answer locally on the NAS?
wget -qO- http://127.0.0.1:8715/api/health
```

- **`{"error": "not found"}` on the root URL** — the service runs but was
  built without web UI serving (older builds). Current builds serve the UI
  from the same port; rebuild and upgrade.
- **Package icon looks stale after an upgrade** — DSM caches package icons in
  the browser/Package Center. Hard-refresh the DSM web UI (Ctrl+F5) or clear
  the browser cache; the new icon appears once the cache is gone.
- **"Unable to install PhotoSift because it runs with root privileges"** —
  the `.spk` you uploaded was built without `conf/privilege` (older builder
  versions). Rebuild with the current `tools/build_spk.py`, which embeds the
  non-root service user declaration, and upload the new file.
- **"Please install the following package(s): python314 ffmpeg8"** even though
  both are installed — older local builds emitted `install_dep_packages` with a
  **space** separator, which DSM reads as a single (unresolvable) package name.
  DSM splits the list on **colons** (the spksrc convention), so current builds
  emit `install_dep_packages="python314:ffmpeg8"`. If you hit this with an older
  `.spk`, rebuild and re-upload. Confirm the runtimes exist with the SSH commands
  in section 1.
- **"Invalid package" / checksum error** — the `.spk` was corrupted in
  transfer; re-copy it in binary mode.
- **Service starts but port 8715 is closed** — check the log file above; most
  often `python314` or an FFmpeg package (`ffmpeg8`/`ffmpeg7`) is missing.
- **The DDNS domain does not open from inside the home network, but the NAS's
  internal IP works** — this is expected networking behavior, not a PhotoSift
  bug. Synology DDNS (e.g. `yournas.ddns.net`) resolves to the router's
  *public* IP; connecting to that public IP from inside the LAN requires the
  router to loop the traffic back to the NAS ("NAT hairpinning" / "NAT
  loopback"), which most home routers do not support. Quick fix: use the NAS's
  internal address (e.g. `http://192.168.1.20:8715`) from within the LAN. If
  you really need the domain to work internally, either enable NAT loopback on
  the router (when supported) or add a hosts-file entry on the client machine
  mapping the domain to the NAS's internal IP (needs admin rights). Port
  forwarding for port 8715 is still required for access from outside the
  network — that is independent of this issue.
- **Wizard never appears** — the local test build ships a minimal wizard; if
  DSM skips it, that is fine, the package still installs.