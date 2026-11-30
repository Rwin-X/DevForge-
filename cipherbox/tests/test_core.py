"""Tests for the pure core. No Qt, no display."""

import os
from pathlib import Path

import pytest

from cipherbox.core import crypto
from cipherbox.core.crypto import (
    AuthenticationError,
    FileAccessError,
    InvalidFormatError,
    KdfParams,
    WeakPasswordError,
    decrypt_file,
    default_output_path,
    encrypt_file,
    is_cipherbox_file,
)
from cipherbox.core.util import human_size

FAST = KdfParams(log_n=10, r=8, p=1)  # cheap parameters so the suite runs quickly
PASSWORD = "correct horse battery"


def write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def roundtrip(tmp_path, data: bytes, chunk_size: int = 1024):
    src = write(tmp_path / "plain.bin", data)
    enc = encrypt_file(src, tmp_path / "plain.bin.cbx", PASSWORD, params=FAST, chunk_size=chunk_size)
    dec = decrypt_file(enc, tmp_path / "restored.bin", PASSWORD)
    return enc, dec


@pytest.mark.parametrize("size", [0, 1, 1023, 1024, 1025, 4096, 10_000])
def test_roundtrip_sizes(tmp_path, size):
    data = os.urandom(size)
    enc, dec = roundtrip(tmp_path, data)
    assert dec.read_bytes() == data
    assert is_cipherbox_file(enc)


def test_ciphertext_hides_plaintext_and_is_randomized(tmp_path):
    data = b"A" * 5000
    src = write(tmp_path / "a.txt", data)
    one = encrypt_file(src, tmp_path / "one.cbx", PASSWORD, params=FAST, chunk_size=1024)
    two = encrypt_file(src, tmp_path / "two.cbx", PASSWORD, params=FAST, chunk_size=1024)
    assert b"AAAAAAAA" not in one.read_bytes()
    assert one.read_bytes() != two.read_bytes()  # fresh salt and nonce prefix each time


def test_wrong_password(tmp_path):
    enc, _ = roundtrip(tmp_path, b"secret data")
    with pytest.raises(AuthenticationError, match="Wrong password"):
        decrypt_file(enc, tmp_path / "out", "another password", overwrite=True)
    assert not (tmp_path / "out").exists()
    assert not list(tmp_path.glob("*.part"))


def test_bit_flip_in_later_chunk_detected(tmp_path):
    enc, _ = roundtrip(tmp_path, os.urandom(5000))
    blob = bytearray(enc.read_bytes())
    blob[crypto.HEADER_SIZE + 2000] ^= 0x01
    enc.write_bytes(bytes(blob))
    with pytest.raises(AuthenticationError, match="corrupted"):
        decrypt_file(enc, tmp_path / "out", PASSWORD, overwrite=True)
    assert not (tmp_path / "out").exists()


def test_header_tamper_detected(tmp_path):
    enc, _ = roundtrip(tmp_path, b"hello world")
    blob = bytearray(enc.read_bytes())
    blob[30] ^= 0x01  # inside the nonce prefix
    enc.write_bytes(bytes(blob))
    with pytest.raises(AuthenticationError):
        decrypt_file(enc, tmp_path / "out", PASSWORD, overwrite=True)


def test_truncation_at_chunk_boundary_detected(tmp_path):
    enc, _ = roundtrip(tmp_path, os.urandom(4096), chunk_size=1024)
    block = 1024 + crypto.TAG_SIZE
    enc.write_bytes(enc.read_bytes()[: crypto.HEADER_SIZE + 2 * block])
    with pytest.raises(AuthenticationError):
        decrypt_file(enc, tmp_path / "out", PASSWORD, overwrite=True)


def test_appended_data_detected(tmp_path):
    enc, _ = roundtrip(tmp_path, os.urandom(2048), chunk_size=1024)
    enc.write_bytes(enc.read_bytes() + b"extra bytes")
    with pytest.raises(AuthenticationError):
        decrypt_file(enc, tmp_path / "out", PASSWORD, overwrite=True)


def test_chunk_reorder_detected(tmp_path):
    enc, _ = roundtrip(tmp_path, os.urandom(3072), chunk_size=1024)
    blob = enc.read_bytes()
    block = 1024 + crypto.TAG_SIZE
    head, c0, c1, c2 = (
        blob[: crypto.HEADER_SIZE],
        blob[crypto.HEADER_SIZE : crypto.HEADER_SIZE + block],
        blob[crypto.HEADER_SIZE + block : crypto.HEADER_SIZE + 2 * block],
        blob[crypto.HEADER_SIZE + 2 * block :],
    )
    enc.write_bytes(head + c1 + c0 + c2)
    with pytest.raises(AuthenticationError):
        decrypt_file(enc, tmp_path / "out", PASSWORD, overwrite=True)


def test_not_a_cipherbox_file(tmp_path):
    junk = write(tmp_path / "junk.cbx", os.urandom(200))
    with pytest.raises(InvalidFormatError):
        decrypt_file(junk, tmp_path / "out", PASSWORD)
    tiny = write(tmp_path / "tiny.cbx", b"CBX1")
    with pytest.raises(InvalidFormatError):
        decrypt_file(tiny, tmp_path / "out2", PASSWORD)


def test_hostile_kdf_parameters_rejected(tmp_path):
    header = crypto.build_header(KdfParams(log_n=31, r=8, p=1), b"s" * 16, b"p" * 8, 1024)
    bad = write(tmp_path / "bad.cbx", header + b"x" * 64)
    with pytest.raises(InvalidFormatError, match="invalid key derivation"):
        decrypt_file(bad, tmp_path / "out", PASSWORD)


def test_weak_and_empty_password(tmp_path):
    src = write(tmp_path / "a", b"x")
    with pytest.raises(WeakPasswordError):
        encrypt_file(src, tmp_path / "a.cbx", "short", params=FAST)
    enc, _ = roundtrip(tmp_path, b"x")
    with pytest.raises(WeakPasswordError):
        decrypt_file(enc, tmp_path / "out", "")


def test_overwrite_rules(tmp_path):
    src = write(tmp_path / "a", b"x")
    dest = write(tmp_path / "a.cbx", b"old")
    with pytest.raises(FileAccessError, match="already exists"):
        encrypt_file(src, dest, PASSWORD, params=FAST)
    assert dest.read_bytes() == b"old"
    encrypt_file(src, dest, PASSWORD, params=FAST, overwrite=True)
    assert is_cipherbox_file(dest)
    with pytest.raises(FileAccessError, match="differ"):
        encrypt_file(src, src, PASSWORD, params=FAST, overwrite=True)


def test_missing_source_and_folder(tmp_path):
    with pytest.raises(FileAccessError):
        encrypt_file(tmp_path / "nope", tmp_path / "x.cbx", PASSWORD, params=FAST)
    src = write(tmp_path / "a", b"x")
    with pytest.raises(FileAccessError, match="folder"):
        encrypt_file(src, tmp_path / "missing" / "x.cbx", PASSWORD, params=FAST)


def test_cancel_removes_partial_output(tmp_path):
    src = write(tmp_path / "big", os.urandom(10_000))
    calls = {"n": 0}

    class Stop(Exception):
        pass

    def check():
        calls["n"] += 1
        if calls["n"] > 3:
            raise Stop

    with pytest.raises(Stop):
        encrypt_file(src, tmp_path / "big.cbx", PASSWORD, params=FAST, chunk_size=1024, check=check)
    assert not (tmp_path / "big.cbx").exists()
    assert not list(tmp_path.glob("*.part"))


def test_progress_is_monotonic_and_ends_at_one(tmp_path):
    src = write(tmp_path / "p", os.urandom(5000))
    seen = []
    encrypt_file(
        src, tmp_path / "p.cbx", PASSWORD, params=FAST, chunk_size=1024,
        progress=lambda f, m: seen.append(f),
    )
    assert seen == sorted(seen)
    assert seen[-1] == pytest.approx(1.0)


def test_unicode_password_normalization(tmp_path):
    composed = "caf\u00e9-password"
    decomposed = "cafe\u0301-password"
    src = write(tmp_path / "u", b"data")
    enc = encrypt_file(src, tmp_path / "u.cbx", composed, params=FAST)
    assert decrypt_file(enc, tmp_path / "u.out", decomposed).read_bytes() == b"data"


def test_default_output_path():
    assert default_output_path(Path("/x/report.pdf"), True) == Path("/x/report.pdf.cbx")
    assert default_output_path(Path("/x/report.pdf.cbx"), False) == Path("/x/report.pdf")
    assert default_output_path(Path("/x/blob"), False) == Path("/x/blob.decrypted")


def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(5 * 1024**3) == "5.0 GB"
