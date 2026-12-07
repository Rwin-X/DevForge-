# Double-click launcher for Windows (no console window).
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().with_name("run.py")), run_name="__main__")
