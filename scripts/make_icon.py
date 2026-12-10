"""
Draws ui/halcyon.ico, the icon of the shortcuts setup makes: a calm sea at dawn, in the window's
colours (ui/web/style.css: --bg #0f1b24, --accent #2bb3c0). Needs Pillow.

    python -m scripts.make_icon
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

BG, ACCENT, SOFT = (15, 27, 36, 255), (43, 179, 192, 255), (43, 179, 192, 110)
OUT = Path(__file__).resolve().parent.parent / "ui" / "halcyon.ico"


def wave(pen: ImageDraw.ImageDraw, u: float, y: float, colour, width: float, phase: float = 0.0) -> None:
    """A gentle sine across the icon, drawn as round-capped segments."""
    points = [(x * u, (y + 1.6 * math.sin((x / 64) * 2 * math.pi * 1.5 + phase)) * u)
              for x in [8 + i * 0.5 for i in range(97)]]
    pen.line(points, fill=colour, width=round(width * u), joint="curve")
    r = width * u / 2
    for x, y2 in (points[0], points[-1]):
        pen.ellipse((x - r, y2 - r, x + r, y2 + r), fill=colour)


def draw(size: int = 1024) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    u = size / 64
    pen.rounded_rectangle((0, 0, size - 1, size - 1), radius=14 * u, fill=BG)
    pen.ellipse((19 * u, 11 * u, 45 * u, 37 * u), fill=ACCENT)            # the sun, half risen
    pen.rectangle((0, 31 * u, size, size), fill=BG)                       # the horizon cuts it
    wave(pen, u, 35, ACCENT, 3.4)
    wave(pen, u, 43, SOFT, 3.0, phase=1.2)
    wave(pen, u, 51, SOFT, 2.6, phase=2.4)
    return image


def main() -> None:
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    draw().resize((256, 256), Image.LANCZOS).save(OUT, sizes=sizes)
    print(OUT)


if __name__ == "__main__":
    main()
