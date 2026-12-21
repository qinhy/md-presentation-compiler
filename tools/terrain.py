"""Generate a deterministic plot and its sample observations."""

import math
from pathlib import Path

from PIL import Image, ImageDraw


def height(x, y):
    return 8 * math.exp(-(((x - 52) / 23) ** 2) - ((y - 30) / 16) ** 2) + 3 * math.exp(
        -(((x - 94) / 10) ** 2) - ((y - 34) / 30) ** 2
    )


def main():
    img = Image.new("RGB", (2000, 1400), "#FAF7EE")
    draw = ImageDraw.Draw(img)
    for y in range(60):
        for x in range(120):
            z = height(x, y)
            u = 340 + 12 * x - 4.6 * y
            v = 380 + 9 * y + 2.35 * x - 77 * z
            color = tuple(
                round(a + (b - a) * z / 8) for a, b in zip((20, 68, 62), (223, 78, 20))
            )
            draw.ellipse((u - 5, v - 5, u + 5, v + 5), fill=color)
    img.save(Path(__file__).resolve().parents[1] / "assets/terrain.png")
    for x in (10, 40, 70, 100):
        print(f"| {x} | 30 | {height(x, 30):.2f} |")


if __name__ == "__main__":
    main()
