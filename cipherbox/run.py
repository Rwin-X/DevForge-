"""One-step launcher for CipherBox.

Usage:
    python run.py [file or folder]

On the first run it creates a local virtual environment (.venv) next to this file and
installs the dependencies from requirements.txt. Later runs start the program directly.
Nothing is installed system-wide.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
STAMP = VENV_DIR / ".requirements-installed"
MIN_PYTHON = (3, 10)


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def create_venv() -> None:
    print("Creating a local virtual environment ...")
    try:
        venv.EnvBuilder(with_pip=True, clear=False).create(VENV_DIR)
    except (subprocess.CalledProcessError, OSError) as exc:
        shutil.rmtree(VENV_DIR, ignore_errors=True)
        hint = ""
        if sys.platform.startswith("linux"):
            hint = "\nOn Debian or Ubuntu try: sudo apt install python3-venv"
        sys.exit(f"Could not create the virtual environment: {exc}{hint}")


def install_requirements(python: Path) -> None:
    wanted = REQUIREMENTS.read_text(encoding="utf-8")
    if STAMP.exists() and STAMP.read_text(encoding="utf-8") == wanted:
        return
    print("Installing dependencies. This happens only on the first run ...")
    command = [
        str(python), "-m", "pip", "install",
        "--disable-pip-version-check", "-r", str(REQUIREMENTS),
    ]
    try:
        subprocess.check_call(command)
    except subprocess.CalledProcessError:
        sys.exit("Installing the dependencies failed. Check your internet connection and run again.")
    STAMP.write_text(wanted, encoding="utf-8")


def main() -> int:
    if sys.version_info < MIN_PYTHON:
        wanted = ".".join(map(str, MIN_PYTHON))
        sys.exit(f"Python {wanted} or newer is required (this is {sys.version.split()[0]}).")
    if not REQUIREMENTS.is_file():
        sys.exit("requirements.txt was not found next to run.py.")

    if not venv_python().exists():
        create_venv()
    python = venv_python()
    install_requirements(python)

    env = dict(os.environ)
    src = str(ROOT / "src")
    env["PYTHONPATH"] = src + os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else src
    return subprocess.call([str(python), "-m", "cipherbox", *sys.argv[1:]], env=env, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
