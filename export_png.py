#!/usr/bin/env python3
"""Export sweater.svg -> sweater.png with whatever rasterizer exists.

Tries rsvg-convert, GraphicsMagick, ImageMagick, cairosvg in that order.
SVG is the canonical export; PNG is for posting where SVG won't preview.
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SVG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "nana_data", "sweater.svg")
PNG = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    HERE, "nana_data", "exports", "sweater.png")


def main():
    os.makedirs(os.path.dirname(PNG), exist_ok=True)
    attempts = []
    if shutil.which("rsvg-convert"):
        attempts.append(["rsvg-convert", "-w", "1200", SVG, "-o", PNG])
    if shutil.which("ffmpeg"):
        attempts.append(["ffmpeg", "-y", "-v", "error", "-i", SVG,
                         "-frames:v", "1", "-update", "1", PNG])
    if shutil.which("gm"):
        attempts.append(["gm", "convert", "-background", "#1B2A4A",
                         "-density", "150", SVG, PNG])
    if shutil.which("magick"):
        attempts.append(["magick", "-background", "#1B2A4A",
                         "-density", "150", SVG, PNG])
    for cmd in attempts:
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and os.path.getsize(PNG) > 0:
            print(f"{PNG} via {cmd[0]} ({os.path.getsize(PNG)} bytes)")
            return 0
        print(f"{cmd[0]} failed: {r.stderr.strip()[:200]}", file=sys.stderr)
    try:
        import cairosvg
        cairosvg.svg2png(url=SVG, write_to=PNG, output_width=1200)
        print(f"{PNG} via cairosvg ({os.path.getsize(PNG)} bytes)")
        return 0
    except ImportError:
        pass
    print("no SVG rasterizer found (rsvg-convert/gm/magick/cairosvg); "
          "SVG export still works", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
