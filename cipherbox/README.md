# CipherBox

A minimal desktop tool for encrypting and decrypting files, folders and text with a
password and an optional key file. Built with PyQt6 on the pyqt6-desktop-scaffold-v2
kit (tier M).

## Features

- Files, whole folders, and text (as a portable `cbx1:` token)
- AES-256-GCM authenticated encryption
- scrypt key derivation (N=2^17, r=8, p=1, about 128 MiB, random 16-byte salt per file)
- Optional key file as a second factor, mixed into the key derivation
- Streaming in 1 MiB chunks: memory use does not grow with the size of the data
- Folders are archived and encrypted on the fly; no plaintext archive touches the disk
- Tamper detection: modified, reordered, truncated or extended data is rejected
- Output is written to a temporary `.part` name and renamed only after full success
- Safe extraction: unsafe paths, links and special entries in an archive are rejected;
  an existing folder is never overwritten
- Background worker with real progress, and cancel
- Drag and drop, or pass a file or folder on the command line
- Files from version 1 of this tool can still be decrypted

## Quick start

Requires Python 3.10 or newer. The first run creates a local `.venv` and installs the
dependencies (needs internet once); later runs start immediately.

- Windows: double-click `run.bat`
- Linux and macOS: `sh run.sh` (or `./run.sh`)
- Any system: `python run.py`

Add a file or folder path after the command to preselect it, for example
`python run.py report.pdf`.

## Manual run

    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    PYTHONPATH=src python -m cipherbox [optional file or folder path]

Or install it: `pip install .` then run `cipherbox`.

## Tests

    pip install -r requirements-dev.txt
    QT_QPA_PLATFORM=offscreen python -m pytest

## Layout

    src/cipherbox/
      core/crypto.py      format and logic for files, folders, key files, text; no Qt imports
      core/util.py        small helpers
      ui/                 kit modules (theme, frameless window, widgets, workers, ...)
      ui/pages.py         Encrypt and Decrypt pages
      ui/text_page.py     Text page
      ui/keyfile_row.py   optional key file selector
      ui/main_window.py   window and navigation
      app.py              entry point

## File format (version 2)

    4   magic "CBX1"
    1   version (1 or 2)
    1   kdf id (1 = scrypt)
    3   scrypt log2(N), r, p
    16  salt
    8   nonce prefix
    4   chunk size (big-endian)
    1   kind: 0 = file, 1 = folder (tar stream)      [version 2]
    1   flags: bit 0 = key file required             [version 2]
    ... chunks: ciphertext + 16-byte GCM tag; nonce = prefix || 32-bit counter;
        associated data = whole header || final-chunk flag

A text token is `cbx1:` followed by the URL-safe base64 of a complete file of kind 0.

## Security notes and limits

- There is no recovery. If the password (or the key file, when used) is lost, the data is lost.
- Strength depends on the password. Use a long passphrase; the minimum accepted length is 8.
- A key file is only as secret as you keep it. Its whole content is hashed, so any change
  to the file, even one byte, makes decryption impossible. Keep a safe copy.
- File size, the encrypted file's name and whether a key file is needed are not hidden.
  For folders, names and structure are inside the encryption; the total size is not.
- Folder archives skip symbolic links and special files (a notice is shown). Permissions
  and modification times are kept; owners and groups are not. Nothing is compressed.
- Text mode works in memory and is limited to 16 MiB.
- Python strings are immutable, so the password cannot be reliably wiped from memory
  after use. The input fields are cleared after a successful run. Decrypted text copied
  from the Text page is removed from the clipboard after 15 seconds.
- Key derivation (about one second) cannot be interrupted; a cancel request takes
  effect right after it.
- This tool has not had an independent security review. Do not rely on it as the only
  protection for data where a failure would be severe.

## License

PyQt6 is licensed under GPLv3 or a commercial license. If you distribute this program,
license it as GPL-3.0-or-later (as set in pyproject.toml) and add a LICENSE file, or
port it to PySide6 (LGPL); the scaffold's architecture notes list the required changes.
