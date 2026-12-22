"""Generate the fictional logos and route map used by examples/route-rollout."""

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/route-rollout/assets"
BOLD = ROOT / "presentation/vendor/NotoSans-Bold.ttf"
NAVY, PAPER, ORANGE, SLATE = "#1A2238", "#F6F5F1", "#E4572E", "#8A93A8"


def logo(ink, path):
    img = Image.new("RGBA", (600, 144), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # A falcon-wing chevron: two strokes meeting at a point.
    draw.polygon([(8, 112), (64, 24), (88, 24), (40, 112)], fill=ORANGE)
    draw.polygon([(56, 112), (104, 40), (128, 40), (88, 112)], fill=ink)
    draw.text((150, 72), "KESTREL", font=ImageFont.truetype(str(BOLD), 76), fill=ink, anchor="lm")
    img.save(path)


def route_map(path):
    rng = random.Random(7)
    img = Image.new("RGB", (1600, 1000), PAPER)
    draw = ImageDraw.Draw(img)
    for x in range(0, 1600, 80):
        draw.line((x, 0, x, 1000), fill="#E4E2DA", width=2)
    for y in range(0, 1000, 80):
        draw.line((0, y, 1600, y), fill="#E4E2DA", width=2)
    draw.line((0, 760, 1600, 300), fill="#D2CFC4", width=14)  # ring road
    depot = (800, 520)
    hubs = [(-1.9, "#E4572E"), (-0.2, NAVY), (1.6, "#2E8B7A")]
    for angle, color in hubs:
        stops = []
        for i in range(9):
            a = angle + rng.uniform(-0.55, 0.55)
            r = 140 + i * 42 + rng.uniform(-30, 30)
            stops.append((depot[0] + r * math.cos(a) * 1.5, depot[1] + r * math.sin(a)))
        cx = sum(p[0] for p in stops) / len(stops)
        cy = sum(p[1] for p in stops) / len(stops)
        stops.sort(key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
        near = min(range(len(stops)), key=lambda i: math.dist(stops[i], depot))
        stops = stops[near:] + stops[:near]
        # The legacy route criss-crosses; the optimized loop circles its cluster once.
        legacy = [depot] + rng.sample(stops, len(stops)) + [depot]
        draw.line(legacy, fill=SLATE, width=3)
        loop = [depot] + stops + [depot]
        draw.line(loop, fill=color, width=9, joint="curve")
        for x, y in stops:
            draw.ellipse((x - 13, y - 13, x + 13, y + 13), fill="white", outline=color, width=6)
    draw.rectangle((depot[0] - 26, depot[1] - 26, depot[0] + 26, depot[1] + 26), fill=NAVY)
    img.save(path)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    logo(NAVY, OUT / "kestrel.png")
    logo("#FFFFFF", OUT / "kestrel-light.png")
    route_map(OUT / "route-map.png")


if __name__ == "__main__":
    main()
