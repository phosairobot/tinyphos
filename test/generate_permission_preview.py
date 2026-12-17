#!/usr/bin/env python3
"""Generate category permission previews with the production firmware renderer."""
from __future__ import annotations

import pathlib
import subprocess
import tempfile

from generate_eye_previews import read_ppm, write_png

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "previews" / "m4.3d-permission-categories.png"
LABELS = ["File reading", "File creation", "File modification", "Directory creation",
          "Running tests", "Building projects", "Installing dependencies", "Git commit",
          "Git push", "Git pull", "Network requests", "Shell commands", "Other operations"]


def main():
    columns, rows = 4, (len(LABELS) + 3) // 4
    with tempfile.TemporaryDirectory(prefix="tinyphos-permission-category-") as temporary:
        temp = pathlib.Path(temporary)
        binary = temp / "render_permission_preview"
        subprocess.run([
            "c++", "-std=c++11", "-O2", "-Itest/preview_mocks", "-Itest/mocks", "-Iinclude",
            "-Isrc/graphics", "test/render_permission_preview.cpp", "src/graphics/PermissionScreen.cpp",
            "-o", str(binary),
        ], cwd=ROOT, check=True)
        ppm_dir = temp / "ppm"
        ppm_dir.mkdir()
        subprocess.run([str(binary), str(ppm_dir)], cwd=ROOT, check=True)
        width, height, _ = read_ppm(ppm_dir / "00.ppm")
        canvas = bytearray(width * columns * height * rows * 3)
        for index in range(len(LABELS)):
            _, _, pixels = read_ppm(ppm_dir / f"{index:02}.ppm")
            x, y = index % columns, index // columns
            for line in range(height):
                source = line * width * 3
                target = ((y * height + line) * width * columns + x * width) * 3
                canvas[target:target + width * 3] = pixels[source:source + width * 3]
        write_png(OUTPUT, width * columns, height * rows, bytes(canvas))
        print(OUTPUT)


if __name__ == "__main__":
    main()
