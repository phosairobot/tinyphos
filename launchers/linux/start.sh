#!/bin/sh
set -u
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
PYTHON=
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    PYTHON=$(command -v "$candidate")
    break
  fi
done
if [ -z "$PYTHON" ]; then
  echo "Python 3.9 or newer was not found. Install Python 3, then run start.sh again." >&2
  exit 127
fi
exec "$PYTHON" "$ROOT_DIR/start.py"
