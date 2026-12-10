import http.client
import json
import os
import socket
import sys

import pytest

from lanhub.core.activity import Activity
from lanhub.core.auth import LoginGuard, Sessions, hash_pin, verify_pin
from lanhub.core.server import HubConfig, HubServer
from lanhub.core.storage import FileStore, StorageError, human_size, sanitize_name


# ---------------------------------------------------------------- storage
@pytest.mark.parametrize("raw,expected", [
    ("report.pdf", "report.pdf"),
    ("../../etc/passwd", "passwd"),
    ("C:\\Windows\\system32\\evil.dll", "evil.dll"),
    ("a:b?.txt", "a_b_.txt"),
    ("  .hidden  ", "hidden"),
    ("CON.txt", "_CON.txt"),
    ("trailing...", "trailing"),
    ("فایل من.txt", "فایل من.txt"),
])
def test_sanitize(raw, expected):
    assert sanitize_name(raw) == expected


@pytest.mark.parametrize("raw", ["", "...", "/", "\\\\", "   "])
def test_sanitize_rejects_empty(raw):
    with pytest.raises(StorageError):
        sanitize_name(raw)


def test_sanitize_truncates_keeps_extension():
    name = sanitize_name("x" * 400 + ".tar.gz")
    assert len(name.encode()) <= 200 and name.endswith(".gz")


def test_store_lookup_rejects_traversal_and_symlinks(tmp_path):
    root = tmp_path / "share"
    store = FileStore(root)
    (root / "ok.txt").write_text("hi")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    for bad in ["../secret.txt", "..", ".hidden", "a/b", "a\\b", "x:stream", ""]:
        with pytest.raises(StorageError):
            store.path_for(bad)
    assert store.path_for("ok.txt").read_text() == "hi"
    if hasattr(os, "symlink"):
        os.symlink(outside, root / "link.txt")
        with pytest.raises(FileNotFoundError):
            store.path_for("link.txt")
        assert "link.txt" not in [f.name for f in store.list()]


def test_commit_makes_unique_names(tmp_path):
    store = FileStore(tmp_path)
    names = []
    for _ in range(3):
        part = store.new_partial()
        part.write_bytes(b"x")
        names.append(store.commit(part, "a.txt").name)
    assert names == ["a.txt", "a (1).txt", "a (2).txt"]
    assert not any(f.name.startswith(".") for f in store.list())


def test_import_export_roundtrip(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(os.urandom(700_000))
    store = FileStore(tmp_path / "share")
    seen = []
    target = store.import_file(src, on_chunk=seen.append)
    assert sum(seen) == 700_000
    out = store.export_file(target.name, tmp_path / "out.bin")
    assert out.read_bytes() == src.read_bytes()


def test_partials_cleaned_on_start(tmp_path):
    (tmp_path / ".upload-deadbeef.part").write_bytes(b"x")
    FileStore(tmp_path)
    assert not list(tmp_path.glob(".upload-*"))


def test_human_size():
    assert human_size(0) == "0 B" and human_size(1536) == "1.5 KB"


# ---------------------------------------------------------------- auth
def test_pin_hash_roundtrip():
    stored = hash_pin("1234")
    assert stored.startswith("scrypt$") and "1234" not in stored
    assert verify_pin("1234", stored) and not verify_pin("1235", stored)
    assert not verify_pin("1234", "garbage")


def test_login_guard_locks_after_five():
    guard = LoginGuard()
    results = [guard.failed("1.2.3.4") for _ in range(5)]
    assert results == [False] * 4 + [True]
    assert guard.locked_for("1.2.3.4") > 0
    guard.succeeded("1.2.3.4")
    assert guard.locked_for("1.2.3.4") == 0


def test_sessions():
    s = Sessions()
    t = s.create()
    assert s.valid(t) and not s.valid("nope")
    s.revoke(t)
    assert not s.valid(t)


# ---------------------------------------------------------------- server
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def hub(tmp_path):
    port = free_port()
    store = FileStore(tmp_path / "share")
    activity = Activity()
    server = HubServer(store, activity, HubConfig(port=port, allow_delete=True))
    server.start()
    yield server
    server.stop()


def wait_for(predicate, timeout=3.0):
    import time
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def call(hub, method, path, body=None, headers=None, raw=False):
    conn = http.client.HTTPConnection("127.0.0.1", hub.config.port, timeout=5)
    conn.request(method, path, body=body, headers=headers or {})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    if raw:
        return resp, data
    return resp.status, (json.loads(data) if data else None)


def test_index_has_csp_and_title(hub):
    resp, data = call(hub, "GET", "/", raw=True)
    assert resp.status == 200 and b"<title>Hub</title>" in data
    csp = resp.getheader("Content-Security-Policy")
    assert "script-src 'nonce-" in csp and "unsafe-inline" not in csp
    assert "Python" not in (resp.getheader("Server") or "")


def test_upload_download_list_delete(hub):
    payload = os.urandom(1_000_000)
    status, body = call(hub, "POST", "/api/upload?name=big%20file.bin", payload)
    assert status == 201 and body["name"] == "big file.bin"
    status, body = call(hub, "GET", "/api/files")
    assert [f["name"] for f in body["files"]] == ["big file.bin"]
    resp, data = call(hub, "GET", "/files/big%20file.bin", raw=True)
    assert data == payload
    assert resp.getheader("Content-Type") == "application/octet-stream"
    assert resp.getheader("Content-Disposition").startswith("attachment;")
    wait_for(lambda: hub.activity.stats().downloads == 1)
    stats = hub.activity.stats()
    assert stats.uploads == 1 and stats.downloads == 1
    assert stats.bytes_up == stats.bytes_down == len(payload)
    assert call(hub, "DELETE", "/api/files/big%20file.bin")[0] == 200
    assert call(hub, "GET", "/files/big%20file.bin")[0] == 404


def test_persian_filename(hub):
    name = "گزارش نهایی.txt"
    from urllib.parse import quote
    assert call(hub, "POST", "/api/upload?name=" + quote(name), b"salam")[0] == 201
    resp, data = call(hub, "GET", "/files/" + quote(name), raw=True)
    assert data == b"salam" and "filename*=UTF-8''" in resp.getheader("Content-Disposition")


def test_range_requests(hub):
    call(hub, "POST", "/api/upload?name=r.bin", bytes(range(256)) * 4)
    resp, data = call(hub, "GET", "/files/r.bin", headers={"Range": "bytes=10-19"}, raw=True)
    assert resp.status == 206 and data == (bytes(range(256)) * 4)[10:20]
    assert resp.getheader("Content-Range") == "bytes 10-19/1024"
    resp, data = call(hub, "GET", "/files/r.bin", headers={"Range": "bytes=-4"}, raw=True)
    assert resp.status == 206 and len(data) == 4
    resp, _ = call(hub, "GET", "/files/r.bin", headers={"Range": "bytes=5000-"}, raw=True)
    assert resp.status == 416


def test_traversal_over_http(hub, tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    for path in ["/files/..%2Fsecret.txt", "/files/%2e%2e/secret.txt", "/files/..%5Csecret.txt"]:
        status, _ = call(hub, "GET", path)
        assert status in (400, 404)
    # an upload name with directories is flattened into the share
    status, body = call(hub, "POST", "/api/upload?name=..%2F..%2Fevil.txt", b"x")
    assert status == 201 and body["name"] == "evil.txt"
    assert not (tmp_path / "evil.txt").exists()


def test_host_and_origin_checks(hub):
    status, _ = call(hub, "GET", "/api/state", headers={"Host": "evil.example.com"})
    assert status == 421
    status, _ = call(hub, "POST", "/api/upload?name=a.txt", b"x",
                     headers={"Origin": "http://evil.example.com"})
    assert status == 403
    host = f"127.0.0.1:{hub.config.port}"
    status, _ = call(hub, "POST", "/api/upload?name=a.txt", b"x",
                     headers={"Origin": f"http://{host}"})
    assert status == 201


def test_limits_and_permissions(hub):
    from dataclasses import replace
    hub.configure(replace(hub.config, max_upload_mb=1))
    # claim a too-large body without sending it: the server must refuse before reading
    assert call(hub, "POST", "/api/upload?name=big.bin", None,
                {"Content-Length": str(1024 * 1024 + 1)})[0] == 413
    hub.configure(replace(hub.config, allow_upload=False, allow_delete=False))
    assert call(hub, "POST", "/api/upload?name=a.txt", b"x")[0] == 403
    assert call(hub, "DELETE", "/api/files/a.txt")[0] == 403
    hub.configure(replace(hub.config, allow_download=False))
    assert call(hub, "GET", "/files/a.txt")[0] == 403


def test_pin_flow_and_lockout(hub):
    from dataclasses import replace
    hub.configure(replace(hub.config, pin_hash=hash_pin("2468")))
    assert call(hub, "GET", "/api/files")[0] == 401
    assert call(hub, "POST", "/api/upload?name=a.txt", b"x")[0] == 401
    assert call(hub, "GET", "/files/a.txt")[0] == 401
    assert call(hub, "POST", "/api/login", json.dumps({"pin": "0000"}),
                {"Content-Type": "application/json"})[0] == 401
    resp, _ = call(hub, "POST", "/api/login", json.dumps({"pin": "2468"}),
                   {"Content-Type": "application/json"}, raw=True)
    assert resp.status == 200
    cookie = resp.getheader("Set-Cookie")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    token = cookie.split(";")[0]
    assert call(hub, "GET", "/api/files", headers={"Cookie": token})[0] == 200
    # changing the PIN invalidates sessions
    hub.configure(replace(hub.config, pin_hash=hash_pin("1357")))
    assert call(hub, "GET", "/api/files", headers={"Cookie": token})[0] == 401


def test_lockout_returns_429(hub):
    from dataclasses import replace
    hub.configure(replace(hub.config, pin_hash=hash_pin("2468")))
    codes = [call(hub, "POST", "/api/login", json.dumps({"pin": "x"}),
                  {"Content-Type": "application/json"})[0] for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    # even the right PIN is refused while locked
    assert call(hub, "POST", "/api/login", json.dumps({"pin": "2468"}),
                {"Content-Type": "application/json"})[0] == 429


def test_aborted_upload_leaves_no_partial(hub):
    conn = http.client.HTTPConnection("127.0.0.1", hub.config.port, timeout=5)
    conn.putrequest("POST", "/api/upload?name=cut.bin")
    conn.putheader("Content-Length", "1000000")
    conn.endheaders()
    conn.send(b"x" * 1000)
    conn.close()
    import time
    for _ in range(40):
        if any(e.kind == "aborted" for e in hub.activity.recent()):
            break
        time.sleep(0.05)
    assert any(e.kind == "aborted" for e in hub.activity.recent())
    assert not list(hub.store.root.glob(".upload-*")) and hub.store.list() == []


def test_port_in_use_raises(tmp_path, hub):
    other = HubServer(FileStore(tmp_path / "s2"), Activity(), HubConfig(port=hub.config.port))
    if os.name != "nt":
        with pytest.raises(OSError):
            other.start()
