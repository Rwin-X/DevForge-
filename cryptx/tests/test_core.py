import io
import os

import pytest

from cryptx import core
from cryptx.core import CryptxError
from cryptx.vault import Vault

FAST = dict(scrypt_n_log2=10)
SMALL = 12  # 4 KiB chunks so tests cover multi-chunk paths


def enc(data, algo=core.CIPHER_AES, **cred):
    out = io.BytesIO()
    core.encrypt_stream(io.BytesIO(data), out, algo=algo, chunk_log2=SMALL, **FAST, **cred)
    return out.getvalue()


def dec(blob, **cred):
    out = io.BytesIO()
    core.decrypt_stream(io.BytesIO(blob), out, **cred)
    return out.getvalue()


SIZES = [0, 1, 4095, 4096, 4097, 8192, 10000]


@pytest.mark.parametrize("algo", [core.CIPHER_AES, core.CIPHER_CHACHA])
@pytest.mark.parametrize("size", SIZES)
def test_key_roundtrip(algo, size):
    key = core.generate_sym_key()
    data = os.urandom(size)
    assert dec(enc(data, algo, key=key), key=key) == data


@pytest.mark.parametrize("algo", [core.CIPHER_AES, core.CIPHER_CHACHA])
def test_password_roundtrip(algo):
    data = os.urandom(9000)
    assert dec(enc(data, algo, password=b"hunter2"), password=b"hunter2") == data


def test_rsa_roundtrip():
    pem = core.generate_rsa_pem(2048)
    priv = core.load_private_key(pem)
    data = os.urandom(9000)
    blob = enc(data, public_key=priv.public_key())
    assert dec(blob, private_key=priv) == data


def test_wrong_credentials():
    blob = enc(b"secret", password=b"right")
    with pytest.raises(CryptxError):
        dec(blob, password=b"wrong")
    blob = enc(b"secret", key=core.generate_sym_key())
    with pytest.raises(CryptxError):
        dec(blob, key=core.generate_sym_key())


def test_tamper_header_and_body():
    key = core.generate_sym_key()
    blob = bytearray(enc(os.urandom(9000), key=key))
    for pos in (5, 6, 12, len(blob) // 2, len(blob) - 1):
        bad = bytearray(blob)
        bad[pos] ^= 1
        with pytest.raises(CryptxError):
            dec(bytes(bad), key=key)


def test_truncation_and_extension_detected():
    key = core.generate_sym_key()
    data = os.urandom(3 * 4096)
    blob = enc(data, key=key)
    ct_chunk = 4096 + core.TAG_LEN
    header_len = len(blob) - (3 * ct_chunk + core.TAG_LEN)
    with pytest.raises(CryptxError):  # drop whole last data chunk
        dec(blob[: header_len + 2 * ct_chunk], key=key)
    with pytest.raises(CryptxError):  # cut mid-chunk
        dec(blob[:-5], key=key)
    with pytest.raises(CryptxError):  # append garbage
        dec(blob + b"x" * 40, key=key)


def test_chunk_reorder_detected():
    key = core.generate_sym_key()
    blob = enc(os.urandom(3 * 4096 + 10), key=key)
    ct = 4096 + core.TAG_LEN
    hl = len(blob) - (3 * ct + 10 + core.TAG_LEN)
    c0, c1 = blob[hl:hl + ct], blob[hl + ct:hl + 2 * ct]
    swapped = blob[:hl] + c1 + c0 + blob[hl + 2 * ct:]
    with pytest.raises(CryptxError):
        dec(swapped, key=key)


def test_not_cryptx_file():
    with pytest.raises(CryptxError):
        dec(b"hello world, definitely not encrypted", key=core.generate_sym_key())


def test_hostile_scrypt_params_rejected():
    blob = bytearray(enc(b"x", password=b"pw"))
    blob[16] = 31  # n_log2 byte
    with pytest.raises(CryptxError):
        dec(bytes(blob), password=b"pw")


def test_fresh_nonce_each_time():
    key = core.generate_sym_key()
    assert enc(b"same", key=key) != enc(b"same", key=key)


def test_parse_sym_key_formats():
    import base64
    k = os.urandom(32)
    assert core.parse_sym_key(k) == k
    assert core.parse_sym_key(k.hex().encode()) == k
    assert core.parse_sym_key(base64.b64encode(k)) == k
    assert core.parse_sym_key(base64.urlsafe_b64encode(k) + b"\n") == k
    with pytest.raises(CryptxError):
        core.parse_sym_key(b"short")


def test_vault_roundtrip(tmp_path):
    path = tmp_path / "v" / "vault.cryx"
    v = Vault.open(path, b"master", n_log2=10)
    v.put("a", "sym", "AAAA", "note")
    v.save()
    v2 = Vault.open(path, b"master")
    assert v2.get("a")["note"] == "note"
    with pytest.raises(CryptxError):
        Vault.open(path, b"nope")
    v2.change_password(b"new")
    assert Vault.open(path, b"new").has("a")
    with pytest.raises(CryptxError):
        Vault.open(path, b"master")
    with pytest.raises(CryptxError):
        v2.put("bad name!", "sym", "x")
