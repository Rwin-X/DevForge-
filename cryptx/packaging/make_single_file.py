#!/usr/bin/env python3
"""Generate the standalone, single-file ./cryptx_standalone.py from src/cryptx/*.py.

    python packaging/make_single_file.py           # (re)generate cryptx_standalone.py
    python packaging/make_single_file.py --check   # exit 1 if cryptx_standalone.py is stale

cryptx_standalone.py is a build artifact: edit src/cryptx/, then regenerate.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "cryptx"
OUT = ROOT / "cryptx_standalone.py"


def body(name: str) -> str:
    t = (SRC / name).read_text()
    t = re.sub(r"^from __future__ import annotations\n", "", t, flags=re.M)
    t = re.sub(r"^from \. import .*\n", "", t, flags=re.M)
    t = re.sub(r"^from \.\w+ import .*\n", "", t, flags=re.M)
    t = re.sub(r'^""".*?"""\n', "", t, count=1, flags=re.S)  # module docstring
    if name != "core.py":
        t = re.sub(r"\bcore\.", "", t)
    return t.strip() + "\n"


def build() -> str:
    version = re.search(r'__version__ = "([^"]+)"', (SRC / "__init__.py").read_text()).group(1)
    head = f'''#!/usr/bin/env python3
"""cryptx - fast authenticated encryption CLI in a single file.

AES-256-GCM / ChaCha20-Poly1305, scrypt passwords, RSA-OAEP hybrid mode,
encrypted key vault, streaming for any file size.

GENERATED FILE - edit src/cryptx/ and run: python packaging/make_single_file.py

Requires:  pip install cryptography      (Python 3.9+)
Usage:     python cryptx_standalone.py --help
"""
from __future__ import annotations

__version__ = "{version}"

'''
    return (
        head
        + "# ======================= core =======================\n" + body("core.py")
        + "\n# ======================= vault =======================\n" + body("vault.py")
        + "\n# ======================== cli ========================\n" + body("cli.py")
        + '\n\nif __name__ == "__main__":\n    sys.exit(main())\n'
    )


def main() -> int:
    new = build()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != new:
            print("cryptx_standalone.py is out of date: run python packaging/make_single_file.py")
            return 1
        print("cryptx_standalone.py is up to date")
        return 0
    OUT.write_text(new)
    OUT.chmod(0o755)
    print(f"wrote {OUT} ({len(new.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
