# CipherBox

A minimal desktop tool for encrypting and decrypting files, folders and text with a
password and an optional key file. Built with PyQt6 on the pyqt6-desktop-scaffold-v2
kit (tier M).

## Quick start

Requires Python 3.10 or newer. The first run creates a local `.venv` and installs the
dependencies (needs internet once); later runs start immediately. If `requirements.txt`
changes in a new version, the next run installs the difference automatically.

- Windows: double-click `run.bat`
- Linux and macOS: `sh run.sh` (or `./run.sh`)
- Any system: `python run.py`

Add file or folder paths after the command to queue them, for example
`python run.py report.pdf photos/`.

## Features

**Encryption**

- Files, whole folders, and text (as a portable `cbx1:` token)
- AES-256-GCM authenticated encryption; scrypt key derivation (N=2^17, r=8, p=1,
  about 128 MiB, random 16-byte salt per file)
- Optional key file as a second factor, mixed into the key derivation
- Streaming in 1 MiB chunks: memory use does not grow with the size of the data
- Folders are archived and encrypted on the fly; no plaintext archive touches the disk
- Tamper detection: modified, reordered, truncated or extended data is rejected
- Output is written to a temporary `.part` name and renamed only after full success
- Safe extraction: unsafe paths, links and special entries in an archive are rejected;
  an existing folder is never overwritten
- Files from version 1 of this tool can still be decrypted

**Everyday use**

- Batch mode: queue many files and folders; each shows its own status and progress.
  Items run one after another (each key derivation needs about 128 MiB), a failure does
  not stop the rest, and Cancel stops the whole batch. Outputs go next to each source or
  into one chosen folder; name clashes get a " (2)" suffix.
- Verify after encrypting (Settings, on by default): the written file is read back and
  every chunk is authenticated before it is renamed to its final name.
- Passphrase generator: random words from the 2048-word BIP-39 English list (6 words is
  about 66 bits). Key file generator: 64 random bytes, never overwrites an existing file.
- Password strength meter (zxcvbn) with a rule: encrypting needs a "Good" or "Strong"
  password. Decrypting accepts any password.
- Auto-lock (Settings, 5 minutes by default): clears passwords and decrypted text after
  inactivity, and never interrupts a running job.
- Right-click menu entries (Settings): Windows (per-user registry keys) and Linux
  (desktop entry with a .cbx type, Nautilus script, KDE service menu).
- Drag and drop; paths can also be given on the command line.

## Manual run and tests

    pip install -r requirements.txt
    PYTHONPATH=src python -m cipherbox [paths]          # Windows PowerShell: $env:PYTHONPATH = "src"

    pip install -r requirements-dev.txt
    QT_QPA_PLATFORM=offscreen python -m pytest          # Windows PowerShell: $env:QT_QPA_PLATFORM = "offscreen"

You can also `pip install .` and run `cipherbox`.

## Layout

    run.py, run.bat, run.sh   one-step launchers
    launch.pyw                starts the source checkout without a console (right-click menu)
    src/cipherbox/
      core/crypto.py          format and logic for files, folders, key files, text, verify
      core/generate.py        key file and passphrase generators (core/wordlist.txt)
      core/strength.py        password strength estimate
      core/integration.py     right-click menu entries (Windows, Linux)
      core/util.py            small helpers
      ui/                     kit modules (theme, frameless window, widgets, workers, ...)
      ui/pages.py             Encrypt and Decrypt pages (batch queue)
      ui/queue_view.py        queue list with per-item status
      ui/text_page.py         Text page
      ui/settings_page.py     Settings page
      ui/keyfile_row.py       optional key file selector and creator
      ui/passphrase_dialog.py passphrase generator dialog
      ui/strength_meter.py    strength indicator
      ui/autolock.py          inactivity timer
      ui/main_window.py       window and navigation
      app.py                  entry point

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
- The strength meter is a heuristic. It rejects common and guessable passwords, but it
  cannot prove that a password is safe. The core still enforces a minimum length of 8.
  Only the first 72 characters are assessed.
- A key file is only as secret as you keep it. Its whole content is hashed, so any change
  to the file, even one byte, makes decryption impossible. Keep a safe copy.
- Verification reads the file back through the operating system, which may serve it from
  its cache. It detects errors in this program and in the write path, not necessarily
  faults on the physical disk. Verification reuses the key that was just derived, so it
  adds the time to read the file again but no extra key derivation.
- Batch mode derives a fresh key for every file (about one second each), on purpose.
- File size, the encrypted file's name and whether a key file is needed are not hidden.
  For folders, names and structure are inside the encryption; the total size is not.
- Folder archives skip symbolic links and special files (a notice is shown). Permissions
  and modification times are kept; owners and groups are not. Nothing is compressed.
- Text mode works in memory and is limited to 16 MiB.
- Python strings are immutable, so the password cannot be reliably wiped from memory
  after use. Fields are cleared after a successful run and by auto-lock. Decrypted text
  copied from the Text page is removed from the clipboard after 15 seconds.
- Auto-lock clears fields; it does not hide the window or protect an unlocked computer.
- Key derivation (about one second) cannot be interrupted; a cancel request takes
  effect right after it.
- Right-click menu: Windows entries and Linux file-manager entries are covered by unit
  tests that check what is written, but they have not been tried on real desktops.
  macOS is not supported. Selecting several files in Windows Explorer starts one window
  per file, because that is how static context-menu verbs work.
- This tool has not had an independent security review. Do not rely on it as the only
  protection for data where a failure would be severe.

## Credits and license

The passphrase word list is the BIP-39 English list, taken from the MIT-licensed
`mnemonic` package. Password strength uses `zxcvbn`.

PyQt6 is licensed under GPLv3 or a commercial license. If you distribute this program,
license it as GPL-3.0-or-later (as set in pyproject.toml) and add a LICENSE file, or
port it to PySide6 (LGPL); the scaffold's architecture notes list the required changes.
