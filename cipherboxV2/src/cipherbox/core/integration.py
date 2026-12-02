"""Add or remove CipherBox entries in the file manager's right-click menu.

Windows: per-user registry keys (no administrator rights needed).
Linux:   a desktop entry with a .cbx file type, a Nautilus script and a KDE service menu.
macOS:   not supported (Quick Actions need an Automator workflow bundle).

No Qt imports. All functions take explicit locations so they can be tested.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .crypto import CryptoError

PROJECT_ROOT = Path(__file__).resolve().parents[3]
LAUNCH_SCRIPT = PROJECT_ROOT / "launch.pyw"

_WIN_KEYS = (
    (r"Software\Classes\*\shell\CipherBox", "Encrypt with CipherBox"),
    (r"Software\Classes\Directory\shell\CipherBox", "Encrypt with CipherBox"),
    (r"Software\Classes\SystemFileAssociations\.cbx\shell\CipherBoxDecrypt", "Decrypt with CipherBox"),
)
_MIME_XML = """<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-cipherbox">
    <comment>CipherBox encrypted file</comment>
    <glob pattern="*.cbx"/>
  </mime-type>
</mime-info>
"""


class IntegrationError(CryptoError):
    pass


def platform_name() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


def is_supported() -> bool:
    return platform_name() in ("windows", "linux")


def launch_command(
    python: Optional[str] = None, script: Optional[Path] = None, gui: bool = True
) -> list[str]:
    """Command that starts the program. Uses launch.pyw in a source checkout and
    `-m cipherbox` when the package is installed."""
    exe = python or sys.executable
    if gui and os.name == "nt":
        windowless = Path(exe).with_name("pythonw.exe")
        if windowless.exists():
            exe = str(windowless)
    script = LAUNCH_SCRIPT if script is None else script
    if script.exists():
        return [exe, str(script)]
    return [exe, "-m", "cipherbox"]


# ------------------------------------------------------------------------- quoting


def _win_line(command: list[str]) -> str:
    return " ".join('"' + part.replace('"', "") + '"' for part in command) + ' "%1"'


def _desktop_exec(command: list[str]) -> str:
    def quote(part: str) -> str:
        escaped = (
            part.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
        )
        return '"' + escaped.replace("%", "%%") + '"'

    return " ".join(quote(part) for part in command)


# ------------------------------------------------------------------------- Windows


def install_windows(command: list[str], registry=None) -> list[str]:
    if registry is None:
        import winreg as registry  # type: ignore[no-redef]
    line = _win_line(command)
    touched = []
    for path, label in _WIN_KEYS:
        with registry.CreateKey(registry.HKEY_CURRENT_USER, path) as key:
            registry.SetValueEx(key, "", 0, registry.REG_SZ, label)
        with registry.CreateKey(registry.HKEY_CURRENT_USER, path + r"\command") as key:
            registry.SetValueEx(key, "", 0, registry.REG_SZ, line)
        touched.append("HKCU\\" + path)
    return touched


def uninstall_windows(registry=None) -> list[str]:
    if registry is None:
        import winreg as registry  # type: ignore[no-redef]
    removed = []
    for path, _label in _WIN_KEYS:
        for sub in (path + r"\command", path):
            try:
                registry.DeleteKey(registry.HKEY_CURRENT_USER, sub)
            except OSError:
                continue
        removed.append("HKCU\\" + path)
    return removed


def installed_windows(registry=None) -> bool:
    if registry is None:
        import winreg as registry  # type: ignore[no-redef]
    try:
        with registry.OpenKey(registry.HKEY_CURRENT_USER, _WIN_KEYS[0][0] + r"\command"):
            return True
    except OSError:
        return False


# --------------------------------------------------------------------------- Linux


def _data_home(data_home: Optional[Path]) -> Path:
    if data_home is not None:
        return Path(data_home)
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def _linux_files(data_home: Path) -> dict[str, Path]:
    return {
        "desktop": data_home / "applications" / "cipherbox.desktop",
        "mime": data_home / "mime" / "packages" / "application-x-cipherbox.xml",
        "nautilus": data_home / "nautilus" / "scripts" / "CipherBox",
        "kde": data_home / "kio" / "servicemenus" / "cipherbox.desktop",
    }


def install_linux(command: list[str], data_home: Optional[Path] = None, refresh: bool = True) -> list[str]:
    home = _data_home(data_home)
    files = _linux_files(home)
    exec_line = _desktop_exec(command)
    contents = {
        "desktop": (
            "[Desktop Entry]\nType=Application\nName=CipherBox\n"
            "Comment=Encrypt and decrypt files, folders and text\n"
            f"Exec={exec_line} %F\nTerminal=false\nCategories=Utility;Security;\n"
            "MimeType=application/x-cipherbox;\nIcon=document-encrypt\n"
        ),
        "mime": _MIME_XML,
        "nautilus": "#!/bin/sh\n# Installed by CipherBox\nexec " + " ".join(shlex.quote(p) for p in command) + ' "$@"\n',
        "kde": (
            "[Desktop Entry]\nType=Service\nX-KDE-ServiceTypes=KonqPopupMenu/Plugin\n"
            "MimeType=all/allfiles;inode/directory;\nActions=cipherbox;\n\n"
            "[Desktop Action cipherbox]\nName=Encrypt or decrypt with CipherBox\n"
            f"Icon=document-encrypt\nExec={exec_line} %F\n"
        ),
    }
    for key, path in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents[key], encoding="utf-8")
    files["nautilus"].chmod(0o755)
    if refresh:
        _run_quietly(["update-mime-database", str(home / "mime")])
        _run_quietly(["update-desktop-database", str(home / "applications")])
    return [str(p) for p in files.values()]


def uninstall_linux(data_home: Optional[Path] = None, refresh: bool = True) -> list[str]:
    home = _data_home(data_home)
    removed = []
    for path in _linux_files(home).values():
        try:
            path.unlink()
            removed.append(str(path))
        except FileNotFoundError:
            continue
    if refresh and removed:
        _run_quietly(["update-mime-database", str(home / "mime")])
        _run_quietly(["update-desktop-database", str(home / "applications")])
    return removed


def installed_linux(data_home: Optional[Path] = None) -> bool:
    return _linux_files(_data_home(data_home))["desktop"].exists()


def _run_quietly(command: list[str]) -> None:
    try:
        subprocess.run(command, check=False, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


# ------------------------------------------------------------------ public wrappers


def is_installed() -> bool:
    name = platform_name()
    if name == "windows":
        return installed_windows()
    if name == "linux":
        return installed_linux()
    return False


def install() -> list[str]:
    name = platform_name()
    command = launch_command()
    try:
        if name == "windows":
            return install_windows(command)
        if name == "linux":
            return install_linux(command)
    except OSError as exc:
        raise IntegrationError(f"Could not add the menu entries: {exc.strerror or exc}") from exc
    raise IntegrationError("Right-click menu integration is not available on this system.")


def uninstall() -> list[str]:
    name = platform_name()
    try:
        if name == "windows":
            return uninstall_windows()
        if name == "linux":
            return uninstall_linux()
    except OSError as exc:
        raise IntegrationError(f"Could not remove the menu entries: {exc.strerror or exc}") from exc
    raise IntegrationError("Right-click menu integration is not available on this system.")
