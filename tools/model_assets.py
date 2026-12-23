"""Generate the synthetic 3D files used by examples/3d-viewer."""

import math
import struct
from pathlib import Path

from terrain import height

OUT = Path(__file__).resolve().parents[1] / "examples/3d-viewer/assets"


def terrain_cloud(path):
    """Binary PCD, z up. No color field, so the viewer colors it by height."""
    points = [(x / 2, y / 2, 2 * height(x / 2, y / 2)) for y in range(120) for x in range(240)]
    head = (
        "# .PCD v0.7 - Point Cloud Data file format\nVERSION 0.7\nFIELDS x y z\nSIZE 4 4 4\n"
        f"TYPE F F F\nCOUNT 1 1 1\nWIDTH {len(points)}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\n"
        f"POINTS {len(points)}\nDATA binary\n"
    )
    path.write_bytes(head.encode() + b"".join(struct.pack("<3f", *p) for p in points))


def knot(path, rings=240, sides=20):
    """Binary PLY mesh of a (2, 3) torus knot with a color per vertex."""

    def center(t):
        r = 2 + math.cos(3 * t)
        return r * math.cos(2 * t), r * math.sin(2 * t), 1.2 * math.sin(3 * t)

    def unit(v):
        n = math.sqrt(sum(c * c for c in v))
        return tuple(c / n for c in v)

    def cross(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    stops = [(20, 44, 43), (46, 139, 122), (232, 176, 75), (213, 100, 61)]
    body = b""
    for i in range(rings):
        t = 2 * math.pi * i / rings
        p, q = center(t), center(t + 0.001)
        tangent = unit([b - a for a, b in zip(p, q)])
        side = unit(cross(tangent, (0, 0, 1)))
        lift = cross(side, tangent)
        # Blend through the stops and back so the seam matches.
        at = (1 - abs(2 * i / rings - 1)) * (len(stops) - 1)
        k = min(int(at), len(stops) - 2)
        color = [round(a + (b - a) * (at - k)) for a, b in zip(stops[k], stops[k + 1])]
        for j in range(sides):
            a = 2 * math.pi * j / sides
            pos = [c + 0.42 * (math.cos(a) * s + math.sin(a) * u) for c, s, u in zip(p, side, lift)]
            body += struct.pack("<3f3B", *pos, *color)
    for i in range(rings):
        for j in range(sides):
            a, b = i * sides + j, i * sides + (j + 1) % sides
            c, d = (a + sides) % (rings * sides), (b + sides) % (rings * sides)
            body += struct.pack("<B3i", 3, a, c, b) + struct.pack("<B3i", 3, b, c, d)
    head = (
        f"ply\nformat binary_little_endian 1.0\nelement vertex {rings * sides}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property uchar red\nproperty uchar green\nproperty uchar blue\n"
        f"element face {2 * rings * sides}\nproperty list uchar int vertex_indices\nend_header\n"
    )
    path.write_bytes(head.encode() + body)


def gear(path, teeth=16):
    """Text OBJ, y up, with quads and per-side polygons and no material file."""
    outline = []
    for i in range(teeth):
        for part, r in [(0, 0.8), (0.2, 1.0), (0.5, 1.0), (0.7, 0.8)]:
            a = 2 * math.pi * (i + part) / teeth
            outline.append((r * math.cos(a), r * math.sin(a), 0.34 * math.cos(a), 0.34 * math.sin(a)))
    lines = ["# Synthetic spur gear", "o gear"]
    for y in (-0.16, 0.16):
        for ox, oz, ix, iz in outline:
            lines += [f"v {ox:.5f} {y} {oz:.5f}", f"v {ix:.5f} {y} {iz:.5f}"]
    n = len(outline)
    for i in range(n):
        j = (i + 1) % n
        a, b, c, d = 2 * i + 1, 2 * j + 1, 2 * (i + n) + 1, 2 * (j + n) + 1
        lines += [
            f"f {a} {c} {d} {b}",
            f"f {a + 1} {b + 1} {d + 1} {c + 1}",
            f"f {c} {c + 1} {d + 1} {d}",
            f"f {a} {b} {b + 1} {a + 1}",
        ]
    path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    terrain_cloud(OUT / "terrain.pcd")
    knot(OUT / "knot.ply")
    gear(OUT / "gear.obj")


if __name__ == "__main__":
    main()
