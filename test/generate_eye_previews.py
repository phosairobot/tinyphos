#!/usr/bin/env python3
"""Render a lifecycle contact sheet through the firmware EyeRenderer on a TFT raster mock."""
import pathlib
import struct
import subprocess
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "previews" / "agent-display-0.9.0.png"
STATES = ["OFFLINE", "IDLE", "THINKING", "WORKING", "WAITING_USER", "DONE", "SUCCESS", "ERROR", "NOTIFICATION"]
STYLES = ["classic", "robot", "cute"]
W, H = 320, 240


def read_ppm(path):
    data = path.read_bytes()
    header, pixels = data.split(b"\n255\n", 1)
    parts = header.split()
    return int(parts[1]), int(parts[2]), pixels


def png_chunk(kind, data):
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def write_png(path, width, height, rgb):
    rows = b"".join(b"\x00" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))
    png = b"\x89PNG\r\n\x1a\n"
    png += png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += png_chunk(b"IDAT", zlib.compress(rows, 9)) + png_chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def main():
    with tempfile.TemporaryDirectory(prefix="tinyphos-eyes-") as temporary:
        temp = pathlib.Path(temporary)
        binary = temp / "render_eye_previews"
        subprocess.run([
            "c++", "-std=c++11", "-O2", "-Itest/preview_mocks", "-Itest/mocks", "-Iinclude", "-Isrc/graphics",
            "test/render_eye_previews.cpp", "src/graphics/EyeRenderer.cpp",
            "src/graphics/EyeExpressionController.cpp", "src/graphics/AgentDisplay.cpp",
            "src/agent/AgentVisualProfiles.cpp", "-o", str(binary),
        ], cwd=ROOT, check=True)
        binary_dir = temp / "ppm"
        binary_dir.mkdir()
        subprocess.run([str(binary), str(binary_dir)], cwd=ROOT, check=True)
        width, height = W * len(STYLES), H * len(STATES)
        sheet = bytearray(width * height * 3)
        for state in range(len(STATES)):
            for style, name in enumerate(STYLES):
                _, _, source = read_ppm(binary_dir / f"{state:02}_{name}.ppm")
                for row in range(H):
                    source_start = row * W * 3
                    target_start = ((state * H + row) * width + style * W) * 3
                    sheet[target_start:target_start + W * 3] = source[source_start:source_start + W * 3]
        write_png(OUTPUT, width, height, sheet)
    print(OUTPUT)


if __name__ == "__main__":
    main()
