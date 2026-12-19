#!/usr/bin/env python3
"""Render a lifecycle contact sheet through the firmware EyeRenderer on a TFT raster mock."""
import pathlib
import struct
import subprocess
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "previews" / "agent-display-0.10.0.png"
SESSION_OUTPUT = ROOT / "docs" / "previews" / "multi-session-display-0.10.0.png"
ASSET_DIR = ROOT / "assets" / "eyes"
BANNER = ROOT / "assets" / "tinyphos-banner.svg"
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


def ppm_svg_content(width, height, pixels):
    """Convert renderer-mock RGB pixels to exact-color vector rectangles."""
    active = {}
    rectangles = []
    for y in range(height):
        row = {}
        x = 0
        while x < width:
            offset = (y * width + x) * 3
            color = tuple(pixels[offset:offset + 3])
            end = x + 1
            while end < width:
                next_offset = (y * width + end) * 3
                if tuple(pixels[next_offset:next_offset + 3]) != color:
                    break
                end += 1
            if color != (0, 0, 0):
                row.setdefault((color, x, end - x), []).append(y)
            x = end

        current = set(row)
        for key, start_y in list(active.items()):
            if key not in current:
                color, start_x, run_width = key
                rectangles.append((color, start_x, start_y, run_width, y - start_y))
                del active[key]
        for key in current:
            if key not in active:
                active[key] = y

    for (color, x, width_run), start_y in active.items():
        rectangles.append((color, x, start_y, width_run, height - start_y))

    paths = {}
    for color, x, y, width_run, height_run in rectangles:
        fill = "#%02X%02X%02X" % color
        paths.setdefault(fill, []).append(f"M{x} {y}h{width_run}v{height_run}h-{width_run}z")
    return "\n".join(f'<path fill="{fill}" d="{"".join(commands)}"/>'
                     for fill, commands in sorted(paths.items()))


def write_state_svg(state, fragment):
    agent = "CLAUDE CODE" if STATES.index(state) % 2 == 0 else "CODEX"
    title = f"tinyPhos {agent} {state} display"
    desc = (f"320 by 240 display rendered by the tinyPhos firmware renderer, showing "
            f"{agent}, the {state} eyes and the matching state icon.")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240" '
           f'role="img" aria-labelledby="title desc">\n'
           f'  <title id="title">{title}</title>\n  <desc id="desc">{desc}</desc>\n'
           f'  <rect width="320" height="240" fill="#000000"/>\n{fragment}\n</svg>\n')
    (ASSET_DIR / f"{state.lower().replace('_', '-')}.svg").write_text(svg, encoding="utf-8")


def write_banner(working_fragment):
    screen = (f'<g transform="translate(830 45) scale(1.12)">'
              f'<rect width="320" height="240" fill="#000000"/>{working_fragment}</g>')
    banner = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 360" role="img" aria-labelledby="title desc" preserveAspectRatio="xMidYMid meet">
  <title id="title">tinyPhos — One companion. Multiple AI coding assistants.</title>
  <desc id="desc">tinyPhos display rendered from the firmware, with Codex identity, working eyes and the matching terminal icon; Claude Code and Codex are supported.</desc>
  <rect width="1200" height="360" rx="36" fill="#080B12"/>
  <text x="72" y="150" fill="#F2F5FA" font-family="Arial, Helvetica, sans-serif" font-size="92" font-weight="700" letter-spacing="-3">tinyPhos</text>
  <text x="78" y="215" fill="#B8C2D3" font-family="Arial, Helvetica, sans-serif" font-size="34">Claude Code  ·  OpenAI Codex</text>
  <text x="78" y="264" fill="#8795AA" font-family="Arial, Helvetica, sans-serif" font-size="26">One companion. Multiple AI coding assistants.</text>
  <path d="M78 300h168" stroke="#30CCE9" stroke-width="6" stroke-linecap="round"/>
  {screen}
</svg>
'''
    BANNER.write_text(banner, encoding="utf-8")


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
                if style == 0:
                    fragment = ppm_svg_content(W, H, source)
                    write_state_svg(STATES[state], fragment)
                    if STATES[state] == "WORKING":
                        write_banner(fragment)
                for row in range(H):
                    source_start = row * W * 3
                    target_start = ((state * H + row) * width + style * W) * 3
                    sheet[target_start:target_start + W * 3] = source[source_start:source_start + W * 3]
        write_png(OUTPUT, width, height, sheet)
        variants = [read_ppm(binary_dir / f"multi-{name}.ppm")[2]
                    for name in ("auto", "lock", "manual")]
        comparison = bytearray(W * 3 * H * 3)
        for y in range(H):
            for index, pixels in enumerate(variants):
                source = y * W * 3
                target = (y * W * 3 * 3) + index * W * 3
                comparison[target:target + W * 3] = pixels[source:source + W * 3]
        write_png(SESSION_OUTPUT, W * 3, H, comparison)
    print(OUTPUT)
    print(SESSION_OUTPUT)


if __name__ == "__main__":
    main()
