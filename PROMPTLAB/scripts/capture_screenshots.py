"""Render every page to PNG using demo data. Usage: python scripts/capture_screenshots.py [output_dir]

Runs headless (offscreen Qt) against a temporary database; nothing from your real data is used.
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from promptlab.core.config import AppPaths  # noqa: E402
from promptlab.core.context import build_context  # noqa: E402
from promptlab.core.demo import seed_demo  # noqa: E402
from promptlab.core.secrets import MemorySecretStore  # noqa: E402
from promptlab.ui import theme  # noqa: E402
from promptlab.ui.main_window import NAV, MainWindow  # noqa: E402
from promptlab.ui.settings import Settings  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots").resolve()
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    theme.apply_theme(app)
    tmp = Path(tempfile.mkdtemp())
    ctx = build_context(AppPaths(tmp, tmp / "demo.db"), MemorySecretStore())
    seed_demo(ctx)
    window = MainWindow(ctx, Settings("PROMPTLAB", path=tmp / "ui.ini"))
    window.resize(1360, 840)
    window.show()
    for key, _icon, _title, _cls in NAV:
        window.show_page(key)
        if key == "prompts":
            page = window.pages["prompts"]
            page.search.clear()
            first = page.tree.topLevelItem(0)
            while first is not None and first.childCount():
                first = first.child(0)
            if first is not None:
                page.tree.setCurrentItem(first)
        QTest.qWait(1800)
        window.grab().save(str(out / f"{key}.png"))
        print("saved", key)
    window.close()
    ctx.close()


if __name__ == "__main__":
    main()
