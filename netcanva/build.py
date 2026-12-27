"""Build a single-file executable for the current operating system.

Usage: pip install . pyinstaller && python build.py
The result is written to dist/. PyInstaller cannot cross-compile.
"""
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "src"

launcher = ROOT / "build" / "launcher.py"
launcher.parent.mkdir(exist_ok=True)
launcher.write_text(
    "import multiprocessing, sys\n"
    "from netcanvas.main import main\n"
    "multiprocessing.freeze_support()\n"
    "sys.exit(main())\n",
    encoding="utf-8",
)

PyInstaller.__main__.run([
    str(launcher), "--name", "netcanvas", "--onefile", "--windowed", "--noconfirm", "--clean",
    "--paths", str(SOURCE),
    "--collect-data", "netcanvas",
    "--collect-submodules", "netcanvas",
    "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"), "--specpath", str(ROOT / "build"),
])
