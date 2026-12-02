"""Tests for folders, key files, text tokens and v1 compatibility. No Qt, no display."""

import io
import os
import struct
import tarfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from cipherbox.core import crypto
from cipherbox.core.crypto import (
    AuthenticationError,
    CryptoError,
    FileAccessError,
    InvalidFormatError,
    KdfParams,
    KeyFileError,
    decode_token,
    decrypt_path,
    decrypt_text,
    encrypt_path,
    encrypt_text,
    inspect,
)

FAST = KdfParams(log_n=10, r=8, p=1)
PASSWORD = "correct horse battery"


def snapshot(root: Path) -> dict:
    result = {}
    for path in sorted(root.rglob("*")):
        result[path.relative_to(root).as_posix()] = None if path.is_dir() else path.read_bytes()
    return result


def make_tree(root: Path) -> Path:
    root.mkdir()
    (root / "a.txt").write_bytes(b"alpha")
    (root / "empty.bin").write_bytes(b"")
    (root / "sub" / "deeper").mkdir(parents=True)
    (root / "sub" / "deeper" / "blob.bin").write_bytes(os.urandom(5000))
    (root / "sub" / "caf\u00e9 \u4f60\u597d.txt").write_bytes(b"unicode name")
    (root / "empty_dir").mkdir()
    return root


def craft_archive(tmp_path: Path, members, name="crafted.cbx") -> Path:
    """Build a valid encrypted archive whose tar content is chosen by the test."""
    target = tmp_path / name

    def feed(sealer):
        with tarfile.open(fileobj=sealer, mode="w|") as tar:
            for info, payload in members:
                tar.addfile(info, io.BytesIO(payload) if payload is not None else None)

    with open(target, "wb") as out:
        crypto._encrypt_stream(
            out, feed, PASSWORD, None, crypto.KIND_FOLDER, FAST, 1024,
            lambda f, m: None, lambda: None,
        )
    return target


def file_member(name: str, payload: bytes):
    info = tarfile.TarInfo(name)
    info.size = len(payload)
    return info, payload


# ---------------------------------------------------------------------- folders


@pytest.mark.parametrize("chunk_size", [1024, crypto.DEFAULT_CHUNK_SIZE])
def test_folder_roundtrip(tmp_path, chunk_size):
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "docs.cbx", PASSWORD, params=FAST, chunk_size=chunk_size)
    header = inspect(enc)
    assert header is not None and header.kind == crypto.KIND_FOLDER
    restored = decrypt_path(enc, tmp_path / "restored", PASSWORD)
    assert snapshot(restored) == snapshot(tree)
    assert not list(tmp_path.glob("*.part"))


def test_empty_folder_roundtrip(tmp_path):
    (tmp_path / "nothing").mkdir()
    enc = encrypt_path(tmp_path / "nothing", tmp_path / "n.cbx", PASSWORD, params=FAST)
    restored = decrypt_path(enc, tmp_path / "back", PASSWORD)
    assert restored.is_dir() and list(restored.iterdir()) == []


def test_folder_ciphertext_hides_names(tmp_path):
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "docs.cbx", PASSWORD, params=FAST)
    blob = enc.read_bytes()
    assert b"blob.bin" not in blob and b"alpha" not in blob


def test_folder_decrypt_never_overwrites_existing(tmp_path):
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "docs.cbx", PASSWORD, params=FAST)
    existing = tmp_path / "taken"
    existing.mkdir()
    (existing / "keep.txt").write_bytes(b"mine")
    with pytest.raises(FileAccessError, match="already exists"):
        decrypt_path(enc, existing, PASSWORD, overwrite=True)
    assert (existing / "keep.txt").read_bytes() == b"mine"


def test_folder_output_inside_source_rejected(tmp_path):
    tree = make_tree(tmp_path / "docs")
    with pytest.raises(FileAccessError, match="outside"):
        encrypt_path(tree, tree / "inside.cbx", PASSWORD, params=FAST)


def test_symlinks_are_skipped_with_a_warning(tmp_path):
    tree = make_tree(tmp_path / "docs")
    try:
        os.symlink(tree / "a.txt", tree / "link")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available")
    warnings = []
    enc = encrypt_path(tree, tmp_path / "d.cbx", PASSWORD, params=FAST, warn=warnings.append)
    assert warnings and "symbolic link" in warnings[0]
    restored = decrypt_path(enc, tmp_path / "back", PASSWORD)
    assert "link" not in snapshot(restored)


def test_folder_tamper_leaves_no_output(tmp_path):
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "docs.cbx", PASSWORD, params=FAST, chunk_size=1024)
    blob = bytearray(enc.read_bytes())
    blob[-5] ^= 0x01  # last chunk
    enc.write_bytes(bytes(blob))
    with pytest.raises(AuthenticationError):
        decrypt_path(enc, tmp_path / "out", PASSWORD)
    assert not (tmp_path / "out").exists()
    assert not (tmp_path / "out.part").exists()


def test_folder_truncation_leaves_no_output(tmp_path):
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "docs.cbx", PASSWORD, params=FAST, chunk_size=1024)
    enc.write_bytes(enc.read_bytes()[: crypto.HEADER_SIZE + 2 * (1024 + crypto.TAG_SIZE)])
    with pytest.raises(AuthenticationError):
        decrypt_path(enc, tmp_path / "out", PASSWORD)
    assert not (tmp_path / "out").exists() and not (tmp_path / "out.part").exists()


@pytest.mark.parametrize("name", ["../evil.txt", "/abs/evil.txt", "ok/../../evil.txt"])
def test_unsafe_archive_paths_rejected(tmp_path, name):
    arc = craft_archive(tmp_path, [file_member(name, b"owned")])
    with pytest.raises(InvalidFormatError, match="unsafe"):
        decrypt_path(arc, tmp_path / "out", PASSWORD)
    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path / "out").exists() and not (tmp_path / "out.part").exists()


def test_unsupported_archive_entry_rejected(tmp_path):
    link = tarfile.TarInfo("link")
    link.type = tarfile.SYMTYPE
    link.linkname = "/etc/passwd"
    arc = craft_archive(tmp_path, [(link, None)])
    with pytest.raises(InvalidFormatError, match="unsupported"):
        decrypt_path(arc, tmp_path / "out", PASSWORD)
    assert not (tmp_path / "out").exists()


def test_crafted_archive_with_safe_names_extracts(tmp_path):
    arc = craft_archive(tmp_path, [file_member("dir/file.txt", b"fine")])
    restored = decrypt_path(arc, tmp_path / "out", PASSWORD)
    assert (restored / "dir" / "file.txt").read_bytes() == b"fine"


def test_folder_cancel_removes_partial_output(tmp_path):
    tree = make_tree(tmp_path / "docs")
    calls = {"n": 0}

    class Stop(Exception):
        pass

    def check():
        calls["n"] += 1
        if calls["n"] > 4:
            raise Stop

    with pytest.raises(Stop):
        encrypt_path(tree, tmp_path / "d.cbx", PASSWORD, params=FAST, chunk_size=1024, check=check)
    assert not (tmp_path / "d.cbx").exists() and not (tmp_path / "d.cbx.part").exists()

    enc = encrypt_path(tree, tmp_path / "ok.cbx", PASSWORD, params=FAST, chunk_size=1024)
    calls["n"] = 0
    with pytest.raises(Stop):
        decrypt_path(enc, tmp_path / "out", PASSWORD, check=check)
    assert not (tmp_path / "out").exists() and not (tmp_path / "out.part").exists()


def test_stale_part_directory_is_not_deleted(tmp_path):
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "docs.cbx", PASSWORD, params=FAST)
    precious = tmp_path / "out.part"
    precious.mkdir()
    (precious / "mine.txt").write_bytes(b"user data")
    with pytest.raises(FileAccessError, match="out.part"):
        decrypt_path(enc, tmp_path / "out", PASSWORD)
    assert (precious / "mine.txt").read_bytes() == b"user data"


def test_folder_progress_is_monotonic(tmp_path):
    tree = make_tree(tmp_path / "docs")
    seen = []
    encrypt_path(tree, tmp_path / "d.cbx", PASSWORD, params=FAST, chunk_size=1024,
                 progress=lambda f, m: seen.append(f))
    assert seen == sorted(seen) and seen[-1] == pytest.approx(1.0)


# --------------------------------------------------------------------- key files


def test_keyfile_roundtrip_and_requirements(tmp_path):
    key = tmp_path / "key.bin"
    key.write_bytes(os.urandom(64))
    src = tmp_path / "a.txt"
    src.write_bytes(b"top secret")
    enc = encrypt_path(src, tmp_path / "a.txt.cbx", PASSWORD, keyfile=key, params=FAST)
    header = inspect(enc)
    assert header is not None and header.needs_keyfile

    assert decrypt_path(enc, tmp_path / "ok.txt", PASSWORD, keyfile=key).read_bytes() == b"top secret"

    with pytest.raises(KeyFileError, match="requires a key file"):
        decrypt_path(enc, tmp_path / "x1", PASSWORD)

    other = tmp_path / "other.bin"
    other.write_bytes(os.urandom(64))
    with pytest.raises(AuthenticationError, match="password or key file"):
        decrypt_path(enc, tmp_path / "x2", PASSWORD, keyfile=other)
    assert not (tmp_path / "x2").exists()


def test_keyfile_not_needed_is_reported(tmp_path):
    key = tmp_path / "key.bin"
    key.write_bytes(b"k" * 32)
    src = tmp_path / "a.txt"
    src.write_bytes(b"x")
    enc = encrypt_path(src, tmp_path / "a.cbx", PASSWORD, params=FAST)
    with pytest.raises(KeyFileError, match="not encrypted with a key file"):
        decrypt_path(enc, tmp_path / "out", PASSWORD, keyfile=key)


def test_keyfile_errors(tmp_path):
    src = tmp_path / "a.txt"
    src.write_bytes(b"x")
    empty = tmp_path / "empty.key"
    empty.write_bytes(b"")
    with pytest.raises(KeyFileError, match="empty"):
        encrypt_path(src, tmp_path / "a.cbx", PASSWORD, keyfile=empty, params=FAST)
    with pytest.raises(FileAccessError, match="key file"):
        encrypt_path(src, tmp_path / "a.cbx", PASSWORD, keyfile=tmp_path / "missing", params=FAST)
    assert not (tmp_path / "a.cbx").exists()


def test_keyfile_changes_the_derived_key():
    salt = b"s" * 16
    plain = crypto.derive_key(PASSWORD, salt, FAST)
    with_key = crypto.derive_key(PASSWORD, salt, FAST, b"k" * 32)
    other_key = crypto.derive_key(PASSWORD, salt, FAST, b"j" * 32)
    assert len({plain, with_key, other_key}) == 3


def test_folder_with_keyfile(tmp_path):
    key = tmp_path / "key.bin"
    key.write_bytes(os.urandom(32))
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "docs.cbx", PASSWORD, keyfile=key, params=FAST)
    restored = decrypt_path(enc, tmp_path / "back", PASSWORD, keyfile=key)
    assert snapshot(restored) == snapshot(tree)


# --------------------------------------------------------------------- inspect / v1


def test_inspect(tmp_path):
    src = tmp_path / "a.txt"
    src.write_bytes(b"x")
    enc = encrypt_path(src, tmp_path / "a.cbx", PASSWORD, params=FAST)
    header = inspect(enc)
    assert header.kind == crypto.KIND_FILE and not header.needs_keyfile
    assert inspect(src) is None
    assert inspect(tmp_path / "missing") is None


def make_v1(path: Path, data: bytes, password: str, chunk: int = 1024) -> None:
    salt, prefix = os.urandom(16), os.urandom(8)
    header = struct.pack(">4sBBBBB16s8sI", b"CBX1", 1, 1, FAST.log_n, FAST.r, FAST.p, salt, prefix, chunk)
    aead = AESGCM(crypto.derive_key(password, salt, FAST))
    pieces = [data[i : i + chunk] for i in range(0, len(data), chunk)] or [b""]
    out = bytearray(header)
    for index, piece in enumerate(pieces):
        final = index == len(pieces) - 1
        out += aead.encrypt(prefix + index.to_bytes(4, "big"), piece, header + (b"\x01" if final else b"\x00"))
    path.write_bytes(bytes(out))


@pytest.mark.parametrize("size", [0, 10, 1024, 3000])
def test_version_1_files_still_decrypt(tmp_path, size):
    data = os.urandom(size)
    old = tmp_path / "old.cbx"
    make_v1(old, data, PASSWORD)
    assert inspect(old).kind == crypto.KIND_FILE
    assert decrypt_path(old, tmp_path / "old.out", PASSWORD).read_bytes() == data


# -------------------------------------------------------------------------- text


def test_text_roundtrip_and_token_shape():
    text = "line one\nline two \u00e9\u4f60\u597d"
    token = encrypt_text(text, PASSWORD, params=FAST)
    assert token.startswith("cbx1:") and "\n" not in token
    assert decrypt_text(token, PASSWORD) == text


def test_text_tokens_are_randomized():
    assert encrypt_text("same", PASSWORD, params=FAST) != encrypt_text("same", PASSWORD, params=FAST)


def test_text_token_survives_whitespace_wrapping():
    token = encrypt_text("wrapped", PASSWORD, params=FAST)
    wrapped = "\n".join(token[i : i + 20] for i in range(0, len(token), 20))
    assert decrypt_text("  " + wrapped + "\n", PASSWORD) == "wrapped"


def test_text_wrong_password_and_damage():
    token = encrypt_text("secret", PASSWORD, params=FAST)
    with pytest.raises(AuthenticationError, match="Wrong password"):
        decrypt_text(token, "another password")
    damaged = token[:-6] + ("AAAAAA" if not token.endswith("AAAAAA") else "BBBBBB")
    with pytest.raises(CryptoError):
        decrypt_text(damaged, PASSWORD)
    with pytest.raises(InvalidFormatError, match="not a CipherBox token"):
        decrypt_text("hello world", PASSWORD)
    with pytest.raises(InvalidFormatError):
        decode_token("cbx1:!!!")


def test_text_rejects_folder_data(tmp_path):
    tree = make_tree(tmp_path / "docs")
    enc = encrypt_path(tree, tmp_path / "d.cbx", PASSWORD, params=FAST)
    token = crypto.encode_token(enc.read_bytes())
    with pytest.raises(InvalidFormatError, match="folder"):
        decrypt_text(token, PASSWORD)


def test_text_with_keyfile(tmp_path):
    key = tmp_path / "k"
    key.write_bytes(os.urandom(32))
    token = encrypt_text("data", PASSWORD, keyfile=key, params=FAST)
    assert decrypt_text(token, PASSWORD, keyfile=key) == "data"
    with pytest.raises(KeyFileError):
        decrypt_text(token, PASSWORD)


def test_text_size_limit_and_weak_password(monkeypatch):
    monkeypatch.setattr(crypto, "MAX_TEXT_BYTES", 100)
    with pytest.raises(CryptoError, match="too large"):
        encrypt_text("x" * 200, PASSWORD, params=FAST)
    with pytest.raises(crypto.WeakPasswordError):
        encrypt_text("x", "short", params=FAST)
    with pytest.raises(crypto.WeakPasswordError):
        decrypt_text("cbx1:AAAA", "")
