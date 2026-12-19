# cryptx

Fast, fully command-line authenticated encryption for **files, folders, pipes and text**.
Two well-known ciphers, a password mode, an RSA hybrid mode, and an encrypted key vault -
with a single dependency ([`cryptography`](https://cryptography.io)).

[فارسی / Persian README](README.fa.md)

## Features

- **Two ciphers**: AES-256-GCM (default, hardware-accelerated) and ChaCha20-Poly1305 (`-c chacha`)
- **Three ways to protect data**
  - password -> **scrypt** (N=2^17, r=8, p=1)
  - 256-bit symmetric key (saved in the vault or a key file) -> per-file subkey via HKDF-SHA256
  - **RSA-OAEP hybrid** (SHA-256): encrypt to a public key, decrypt with the private key
- **Streaming**: 1 MiB chunks, constant memory, hundreds of MiB/s; works on multi-GB files and pipes
- **Tamper-proof**: every chunk is authenticated; reordering, truncation, extension and header edits are detected
- **Encrypted key vault**: all keys (and their names) stored in one AES-256-GCM file protected by a master password
- **Safe by default**: atomic output (no partial plaintext on a wrong password), refuses to overwrite, no secrets on the command line
- Folders (auto tar.gz), stdin/stdout, base64 text tokens, `info`, `hash`, `genpass`

## Install

```bash
pip install .            # from a clone; installs the `cryptx` command
# or run without installing:
pip install cryptography && PYTHONPATH=src python -m cryptx --help
```

Python 3.9+. Linux, macOS, Windows.

### Single file (no install)

`cryptx_standalone.py` in the repo root is the whole tool in one file - copy it anywhere:

```bash
pip install cryptography
python cryptx_standalone.py --help
python cryptx_standalone.py enc secret.pdf
```

It is generated from `src/cryptx/` by `python packaging/make_single_file.py` (CI fails if it is stale). Edit `src/`, then regenerate.

### Standalone executables (no Python needed)

- **Windows**: double-click `build_windows.bat` (needs Python 3.9+ once) -> `dist\cryptx.exe`
- **All platforms**: push a tag like `v1.0.0`; the *Build binaries* workflow attaches Linux, macOS and Windows executables to the GitHub Release.
- Manual: `pip install . pyinstaller && pyinstaller --onefile --name cryptx packaging/entry.py`

Unsigned binaries trigger a SmartScreen / Gatekeeper warning on first run.

## Quick start

```bash
cryptx enc secret.pdf                 # asks for a password -> secret.pdf.cryx
cryptx dec secret.pdf.cryx            # -> secret.pdf

cryptx enc photos/                    # folder -> photos.tar.gz.cryx
cryptx enc -c chacha -f big.iso       # ChaCha20-Poly1305
cryptx enc --rm notes.txt             # delete the source after success

cryptx enc -t "meet at 9"             # prints a base64 token
cryptx dec -t "Q1JZWAEB..."           # -> meet at 9

tar c project | cryptx enc - -o project.tar.cryx     # pipes
cryptx dec project.tar.cryx -o - | tar x
```

### Saved keys

```bash
cryptx keys gen work                  # 256-bit key (creates the vault on first use)
cryptx enc -k work report.docx
cryptx dec -k work report.docx.cryx

cryptx keys gen alice -t rsa -b 3072  # RSA keypair
cryptx keys export alice --public -o alice.pub.pem   # share this
cryptx enc -K alice.pub.pem contract.pdf             # anyone can encrypt for Alice
cryptx dec -k alice contract.pdf.cryx                # only Alice can decrypt

cryptx keys import bob bob.pub.pem    # save a friend's public key
cryptx enc -k bob letter.txt

cryptx keys list | show | export | import | delete | passwd | path
```

The vault lives at `~/.cryptx/vault.cryx` (override with `CRYPTX_HOME`).
**Back it up and remember the master password - there is no recovery.**

### Other tools

```bash
cryptx info file.cryx                 # cipher, mode, KDF params (no key needed)
cryptx hash -a blake2b file           # sha256 | sha512 | sha3-256 | blake2b
cryptx genpass -l 28 -n 3             # strong random passwords
```

### Options

| Option | Meaning |
|---|---|
| `-p` | password prompt (default) |
| `-P FILE` | read password from file |
| `-k NAME` | key saved in the vault (symmetric, RSA or public) |
| `-K FILE` | key file: 32-byte key (raw / hex / base64) or RSA PEM |
| `-c aes\|chacha` | cipher (encrypt only) |
| `-a` | base64 output |
| `-o FILE` | output path (`-` = stdout) |
| `-f` | overwrite existing output |
| `--rm` | delete source after success (plain delete, not a secure wipe) |
| `-q` | quiet |

### Environment variables (automation / CI)

`CRYPTX_PASSWORD` (file password), `CRYPTX_MASTER_PASSWORD` (vault), `CRYPTX_HOME` (vault dir).
Environment variables can leak to child processes; prefer prompts on shared machines.

## Security design

| Part | Choice |
|---|---|
| AEAD | AES-256-GCM / ChaCha20-Poly1305, 128-bit tags |
| Password KDF | scrypt, N=2^17, r=8, p=1, 128-bit random salt; params stored in the header, bounded on read |
| Key mode | per-file subkey = HKDF-SHA256(key, random 128-bit salt) so a long-lived key never reuses nonces across files |
| RSA mode | random 256-bit file key wrapped with RSA-OAEP (SHA-256); RSA 2048/3072/4096 |
| Streaming | STREAM construction: nonce = 64-bit random prefix + 32-bit counter; header + "final chunk" flag are authenticated data |
| Vault | scrypt -> AES-256-GCM over the whole JSON; written atomically, mode 0600 |

Notes and limits:

- Decrypting **to a file** is atomic: nothing is left behind if authentication fails. Decrypting **to stdout** releases each chunk only after that chunk is authenticated, but earlier chunks have already been printed if a later one fails.
- `--armor` / `--text` hold the data in memory; use binary mode for big files.
- Metadata that is not hidden: file size (approximately), cipher, mode, KDF parameters.
- `--rm` is a normal delete; on SSDs and journaling file systems a secure wipe cannot be guaranteed by software.
- This tool has not had an independent security audit. It uses only vetted primitives from `cryptography`, but review it before protecting anything critical.

## Use as a library

```python
import io
from cryptx import core

key = core.generate_sym_key()
out = io.BytesIO()
core.encrypt_stream(io.BytesIO(b"hello"), out, algo=core.CIPHER_CHACHA, key=key)
plain = io.BytesIO()
core.decrypt_stream(io.BytesIO(out.getvalue()), plain, key=key)
```

## Development

```bash
pip install -e ".[dev]"
pytest -q
```

## File format

```
"CRYX" | ver | cipher | mode | chunk_log2 | nonce_prefix(8) | mode-specific header | chunks...
mode 0: salt(16)    mode 1: log2N r p salt(16)    mode 2: u16 len + RSA-OAEP(file key)
chunk i = AEAD(nonce_prefix || i, plaintext, aad = header || final_flag) + 16-byte tag
```

## License

MIT
