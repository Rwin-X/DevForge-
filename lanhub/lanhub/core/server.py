"""HTTP server for the hub. Standard library only, no Qt imports.

Security posture (LAN service, plain HTTP):
- Host header allow-list (blocks DNS rebinding) and Origin check on state-changing calls.
- Optional PIN (scrypt-hashed), per-client lockout, HttpOnly SameSite=Strict session cookie.
- Names are sanitized, symlinks are never served, partial uploads are atomic.
- Files are always sent as attachments with nosniff, so an uploaded HTML file never runs.
- CSP with a per-response nonce on the page.
"""
from __future__ import annotations

import html
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import threading
from dataclasses import dataclass, field
from email.utils import formatdate
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .activity import Activity
from .auth import LoginGuard, Sessions, verify_pin
from .storage import CHUNK, FileStore, StorageError, sanitize_name
from .web_ui import INDEX_HTML, css_vars

log = logging.getLogger(__name__)

MB = 1024 * 1024
DISK_RESERVE = 200 * MB
COOKIE = "hub_session"
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


@dataclass(frozen=True, eq=False)
class HubConfig:
    port: int = 8765
    title: str = "Hub"
    allow_upload: bool = True
    allow_download: bool = True
    allow_delete: bool = False
    pin_hash: str = ""
    max_upload_mb: int = 0          # 0 means unlimited
    theme: dict = field(default_factory=dict)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"
    request_queue_size = 64
    hub: "HubServer"

    def handle_error(self, request, client_address) -> None:   # connection resets are routine
        log.debug("connection error from %s", client_address, exc_info=True)


def _parse_range(header: str | None, size: int):
    """Return (start, end) inclusive, None for no/ignored range, ValueError if unsatisfiable."""
    match = _RANGE.match(header.strip()) if header else None
    if not match:
        return None
    first, last = match.groups()
    if not first and not last:
        return None
    if not first:
        count = int(last)
        if count == 0 or size == 0:
            raise ValueError
        return max(0, size - count), size - 1
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start >= size or start > end:
        raise ValueError
    return start, end


def _disposition(name: str) -> str:
    fallback = re.sub(r"[^\x20-\x7e]", "_", name).replace('"', "_").replace("\\", "_")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Hub"
    sys_version = ""
    timeout = 60
    server: _Server

    @property
    def hub(self) -> "HubServer":
        return self.server.hub

    def log_message(self, *args) -> None:
        pass

    # ------------------------------------------------------------ dispatch
    def do_GET(self): self._dispatch()
    def do_HEAD(self): self._dispatch()
    def do_POST(self): self._dispatch()
    def do_DELETE(self): self._dispatch()

    def _dispatch(self) -> None:
        self._sent = False
        self.ip = self.client_address[0]
        try:
            self._route()
        except (BrokenPipeError, ConnectionError, TimeoutError, socket.timeout):
            self.close_connection = True
        except Exception:
            log.exception("handler error")
            if self._sent:
                self.close_connection = True
            else:
                self._error(500, "Server error")

    def _route(self) -> None:
        hub, method = self.hub, self.command
        url = urlsplit(self.path)
        path = url.path
        hub.activity.touch(self.ip)
        if not self._host_ok():
            return self._error(421, "Unknown host")
        if method in ("POST", "DELETE") and not self._origin_ok():
            return self._error(403, "Cross-origin request refused")
        read = method in ("GET", "HEAD")

        if path == "/" and read:
            return self._index()
        if path == "/favicon.ico" and read:
            return self._send(204, [], b"")
        if path == "/api/state" and read:
            return self._state()
        if path == "/api/login" and method == "POST":
            return self._login()
        if path == "/api/logout" and method == "POST":
            return self._logout()

        if not self._authed():
            return self._error(401, "PIN required")
        if path == "/api/files" and read:
            return self._list()
        if path == "/api/upload" and method == "POST":
            return self._upload(url)
        if path.startswith("/files/") and read:
            return self._download(unquote(path[7:]))
        if path.startswith("/api/files/") and method == "DELETE":
            return self._delete(unquote(path[11:]))
        self._error(404, "Not found")

    # ------------------------------------------------------------ checks
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip()
        if host.startswith("["):
            name = host[1:].split("]", 1)[0]
        else:
            name = host.rsplit(":", 1)[0] if ":" in host else host
        name = name.lower().rstrip(".")
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return name in self.hub.allowed_hosts

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return urlsplit(origin).netloc.lower() == (self.headers.get("Host") or "").lower()

    def _token(self) -> str:
        raw = self.headers.get("Cookie")
        if not raw:
            return ""
        try:
            jar = SimpleCookie(raw)
        except Exception:
            return ""
        morsel = jar.get(COOKIE)
        return morsel.value if morsel else ""

    def _authed(self) -> bool:
        if not self.hub.config.pin_hash:
            return True
        return self.hub.sessions.valid(self._token())

    # ------------------------------------------------------------ responses
    def _send(self, code: int, headers: list[tuple[str, str]], body: bytes | None = None,
              close: bool = False) -> None:
        self.send_response(code)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        for key, value in headers:
            self.send_header(key, value)
        if body is not None:
            self.send_header("Content-Length", str(len(body)))
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self._sent = True
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj, headers: list[tuple[str, str]] | None = None,
              close: bool = False) -> None:
        body = json.dumps(obj).encode()
        self._send(code, [("Content-Type", "application/json; charset=utf-8"),
                          ("Cache-Control", "no-store"), *(headers or [])], body, close)

    def _error(self, code: int, message: str, headers=None) -> None:
        self._json(code, {"error": message}, headers, close=self.command == "POST")

    # ------------------------------------------------------------ endpoints
    def _index(self) -> None:
        cfg = self.hub.config
        nonce = secrets.token_urlsafe(16)
        page = (INDEX_HTML.replace("{{NONCE}}", nonce)
                .replace("{{TITLE}}", html.escape(cfg.title))
                .replace("{{VARS}}", css_vars(cfg.theme))).encode()
        csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
               "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
               "form-action 'none'; frame-ancestors 'none'")
        self._send(200, [("Content-Type", "text/html; charset=utf-8"),
                         ("Cache-Control", "no-store"),
                         ("Content-Security-Policy", csp)], page)

    def _state(self) -> None:
        cfg = self.hub.config
        self._json(200, {
            "title": cfg.title,
            "auth_required": bool(cfg.pin_hash),
            "authed": self._authed(),
            "can_upload": cfg.allow_upload,
            "can_download": cfg.allow_download,
            "can_delete": cfg.allow_delete,
            "max_upload": cfg.max_upload_mb * MB,
        })

    def _read_json(self, limit: int = 2048) -> dict:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > limit:
            raise StorageError("Bad request")
        try:
            data = json.loads(self.rfile.read(int(length)) or b"{}")
        except ValueError:
            raise StorageError("Bad request") from None
        return data if isinstance(data, dict) else {}

    def _login(self) -> None:
        hub, cfg = self.hub, self.hub.config
        if not cfg.pin_hash:
            return self._json(200, {"ok": True})
        wait = hub.guard.locked_for(self.ip)
        if wait > 0:
            return self._error(429, f"Too many attempts. Try again in {int(wait) + 1}s",
                               [("Retry-After", str(int(wait) + 1))])
        try:
            pin = str(self._read_json().get("pin", ""))[:128]
        except StorageError as exc:
            return self._error(400, str(exc))
        if verify_pin(pin, cfg.pin_hash):
            hub.guard.succeeded(self.ip)
            token = hub.sessions.create()
            hub.activity.record("login_ok", self.ip)
            cookie = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={int(Sessions.TTL)}"
            return self._json(200, {"ok": True}, [("Set-Cookie", cookie)])
        locked = hub.guard.failed(self.ip)
        hub.activity.record("login_fail", self.ip, detail="locked for 60s" if locked else "")
        self._error(401, "Incorrect PIN")

    def _logout(self) -> None:
        self.hub.sessions.revoke(self._token())
        clear = f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
        self._json(200, {"ok": True}, [("Set-Cookie", clear)])

    def _list(self) -> None:
        store = self.hub.store
        files = [{"name": f.name, "size": f.size, "mtime": f.mtime} for f in store.list()]
        try:
            free = store.free_bytes()
        except OSError:
            free = None
        self._json(200, {"files": files, "free": free})

    def _delete(self, name: str) -> None:
        if not self.hub.config.allow_delete:
            return self._error(403, "Deleting is disabled")
        try:
            self.hub.store.delete(name)
        except FileNotFoundError:
            return self._error(404, "File not found")
        except StorageError as exc:
            return self._error(400, str(exc))
        self.hub.activity.record("delete", self.ip, name)
        self._json(200, {"ok": True})

    def _upload(self, url) -> None:
        hub, cfg, act = self.hub, self.hub.config, self.hub.activity
        if not cfg.allow_upload:
            return self._error(403, "Uploads are disabled")
        try:
            name = sanitize_name(parse_qs(url.query).get("name", [""])[0])
        except StorageError as exc:
            return self._error(400, str(exc))
        length_header = self.headers.get("Content-Length", "")
        if not length_header.isdigit():
            return self._error(411, "Content-Length required")
        length = int(length_header)
        if cfg.max_upload_mb and length > cfg.max_upload_mb * MB:
            return self._error(413, f"Larger than {cfg.max_upload_mb} MB")
        try:
            if length + DISK_RESERVE > hub.store.free_bytes():
                return self._error(507, "Not enough disk space")
        except OSError:
            pass
        partial = hub.store.new_partial()
        received = 0
        with act.transfer():
            try:
                with open(partial, "wb") as out:
                    while received < length:
                        if not hub.running:
                            raise ConnectionAbortedError("hub stopped")
                        chunk = self.rfile.read(min(CHUNK, length - received))
                        if not chunk:
                            raise ConnectionError("client closed")
                        out.write(chunk)
                        received += len(chunk)
                        act.add_bytes("up", len(chunk))
                final = hub.store.commit(partial, name)
            except BaseException:
                partial.unlink(missing_ok=True)
                act.record("aborted", self.ip, name, received, "upload")
                raise
        act.record("upload", self.ip, final.name, length)
        self._json(201, {"name": final.name, "size": length})

    def _download(self, name: str) -> None:
        hub, act = self.hub, self.hub.activity
        if not hub.config.allow_download:
            return self._error(403, "Downloads are disabled")
        try:
            path = hub.store.path_for(name)
            handle = open(path, "rb")
        except FileNotFoundError:
            return self._error(404, "File not found")
        except StorageError as exc:
            return self._error(400, str(exc))
        except OSError:
            return self._error(404, "File not found")
        with handle:
            st = os.fstat(handle.fileno())
            size = st.st_size
            try:
                rng = _parse_range(self.headers.get("Range"), size)
            except ValueError:
                return self._send(416, [("Content-Range", f"bytes */{size}")], b"")
            start, end = rng if rng else (0, size - 1)
            length = max(0, end - start + 1)
            headers = [("Content-Type", "application/octet-stream"),
                       ("Content-Disposition", _disposition(path.name)),
                       ("Content-Length", str(length)),
                       ("Accept-Ranges", "bytes"),
                       ("Last-Modified", formatdate(st.st_mtime, usegmt=True)),
                       ("Cache-Control", "private, no-cache")]
            if rng:
                headers.append(("Content-Range", f"bytes {start}-{end}/{size}"))
            self._send(206 if rng else 200, headers)
            if self.command == "HEAD":
                return
            sent = 0
            with act.transfer():
                try:
                    handle.seek(start)
                    while sent < length:
                        if not hub.running:
                            raise ConnectionAbortedError("hub stopped")
                        chunk = handle.read(min(CHUNK, length - sent))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        sent += len(chunk)
                        act.add_bytes("down", len(chunk))
                except BaseException:
                    act.record("aborted", self.ip, path.name, sent, "download")
                    raise
            if sent != length:                      # file shrank while streaming
                self.close_connection = True
            act.record("download", self.ip, path.name, sent,
                       "partial" if length < size else "")


class HubServer:
    def __init__(self, store: FileStore, activity: Activity, config: HubConfig | None = None):
        self.store = store
        self.activity = activity
        self.config = config or HubConfig()
        self.sessions = Sessions()
        self.guard = LoginGuard()
        self.hostname = socket.gethostname()
        self.allowed_hosts = {"localhost", self.hostname.lower(), f"{self.hostname.lower()}.local"}
        try:
            self.allowed_hosts.add(socket.getfqdn().lower())
        except OSError:
            pass
        self._httpd: _Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def start(self) -> None:
        """Bind and serve. Raises OSError when the port is unavailable."""
        if self._httpd:
            return
        httpd = _Server(("0.0.0.0", self.config.port), _Handler)
        httpd.hub = self
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.25},
                                  name="hub-http", daemon=True)
        self._httpd, self._thread = httpd, thread
        thread.start()
        self.activity.record("start", detail=f"port {self.config.port}")

    def stop(self) -> None:
        httpd, thread = self._httpd, self._thread
        if not httpd:
            return
        self._httpd = self._thread = None            # handlers see running == False and bail out
        httpd.shutdown()
        httpd.server_close()
        if thread:
            thread.join(2.0)
        self.sessions.clear()
        self.activity.record("stop")

    def configure(self, config: HubConfig) -> None:
        old = self.config
        self.config = config
        if old.pin_hash != config.pin_hash:
            self.sessions.clear()
