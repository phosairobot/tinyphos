#!/usr/bin/env python3
"""Start tinyPhos Control Center with its project-local host environment."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
raise SystemExit(subprocess.call([sys.executable, str(ROOT / "setup.py"), "--action", "start"], cwd=ROOT))
