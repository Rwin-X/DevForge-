# Hub

A small desktop app that turns your computer into a file hub for your local network.
Anyone on the same network opens the link (or scans the QR code) in a browser and can
upload and download files. No accounts, no cloud, no extra server software.

![Hub dashboard](docs/screenshots/hub.png)

## Quick start

**Ready-to-run (Linux x86-64):**

    chmod +x bin/Hub-linux-x86_64
    ./bin/Hub-linux-x86_64

It is a single self-contained file: no Python or Qt install needed. It was built on Ubuntu 24.04,
so it needs a glibc at least that new. On older systems, or on Windows and macOS, build your own
executable in one command (see [Build an executable](#build-an-executable)) or run from source.

**From source (any OS):**

    pip install -r requirements.txt
    python -m lanhub

Then open the **Hub** page, switch sharing on, and give people the link shown there.
Files are stored in `~/HubShare` (change it in Settings).

If other devices cannot connect, allow the app through your firewall for private networks.
On Linux with ufw: `sudo ufw allow 8765/tcp`.

## What it looks like

### On your computer

| Files | Activity |
| --- | --- |
| ![Files](docs/screenshots/files.png) | ![Activity](docs/screenshots/activity.png) |

![Settings](docs/screenshots/settings.png)

- **Hub:** on/off switch, copyable link, QR code, connected devices, live throughput. With several network
  adapters (for example a hotspot), one button switches the address.
- **Files:** search, sort, right-click menu, copy link, save a copy, delete. Drop files anywhere on the window to add them.
- **Activity:** live log of uploads, downloads and failed sign-ins.
- **Settings:** folder, port, upload/download/delete permissions, PIN, upload size limit. Changes apply immediately.

### In the browser

| Desktop | Phone |
| --- | --- |
| ![Browser page](docs/screenshots/web.png) | ![Browser page on a phone](docs/screenshots/web-mobile.png) |

With a PIN set, visitors see this first:

![PIN screen](docs/screenshots/web-pin.png)

The page needs no internet access: everything is served by the app itself.

## Build an executable

PyInstaller builds for the OS it runs on, so build on the system you want to run on.

| System | Command | Output |
| --- | --- | --- |
| Windows | `build_windows.bat` | `dist\Hub.exe` |
| Linux / macOS | `./build.sh` | `dist/Hub` |

The GitHub Actions workflow in `.github/workflows/build.yml` builds all three and uploads them as artifacts
(Actions tab, Run workflow).

## Security model

The hub speaks plain HTTP on your LAN, so treat it as a convenience for networks you trust.

- Optional PIN, stored only as an scrypt hash. Five wrong tries lock that client out for a minute.
- Sessions use an HttpOnly, SameSite=Strict cookie and end when the PIN changes or sharing stops.
- Host-header allow-list (DNS rebinding) and Origin check on uploads, logins and deletes.
- File names are sanitized to one path component; symlinks are never served; uploads land in a
  temporary file and are renamed into place atomically, with a free-space reserve.
- Files are always sent as downloads with `nosniff`, and the page uses a nonce-based CSP,
  so an uploaded HTML file cannot run in the hub's origin.
- Deleting from the browser is off by default.

## Layout

    lanhub/core   Qt-free: storage, activity log, auth, HTTP server, browser page
    lanhub/ui     theme, widgets, AppModel (signals), pages (Hub, Files, Activity, Settings)
    tests         pytest: core over real HTTP, model and pages with pytest-qt
    tools         screenshots.py regenerates docs/screenshots with real traffic
    bin           prebuilt Linux executable

    pip install pytest pytest-qt && python -m pytest
