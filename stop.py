#!/usr/bin/env python3
"""Stop only the tinyPhos bridge PID owned by this project."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
raise SystemExit(subprocess.call([sys.executable, str(ROOT / "setup.py"), "--action", "stop"], cwd=ROOT))
