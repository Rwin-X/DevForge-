# AutoFlow

Folder dashboard and rule-based file automation for desktop, built with PyQt6.

## Screenshots

![Dashboard](docs/dashboard.png)
![Files](docs/files.png)
![Rules](docs/rules.png)

## Features

- Dashboard: file count, size, categories, largest files
- Search, type filter, duplicate finder; drag a folder onto the window to open it
- Convert images, CSV/JSON, and audio/video (needs ffmpeg)
- Batch rename, change extension, organize, zip, safe trash, undo
- Rules with preview, watch mode and headless runs

## Install and run

Python 3.11+. ffmpeg in PATH is optional (audio/video only).

    pip install -r requirements.txt
    python run.py

## Scheduled runs

`--once` applies the rules last saved in the window, then exits.

    python run.py --once

Windows Task Scheduler, every 15 minutes (use your own paths):

    schtasks /Create /SC MINUTE /MO 15 /TN AutoFlow /TR "python C:\path\to\run.py --once"

## License

GPL-3.0 (required by PyQt6).
