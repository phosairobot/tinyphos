#!/usr/bin/env python3
"""Generate the M4.2 permission UI contact sheet from the firmware renderer."""
from __future__ import annotations

import pathlib
import subprocess
import tempfile

from generate_eye_previews import read_ppm, write_png

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "previews" / "interactive-companion-m4.3b.png"


def main():
    with tempfile.TemporaryDirectory(prefix="tinyphos-permission-") as temporary:
        temp = pathlib.Path(temporary)
        binary = temp / "render_permission_preview"
        subprocess.run([
            "c++", "-std=c++11", "-O2", "-Itest/preview_mocks", "-Itest/mocks", "-Iinclude", "-Isrc/graphics",
            "test/render_permission_preview.cpp", "src/graphics/EyeRenderer.cpp",
            "src/graphics/EyeExpressionController.cpp", "src/graphics/AgentDisplay.cpp",
            "src/graphics/PermissionScreen.cpp", "src/agent/AgentVisualProfiles.cpp", "-o", str(binary),
        ], cwd=ROOT, check=True)
        ppm_dir = temp / "ppm"
        ppm_dir.mkdir()
        subprocess.run([str(binary), str(ppm_dir)], cwd=ROOT, check=True)
        width, height, _ = read_ppm(ppm_dir / "0_0.ppm")
        contact = bytearray(width * 3 * height * 2 * 4)
        for agent in range(2):
            for selection in range(3):
                _, _, pixels = read_ppm(ppm_dir / f"{agent}_{selection}.ppm")
                offset_x, offset_y = selection * width, agent * height
                for y in range(height):
                    source = y * width * 3
                    target = ((offset_y + y) * width * 3 * 4) + offset_x * 3
                    contact[target:target + width * 3] = pixels[source:source + width * 3]
            _, _, pixels = read_ppm(ppm_dir / f"{agent}_review.ppm")
            offset_x, offset_y = 3 * width, agent * height
            for y in range(height):
                source = y * width * 3
                target = ((offset_y + y) * width * 3 * 4) + offset_x * 3
                contact[target:target + width * 3] = pixels[source:source + width * 3]
        write_png(OUTPUT, width * 4, height * 2, bytes(contact))
        print(OUTPUT)


if __name__ == "__main__":
    main()
