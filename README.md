# YABackup

A desktop GUI for [restic](https://restic.net), written in Python with PySide6.

restic does the backup work: encryption (AES-256 + Poly1305), compression
(zstd), deduplication and storage backends. YABackup handles setup,
scheduling, browsing and restore. Disaster recovery (bare-metal restore,
boot media) is out of scope.

## Features

- **Repositories:** local folder or disk, SFTP, REST server, S3 and S3
  compatible (MinIO, Wasabi, ...), Backblaze B2, Azure, Google Cloud Storage,
  and anything rclone supports. You can create a new repository or connect to
  an existing one, and test the connection before saving.
- **Secrets:** the repository password and cloud keys go in the system keyring
  (Secret Service / KWallet on Linux, Keychain on macOS, Credential Manager on
  Windows), never in the config file.
- **Options:** compression level (auto, max, off) and upload and download
  speed limits for each repository.
- **Backup jobs:** sources, exclude patterns, skipping cache folders,
  "skip folders containing" marker files, a maximum file size, staying on
  one file system, and tags.
- **Live progress:** files, bytes, speed, time remaining and the current file,
  with a Cancel button.
- **Retention:** keep last / hourly / daily / weekly / monthly / yearly / within,
  applied per job (it never touches another job's snapshots), with optional
  prune and a dry-run preview of what would be removed.
- **Scheduling:** hourly, every few hours, daily, weekly (chosen days) or
  monthly, installed in the system's own scheduler (systemd user timers on
  Linux, launchd agents on macOS, Task Scheduler on Windows), so backups run
  even when the GUI is closed. Missed runs catch up, and you can add a random
  delay. On Linux a custom systemd OnCalendar expression is also possible.
- **Snapshots:** list and filter by job, browse files lazily, compare two
  snapshots, and delete snapshots.
- **Restore:** single files, folders or a whole snapshot, to the original
  place or another folder. You choose how existing files are handled, and
  can verify the result or do a dry run.
- **Maintenance:** integrity check, partial data verification, statistics
  (including the compression ratio), prune and unlock.
- **History:** every run, manual or scheduled, with its full summary.
- **Notifications:** a tray icon with "Run backup now" for each job, and
  desktop notifications when a backup finishes.
- **Look:** light and dark themes (or follow the system, live), the same on
  Linux, macOS and Windows, with a collapsible sidebar.

## Guides

The app has a **Guides** page with step-by-step help for every level. It
covers getting started, backup basics, choosing storage, restoring,
exclusions, retention, scheduling, security and troubleshooting. There are
also setup guides for Synology SFTP, SSH keys, an append-only Synology REST
server, cloud storage and rclone. The `?` buttons on each page and dialog
open the matching guide, and error messages link to troubleshooting.

The guides are Markdown files in `src/yabackup/guides/`. Each one starts with
a `# Title` line and a metadata comment:

```
<!-- level: Beginner; order: 1; keywords: start, first -->
```

Guides link to each other with `[text](guide:slug)` links. The tests check
that every link and every guide name used in the code exists.

## Requirements

- Linux, macOS or Windows 10/11.
- Python 3.11+
- restic 0.17 or newer. On startup YABackup checks for it. If restic is
  missing or too old, YABackup offers to download the official release from
  GitHub, check it against the release's SHA256SUMS file and install it to
  `~/.local/bin/restic` (Linux, macOS) or
  `%LOCALAPPDATA%\Programs\restic\restic.exe` (Windows). Note that Ubuntu 24.04's `apt install restic` gives
  0.16, which is too old. You can also point to your own binary in *Settings*.
- A keyring: on Linux a Secret Service provider or KWallet (KDE and GNOME
  include one); macOS and Windows have one built in.
- macOS: to back up protected folders (Documents, Desktop, Mail, ...), give
  YABackup *Full Disk Access* in System Settings → Privacy & Security.
- Windows: files kept open by other programs may be skipped; YABackup does
  not use Volume Shadow Copy (`--use-fs-snapshot`), as that needs
  administrator rights.

## Run from source

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/yabackup                 # GUI
.venv/bin/yabackup list-jobs
.venv/bin/yabackup run-job <id>    # headless; this is what the timers call
```

To add YABackup to your application menu, copy `packaging/yabackup.desktop`
to `~/.local/share/applications/` and make sure `yabackup` is on your `PATH`.

## Build a self-contained installer

`packaging/build.py` builds a zip that needs nothing else installed: the app,
Python, Qt and restic are all inside. It builds for the OS and CPU it runs
on (PyInstaller cannot cross-compile), so build each platform on that
platform, or let GitHub Actions do it (below).

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]' pyinstaller
.venv/bin/python packaging/build.py                     # bundles restic 0.20.0
.venv/bin/python packaging/build.py --restic-version 0.20.0
.venv/bin/python packaging/build.py --restic-binary /path/to/restic
```

On Windows use `.venv\Scripts\python packaging\build.py`.

The script:

1. downloads the official restic release for this platform, checks it
   against the release's `SHA256SUMS` and caches it in `build/restic-cache/`;
2. renders the icons from `packaging/icons/yabackup.svg` with Qt (PNGs, plus
   `.icns` on macOS and `.ico` on Windows);
3. runs PyInstaller with `packaging/yabackup.spec` (one folder, windowed; a
   `YABackup.app` bundle on macOS). restic goes to `restic/restic[.exe]`
   inside the bundle, and all `yabackup` package data (guides, icons) is
   collected;
4. writes `dist/YABackup-<version>-<os>-<arch>.zip` (and a `.sha256` file)
   and prints its SHA256.

The zip holds the app, `INSTALL.txt`, the licences of YABackup and restic,
and install and uninstall scripts. They install for the current user only,
without admin rights, and never touch settings, history, keyring passwords
or backups:

| OS | Install | Goes to |
| --- | --- | --- |
| Linux | `./install.sh [--autostart \| --no-autostart] [FOLDER]` | the folder you choose (default `~/.local/opt/yabackup`), `~/.local/bin/yabackup`, menu entry and icons in `~/.local/share`, optional login entry in `~/.config/autostart` |
| macOS | double-click `install.command` | `~/Applications/YABackup.app` |
| Windows | double-click `install.cmd` | `%LOCALAPPDATA%\Programs\YABackup`, Start Menu (and optional desktop) shortcut |

The macOS app is only ad-hoc signed, so the first launch needs *Open Anyway*
in System Settings > Privacy & Security; `INSTALL.txt` explains this.

### In GitHub Actions

`.github/workflows/build.yml` builds Linux x86_64, macOS arm64, macOS x86_64
and Windows x86_64, smoke tests each zip (bundled restic, `list-jobs`, the GUI
starting offscreen, and on Linux and Windows the install and uninstall
scripts) and uploads the zips as artifacts. It runs on pull requests that change `packaging/`. Start it by hand (Actions > Build
installers > Run workflow, or `gh workflow run build.yml --ref <branch>`), or
push a `v*` tag: then the zips are also attached to a draft GitHub release.

## Tests

```bash
.venv/bin/python -m pytest
```

The integration and GUI tests use a real restic binary. They are skipped if
restic is not found. To point them at a specific binary, set
`YABACKUP_TEST_RESTIC=/path/to/restic`. The tests never touch your real
config, keyring, systemd units or LaunchAgents.

## Where things live

| What | Linux | macOS | Windows |
| --- | --- | --- | --- |
| Config (repos, jobs, settings) | `~/.config/yabackup/config.json` | `~/Library/Application Support/YABackup/config.json` | `%APPDATA%\YABackup\config.json` |
| Run history and log | `~/.local/share/yabackup/` | `~/Library/Application Support/YABackup/` | `%LOCALAPPDATA%\YABackup\` |
| Schedules | `~/.config/systemd/user/yabackup-<job id>.{service,timer}` | `~/Library/LaunchAgents/com.yabackup.job.<job id>.plist` | Task Scheduler, `\YABackup\<job id>` |
| Start on login | `~/.config/autostart/yabackup.desktop` | `~/Library/LaunchAgents/com.yabackup.app.plist` | `HKCU\...\CurrentVersion\Run`, value `YABackup` |
| Passwords and keys | system keyring, service `yabackup` | login Keychain | Credential Manager |

`YABACKUP_CONFIG_DIR` and `YABACKUP_DATA_DIR` override the config and data
folders.

## Layout

```
src/yabackup/
  restic/      engine: backends, command builder, JSON parser, process runner, client
  jobs.py      one backup run: backup, then retention, then check, then history
  scheduler/   systemd timers, launchd agents, Task Scheduler (one interface)
  system.py    platform checks, how to start YABackup itself, bundled restic
  config.py, history.py, secrets.py, models.py
  ui/          PySide6 pages, dialogs, background tasks
  ui/theme.py  design tokens, the app-wide stylesheet and themed icons
  ui/icons/    line icons from Lucide (ISC licence, see LICENSE-lucide.txt)
```
