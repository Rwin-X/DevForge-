
"""Regenerate docs/screenshots with real traffic against a real server (offscreen Qt).

    pip install PyQt6-WebEngine     # optional, for the browser-page screenshots
    python tools/screenshots.py
"""
import http.client
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu --disable-gpu-compositing")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "screenshots"

try:                                    # must be imported before QApplication exists
    from PyQt6.QtWebEngineWidgets import QWebEngineView
except ImportError:
    QWebEngineView = None

from PyQt6.QtCore import QCoreApplication, Qt, QUrl
from PyQt6.QtWidgets import QApplication

from lanhub.ui import theme, workers
from lanhub.ui.main_window import MainWindow
from lanhub.ui.model import AppModel
from lanhub.ui.settings import Settings

SAMPLE = [("Network-diagram.pdf", 2_400_000), ("kali-linux-2025.iso", 4_100_000), ("notes.txt", 2_200),
          ("capture-2026-12-08.pcap", 18_500_000), ("logo.png", 54_000), ("lab-report.docx", 180_000),
          ("گزارش نهایی.docx", 176_000), ("wordlist.txt", 9_800_000)]


def pump(app, seconds=0.4):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def request(port, method, path, body=None, source="127.0.0.2", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20, source_address=(source, 0))
    conn.request(method, path, body=body, headers=headers or {})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, data


def traffic(port, seconds):
    """Real uploads and downloads from other loopback addresses, throttled so the chart has a shape."""
    end = time.time() + seconds
    sources = ["127.0.0.2", "127.0.0.3", "127.0.0.4"]
    i = 0
    while time.time() < end:
        src = sources[i % 3]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30, source_address=(src, 0))
        size = (1 + (i * 5) % 7) * 700_000
        conn.putrequest("POST", f"/api/upload?name=phone-photo-{i}.jpg")
        conn.putheader("Content-Length", str(size))
        conn.endheaders()
        sent = 0
        while sent < size:
            conn.send(b"\0" * 100_000)
            sent += 100_000
            time.sleep(0.02 + 0.03 * ((i + sent // 100_000) % 3))
        conn.getresponse().read()
        conn.close()
        request(port, "GET", "/files/notes.txt", source=src)
        i += 1


def grab_web(app, url, size, path):
    view = QWebEngineView()
    view.resize(*size)
    done = []
    view.loadFinished.connect(lambda ok: done.append(ok))
    view.load(QUrl(url))
    view.show()
    end = time.time() + 15
    while not done and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    pump(app, 1.5)
    view.grab().save(str(path))
    view.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    share = tmp / "share"
    share.mkdir()
    now = time.time()
    for n, (name, size) in enumerate(SAMPLE):
        f = share / name
        f.write_bytes(b"\0" * size)
        os.utime(f, (now - n * 3600 * 5, now - n * 3600 * 5))

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    theme.apply_theme(app)
    workers.install(app)
    settings = Settings("lanhub-shots", path=tmp / "s.ini")
    settings.set("folder", str(share))
    model = AppModel(settings)
    window = MainWindow(model, settings)
    window.resize(1020, 700)
    window.show()
    model.start()
    pump(app, 0.6)

    worker = threading.Thread(target=traffic, args=(model.config.port, 9.0), daemon=True)
    worker.start()
    while worker.is_alive():
        pump(app, 0.2)
    pump(app, 0.5)

    for key in ("hub", "files", "activity", "settings"):
        window.nav.set_current(key)
        pump(app, 0.4)
        if key == "files":
            window.pages["files"].table.selectRow(1)
            pump(app, 0.2)
        window.grab().save(str(OUT / f"{key}.png"))
        print("saved", key)

    if QWebEngineView is not None:
        base = f"http://127.0.0.1:{model.config.port}/"
        grab_web(app, base, (1000, 900), OUT / "web.png")
        grab_web(app, base, (390, 820), OUT / "web-mobile.png")
        model.set_pin("2468")
        pump(app, 1.5)
        grab_web(app, base, (1000, 520), OUT / "web-pin.png")
        print("saved web pages")
    else:
        print("PyQt6-WebEngine missing: skipped browser screenshots")
    model.shutdown()
    workers.cancel_all()


if __name__ == "__main__":
    main()
