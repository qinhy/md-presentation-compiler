"""Read local 3D files, normalize them for the web viewer and draw a matching still."""

import struct
from dataclasses import dataclass
from io import BytesIO
from math import cos, radians, sin, tan
from pathlib import PurePosixPath

import numpy as np
from PIL import Image
from PIL.PngImagePlugin import PngInfo

FORMATS = {".pcd": "z", ".ply": "z", ".stl": "z", ".obj": "y"}
# Rows map the source axes to a right-handed, z-up frame.
UP = {
    "z": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
    "-z": [[1, 0, 0], [0, -1, 0], [0, 0, -1]],
    "y": [[1, 0, 0], [0, 0, -1], [0, 1, 0]],
    "-y": [[1, 0, 0], [0, 0, 1], [0, -1, 0]],
    "x": [[0, 1, 0], [0, 0, 1], [1, 0, 0]],
    "-x": [[0, 0, 1], [0, 1, 0], [-1, 0, 0]],
}
STAMP = "mdpres-preview"
YAW, PITCH, FOV = -60.0, 28.0, 30.0


def is_model(name):
    return PurePosixPath(name.lower()).suffix in FORMATS


@dataclass
class Mesh:
    points: np.ndarray
    colors: np.ndarray | None = None
    faces: np.ndarray | None = None


# --- Readers -----------------------------------------------------------------


def _dtype(fields, order="<"):
    # Generated names keep repeated or empty source names from colliding.
    return np.dtype([(f"f{i}", order + kind) for i, (_, kind) in enumerate(fields)])


def _column(table, fields, *names):
    for i, (name, _) in enumerate(fields):
        if name in names:
            return table[f"f{i}"]
    return None


def _xyz(table, fields):
    axes = [_column(table, fields, axis) for axis in "xyz"]
    if any(axis is None for axis in axes):
        raise ValueError("needs x, y and z fields")
    return np.column_stack([np.asarray(a, dtype=np.float64) for a in axes])


def _text_table(lines, fields):
    """Parse whitespace-separated rows into the declared column types."""
    try:
        data = np.array([line.split() for line in lines], dtype=np.float64)
    except ValueError as ex:
        raise ValueError("has malformed data rows") from ex
    if data.ndim != 2 or data.shape[1] != len(fields):
        raise ValueError("has rows that do not match its header")
    table = np.empty(len(data), _dtype(fields))
    for i in range(len(fields)):
        table[f"f{i}"] = data[:, i]
    return table


def _fan(polygons):
    return [(p[0], p[i], p[i + 1]) for p in polygons for i in range(1, len(p) - 1)]


def _unlzf(data, size):
    out = bytearray()
    i = 0
    while i < len(data):
        ctrl = data[i]
        i += 1
        if ctrl < 32:
            out += data[i : i + ctrl + 1]
            i += ctrl + 1
            continue
        length = ctrl >> 5
        if length == 7:
            length += data[i]
            i += 1
        start = len(out) - ((ctrl & 31) << 8) - data[i] - 1
        i += 1
        length += 2
        if start < 0:
            raise ValueError("has corrupt compressed data")
        while length:  # A run may overlap the bytes it is producing.
            chunk = out[start : start + length]
            out += chunk
            start += len(chunk)
            length -= len(chunk)
    if len(out) != size:
        raise ValueError("has corrupt compressed data")
    return bytes(out)


def read_pcd(data):
    head = {}
    pos = 0
    while "DATA" not in head:
        end = data.find(b"\n", pos)
        if end < 0:
            raise ValueError("has no DATA header")
        line = data[pos:end].decode("ascii", "replace").strip()
        pos = end + 1
        if line and not line.startswith("#"):
            key, *values = line.split()
            head[key.upper()] = values
    names = head["FIELDS"]
    counts = [int(n) for n in head.get("COUNT", ["1"] * len(names))]
    kinds = [t.lower() + s for t, s in zip(head["TYPE"], head["SIZE"])]
    if not len(names) == len(counts) == len(kinds):
        raise ValueError("has inconsistent field headers")
    fields = [
        (name if n == 1 else "", kind)
        for name, kind, n in zip(names, kinds, counts)
        for _ in range(n)
    ]
    total = int(head["POINTS"][0]) if "POINTS" in head else int(head["WIDTH"][0]) * int(head["HEIGHT"][0])
    dtype = _dtype(fields)
    mode = head["DATA"][0].lower()
    if mode == "ascii":
        lines = [x for x in data[pos:].decode("ascii").splitlines() if x.strip()]
        table = _text_table(lines[:total], fields)
    elif mode == "binary":
        table = np.frombuffer(data[pos : pos + total * dtype.itemsize], dtype)
    elif mode == "binary_compressed":
        packed, size = struct.unpack_from("<II", data, pos)
        if size != total * dtype.itemsize:
            raise ValueError("has corrupt compressed data")
        raw = _unlzf(data[pos + 8 : pos + 8 + packed], size)
        table = np.empty(total, dtype)
        at = 0
        for i, (_, kind) in enumerate(fields):  # Compressed files store columns.
            table[f"f{i}"] = np.frombuffer(raw, "<" + kind, total, at)
            at += total * np.dtype(kind).itemsize
    else:
        raise ValueError(f"uses unsupported DATA {mode}")
    if len(table) != total:
        raise ValueError("is truncated")
    colors = None
    rgb = _column(table, fields, "rgb", "rgba")
    if rgb is not None and rgb.dtype.itemsize == 4:
        bits = np.ascontiguousarray(rgb).view("<u4")  # Packed 0x00RRGGBB, often typed as float.
        colors = np.column_stack([(bits >> n) & 255 for n in (16, 8, 0)]).astype(np.uint8)
    return Mesh(_xyz(table, fields), colors)


PLY = {
    "char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1",
    "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
    "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
    "float": "f4", "float32": "f4", "double": "f8", "float64": "f8",
}  # fmt: skip


def _ply_lists(data, pos, count, props, order):
    """Read rows that contain at least one list. Return one dict per property set."""
    # Triangle-only files are common, so try one fixed-size record per face first.
    if len(props) == 1 and count:
        _, size, item = props[0]
        dtype = np.dtype([("n", order + size), ("v", order + item, (3,))])
        if len(data) >= pos + count * dtype.itemsize:
            rows = np.frombuffer(data, dtype, count, pos)
            if (rows["n"] == 3).all():
                return {props[0][0]: rows["v"]}, pos + count * dtype.itemsize
    lists = {name: [] for name, size, _ in props if size}
    for _ in range(count):
        for name, size, item in props:
            n = 1
            if size:
                n = int(np.frombuffer(data, order + size, 1, pos)[0])
                pos += np.dtype(size).itemsize
            if size:
                lists[name].append(np.frombuffer(data, order + item, n, pos).tolist())
            pos += n * np.dtype(item).itemsize
    return lists, pos


def _ply_text_lists(lines, props):
    lists = {name: [] for name, size, _ in props if size}
    for line in lines:
        words = line.split()
        at = 0
        for name, size, _ in props:
            n = 1
            if size:
                n = int(words[at])
                at += 1
                values = [int(float(w)) for w in words[at : at + n]]
                if len(values) != n:
                    raise ValueError("has malformed data rows")
                lists[name].append(values)
            at += n
    return lists


def read_ply(data):
    end = data.find(b"end_header")
    if not data.startswith(b"ply") or end < 0:
        raise ValueError("has no PLY header")
    mode = None
    elements = []
    for line in data[:end].decode("ascii", "replace").splitlines():
        words = line.split()
        if not words:
            continue
        if words[0] == "format":
            mode = words[1]
        elif words[0] == "element":
            elements.append((words[1], int(words[2]), []))
        elif words[0] == "property":
            if words[1] == "list":
                prop = (words[4], PLY[words[2]], PLY[words[3]])
            else:
                prop = (words[2], None, PLY[words[1]])
            elements[-1][2].append(prop)
    pos = data.index(b"\n", end) + 1
    if mode not in ("ascii", "binary_little_endian", "binary_big_endian"):
        raise ValueError(f"uses unsupported format {mode}")
    order = ">" if mode == "binary_big_endian" else "<"
    rows = [x for x in data[pos:].decode("ascii").splitlines() if x.strip()] if mode == "ascii" else []
    points = colors = faces = None
    for name, count, props in elements:
        lists, table = {}, None
        fields = [(p, item) for p, _, item in props]
        scalar = not any(size for _, size, _ in props)
        if mode == "ascii":
            part, rows = rows[:count], rows[count:]
            if len(part) != count:
                raise ValueError("is truncated")
            if not scalar:
                lists = _ply_text_lists(part, props)
            elif count:
                table = _text_table(part, fields)
        elif scalar:
            table = np.frombuffer(data, _dtype(fields, order), count, pos)
            pos += table.nbytes
        else:
            lists, pos = _ply_lists(data, pos, count, props, order)
        if name == "vertex" and table is not None:
            points = _xyz(table, fields)
            rgb = [_column(table, fields, c, "diffuse_" + c) for c in ("red", "green", "blue")]
            if all(c is not None for c in rgb):
                colors = np.column_stack(rgb)
                if colors.dtype.kind == "f":
                    colors = np.clip(colors, 0, 1) * 255
                elif colors.dtype.itemsize == 2:
                    colors = colors >> 8
                colors = colors.astype(np.uint8)
        elif name == "face":
            found = lists.get("vertex_indices", lists.get("vertex_index"))
            if found is not None and len(found):
                faces = found if isinstance(found, np.ndarray) else _fan(found)
    if points is None:
        raise ValueError("has no vertices")
    return Mesh(points, colors, faces)


def read_obj(data):
    points, colors, polygons = [], [], []
    text = data.decode("utf-8", "replace").replace("\\\r\n", " ").replace("\\\n", " ")
    for line in text.splitlines():
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        if words[0] == "v":
            values = [float(w) for w in words[1:]]
            if len(values) < 3:
                raise ValueError("has malformed vertices")
            points.append(values[:3])
            if len(values) >= 6:
                colors.append(values[3:6])
        elif words[0] == "f":
            refs = [int(w.split("/")[0]) for w in words[1:]]
            if 0 in refs:
                raise ValueError("has a face with an invalid vertex index")
            polygons.append([r - 1 if r > 0 else len(points) + r for r in refs])
    if not points:
        raise ValueError("has no vertices")
    rgb = None
    if len(colors) == len(points):
        rgb = (np.clip(np.array(colors), 0, 1) * 255).round().astype(np.uint8)
    return Mesh(np.array(points), rgb, _fan(polygons) or None)


def read_stl(data):
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else -1
    if len(data) == 84 + 50 * count:
        dtype = np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
        corners = np.frombuffer(data, dtype, count, 84)["v"].reshape(-1, 3)
    else:
        lines = (line.split() for line in data.decode("ascii", "replace").splitlines())
        corners = np.array([w[1:4] for w in lines if w and w[0] == "vertex"], dtype=np.float64)
    if not len(corners) or len(corners) % 3:
        raise ValueError("has no complete triangles")
    points, index = np.unique(corners.astype(np.float64), axis=0, return_inverse=True)
    return Mesh(points, None, index.reshape(-1, 3))


READERS = {".pcd": read_pcd, ".ply": read_ply, ".obj": read_obj, ".stl": read_stl}


def read(path):
    suffix = path.suffix.lower()
    try:
        mesh = READERS[suffix](path.read_bytes())
        if mesh.faces is not None:
            mesh.faces = np.asarray(mesh.faces, dtype=np.int64).reshape(-1, 3)
            if mesh.faces.min() < 0 or mesh.faces.max() >= len(mesh.points):
                raise ValueError("has a face with an invalid vertex index")
        good = np.isfinite(mesh.points).all(axis=1)
        if mesh.faces is None:  # Organized clouds mark missing returns with NaN.
            mesh.points = mesh.points[good]
            mesh.colors = None if mesh.colors is None else mesh.colors[good]
        elif not good.all():
            raise ValueError("has non-finite vertices")
        if not len(mesh.points):
            raise ValueError("has no valid points")
    except ValueError as ex:
        raise ValueError(f"3D file {path.name} {ex}") from ex
    except (KeyError, IndexError, struct.error) as ex:
        raise ValueError(f"3D file {path.name} is malformed: {ex!r}") from ex
    return mesh


# --- Normalization -----------------------------------------------------------


def hexrgb(color):
    return np.array([int(color[i : i + 2], 16) for i in (1, 3, 5)], dtype=float)


def window(background, ink):
    """A slight tint of the ink sets the viewer window apart from the slide."""
    mix = hexrgb(background) * 0.94 + hexrgb(ink) * 0.06
    return "#" + "".join(f"{round(c):02X}" for c in mix)


def view_axes():
    """Right, up and toward-viewer directions of the initial camera."""
    y, p = radians(YAW), radians(PITCH)
    back = np.array([cos(p) * cos(y), cos(p) * sin(y), sin(p)])
    right = np.array([-sin(y), cos(y), 0.0])
    return np.array([right, np.cross(back, right), back])


def prepare(path, up, limit, low, high, solid):
    """Center and scale to a unit sphere, thin large clouds and assign colors."""
    mesh = read(path)
    total = len(mesh.points)
    if total > limit:
        if mesh.faces is not None:
            raise ValueError(
                f"3D file {path.name} has {total:,} vertices, above max_vertices {limit:,}. Simplify the mesh or raise the limit"
            )
        keep = np.arange(limit) * total // limit
        mesh.points = mesh.points[keep]
        mesh.colors = None if mesh.colors is None else mesh.colors[keep]
    pts = mesh.points @ np.array(UP[up or FORMATS[path.suffix.lower()]], dtype=float).T
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    pts = pts - (lo + hi) / 2
    pts /= np.linalg.norm(pts, axis=1).max() or 1
    if mesh.colors is None:
        if mesh.faces is None:
            z = pts[:, 2:]
            t = (z - z.min()) / (np.ptp(z) or 1)
            mesh.colors = (hexrgb(low) * (1 - t) + hexrgb(high) * t).round().astype(np.uint8)
        else:
            mesh.colors = np.tile(hexrgb(solid).astype(np.uint8), (len(pts), 1))
    mesh.points = pts.astype("<f4")
    return mesh, total


def pack(mesh):
    """float32 xyz, then uint8 rgba, then uint32 triangle indices."""
    rgba = np.column_stack([mesh.colors, np.full(len(mesh.colors), 255, np.uint8)])
    faces = b"" if mesh.faces is None else mesh.faces.astype("<u4").tobytes()
    return mesh.points.tobytes() + rgba.astype(np.uint8).tobytes() + faces


def camera(mesh, aspect):
    """Closest distance that frames every point, and a point size relative to height."""
    x, y, toward = view_axes() @ mesh.points.T.astype(float)
    t = tan(radians(FOV / 2)) * 0.86
    distance = max(1.2, float((np.maximum(abs(x) / aspect, abs(y)) / t + toward).max()))
    return round(distance, 4), round(min(0.02, max(0.0022, 0.7 / len(mesh.points) ** 0.5)), 5)


# --- Still image -------------------------------------------------------------


class Canvas:
    def __init__(self, w, h, paper):
        self.w, self.h = w, h
        self.rgb = np.tile(hexrgb(paper).astype(np.uint8), (w * h, 1))
        self.depth = np.full(w * h, np.inf)

    def put(self, x, y, z, rgb):
        ok = (x >= 0) & (x < self.w) & (y >= 0) & (y < self.h)
        at = y[ok] * self.w + x[ok]
        z, rgb = z[ok], rgb[ok]
        near = z < self.depth[at]
        at, z, rgb = at[near], z[near], rgb[near]
        order = np.argsort(-z, kind="stable")  # With repeated indices the last write wins.
        self.depth[at[order]] = z[order]
        self.rgb[at[order]] = rgb[order]


def _draw_points(canvas, x, y, z, rgb, size):
    r = max(1, int(np.ceil(size.max() / 2)))
    px, py = np.floor(x).astype(int), np.floor(y).astype(int)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            hit = (px + dx + 0.5 - x) ** 2 + (py + dy + 0.5 - y) ** 2 <= (size / 2) ** 2
            if dx == dy == 0:
                hit[:] = True
            canvas.put(px[hit] + dx, py[hit] + dy, z[hit], rgb[hit])


def _draw_faces(canvas, x, y, z, rgb, faces, light):
    tri = np.stack([x, y], axis=1)[faces]
    inv = 1 / z[faces]  # Perspective-correct depth interpolates linearly as 1/z.
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    low = np.floor(tri.min(axis=1)).astype(int)
    span = (np.ceil(tri.max(axis=1)).astype(int) - low).max(axis=1)
    bucket = np.ceil(np.log2(np.maximum(span, 1))).astype(int)
    for level in np.unique(bucket[area != 0]):
        k = 2 ** int(level)
        gy, gx = (g.ravel() for g in np.mgrid[0:k, 0:k])
        ids = np.flatnonzero((bucket == level) & (area != 0))
        step = max(1, 2_000_000 // (k * k))
        for part in (ids[i : i + step] for i in range(0, len(ids), step)):
            px, py = low[part, :1] + gx, low[part, 1:] + gy
            sx, sy = px + 0.5, py + 0.5

            def edge(p, q):
                return ((q[part, :1] - p[part, :1]) * (sy - p[part, 1:])
                        - (q[part, 1:] - p[part, 1:]) * (sx - p[part, :1])) / area[part, None]

            u, v, w = edge(b, c), edge(c, a), edge(a, b)
            row, col = np.nonzero((u >= 0) & (v >= 0) & (w >= 0))
            if not len(row):
                continue
            f = part[row]
            bary = np.stack([u[row, col], v[row, col], w[row, col]], axis=1) * inv[f]
            depth = 1 / bary.sum(axis=1)
            shade = (bary[..., None] * rgb[faces[f]]).sum(axis=1) * depth[:, None] * light[f, None]
            canvas.put(px[row, col], py[row, col], depth, np.clip(shade, 0, 255).astype(np.uint8))


def poster(mesh, w, h, paper, distance, point, stamp=""):
    """Draw the viewer's opening frame at twice the size, then smooth it down."""
    scale = 2
    W, H = w * scale, h * scale
    canvas = Canvas(W, H, paper)
    right, upward, toward = view_axes() @ mesh.points.T.astype(float)
    z = distance - toward
    focal = H / 2 / tan(radians(FOV / 2))
    x, y = W / 2 + right * focal / z, H / 2 - upward * focal / z
    rgb = mesh.colors.astype(float)
    if mesh.faces is None:
        size = np.maximum(point * H * distance / z, scale)
        _draw_points(canvas, x, y, z, mesh.colors, size)
    else:
        p = np.stack([right, upward, toward], axis=1)[mesh.faces]
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-20)[:, None]
        eye = np.array([0, 0, distance]) - p.mean(axis=1)
        n[(n * eye).sum(axis=1) < 0] *= -1
        key = np.array([0.35, 0.55, 0.76])
        light = 0.38 + 0.67 * np.maximum(n @ (key / np.linalg.norm(key)), 0)
        _draw_faces(canvas, x, y, z, rgb, mesh.faces, light)
    img = Image.fromarray(canvas.rgb.reshape(H, W, 3), "RGB").resize((w, h), Image.Resampling.BOX)
    buf = BytesIO()
    info = PngInfo()
    if stamp:
        info.add_text(STAMP, stamp)
    img.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


def read_stamp(path):
    """The fingerprint in a generated preview, or an empty string for any other file."""
    try:
        with Image.open(path) as img:
            return str(img.info.get(STAMP, ""))
    except (OSError, ValueError, SyntaxError):
        return ""
