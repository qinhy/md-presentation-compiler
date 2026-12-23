import shutil
import struct
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pptx import Presentation

from presentation import geometry
from presentation.cli import main
from presentation.compiler import Project
from presentation.source import parse

ROOT = Path(__file__).resolve().parents[1]
XYZ = [(0, 0, 0), (1, 0, 0), (0, 2, 0), (0, 0, 3)]
RGB = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (9, 8, 7)]
TRIANGLES = [(0, 1, 2), (0, 1, 3)]
PACKED = [r << 16 | g << 8 | b for r, g, b in RGB]


def pcd(mode):
    head = "VERSION 0.7\nFIELDS x y z rgb\nSIZE 4 4 4 4\nTYPE F F F {}\nCOUNT 1 1 1 1\nWIDTH 4\nHEIGHT 1\nPOINTS 4\nDATA {}\n"
    if mode == "ascii":
        rows = "".join(f"{x} {y} {z} {c}\n" for (x, y, z), c in zip(XYZ, PACKED))
        return (head.format("U", mode) + rows).encode()
    if mode == "binary":
        rows = b"".join(struct.pack("<3fI", *p, c) for p, c in zip(XYZ, PACKED))
        return head.format("F", mode).encode() + rows
    raw = b"".join(struct.pack("<4f", *axis) for axis in zip(*XYZ)) + struct.pack("<4I", *PACKED)
    packed = b"".join(
        bytes([len(raw[i : i + 32]) - 1]) + raw[i : i + 32] for i in range(0, len(raw), 32)
    )
    return head.format("F", mode).encode() + struct.pack("<II", len(packed), len(raw)) + packed


def ply(mode, extra=False):
    order = ">" if "big" in mode else "<"
    head = (
        f"ply\nformat {mode} 1.0\ncomment test\nelement vertex 4\nproperty float x\nproperty float y\n"
        "property float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\n"
        "element face 2\n" + ("property uchar flag\n" if extra else "")
        + "property list uchar int vertex_indices\nend_header\n"
    ).encode()
    if mode == "ascii":
        rows = [" ".join(map(str, (*p, *c))) for p, c in zip(XYZ, RGB)]
        rows += [("7 " if extra else "") + "3 " + " ".join(map(str, t)) for t in TRIANGLES]
        return head + "\n".join(rows).encode()
    body = b"".join(struct.pack(order + "3f3B", *p, *c) for p, c in zip(XYZ, RGB))
    for t in TRIANGLES:
        body += (b"\7" if extra else b"") + struct.pack(order + "B3i", 3, *t)
    return head + body


@pytest.mark.parametrize("mode", ["ascii", "binary", "binary_compressed"])
def test_pcd(mode):
    mesh = geometry.read_pcd(pcd(mode))
    assert mesh.points.tolist() == [list(p) for p in XYZ]
    assert mesh.colors.tolist() == [list(c) for c in RGB] and mesh.faces is None


def test_lzf_overlapping_reference():
    # One literal "ab", then a reference two bytes back that yields six bytes.
    assert geometry._unlzf(bytes([1]) + b"ab" + bytes([(4 << 5), 1]), 8) == b"abababab"
    with pytest.raises(ValueError, match="corrupt"):
        geometry._unlzf(bytes([(4 << 5), 9]), 6)


@pytest.mark.parametrize("extra", [False, True])
@pytest.mark.parametrize("mode", ["ascii", "binary_little_endian", "binary_big_endian"])
def test_ply(mode, extra):
    mesh = geometry.read_ply(ply(mode, extra))
    assert mesh.points.tolist() == [list(p) for p in XYZ]
    assert mesh.colors.tolist() == [list(c) for c in RGB]
    assert np.array(mesh.faces).tolist() == [list(t) for t in TRIANGLES]


def test_obj_polygons_and_relative_indices():
    mesh = geometry.read_obj(b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1/1/1 2//1 3 4 # quad\nf -4 -3 -2\n")
    assert mesh.faces == [(0, 1, 2), (0, 2, 3), (0, 1, 2)]


def test_stl_text_and_binary_match():
    corners = [[XYZ[i] for i in t] for t in TRIANGLES]
    text = "solid a\n" + "".join(
        "facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in c) + "endloop\nendfacet\n"
        for c in corners
    )
    binary = b"solid".ljust(80) + struct.pack("<I", 2)
    for c in corners:
        binary += struct.pack("<12fH", 0, 0, 0, *(v for p in c for v in p), 0)
    a, b = geometry.read_stl(text.encode()), geometry.read_stl(binary)
    assert a.points.tolist() == b.points.tolist() and len(a.points) == 4
    assert a.faces.tolist() == b.faces.tolist()


@pytest.mark.parametrize("up", geometry.UP)
def test_up_axes_are_rotations(up):
    turn = np.array(geometry.UP[up])
    axis = np.zeros(3)
    axis["xyz".index(up[-1])] = -1 if up[0] == "-" else 1
    assert np.linalg.det(turn) == pytest.approx(1)
    assert (turn @ axis).tolist() == [0, 0, 1]


@pytest.mark.parametrize(
    "name, data",
    [
        ("a.pcd", b"nothing"),
        ("a.pcd", pcd("binary")[:-3]),
        ("a.pcd", pcd("ascii").replace(b"FIELDS x", b"FIELDS q")),
        ("a.ply", ply("binary_little_endian")[:-3]),
        ("a.ply", ply("ascii").replace(b"3 0 1 3", b"3 0 1 9")),
        ("a.obj", b"v 0 0 0\nf 1 2 3\n"),
        ("a.obj", b"v 0 zero 0\n"),
        ("a.stl", b"solid empty\nendsolid\n"),
    ],
)
def test_bad_files_name_the_file(tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    with pytest.raises(ValueError, match=f"3D file {name}"):
        geometry.read(tmp_path / name)


def test_nan_points_are_dropped(tmp_path):
    file = tmp_path / "a.pcd"
    file.write_bytes(pcd("ascii").replace(b"1 0 0 ", b"nan nan nan "))
    mesh = geometry.read(file)
    assert len(mesh.points) == len(mesh.colors) == 3


def test_still_hides_far_faces():
    # A small red triangle lies nearer to the camera than a large blue one.
    toward = geometry.view_axes()[2]
    base = np.array([(-1, -1), (1, -1), (0, 1)]) @ geometry.view_axes()[:2]
    points = np.vstack([base * 0.3 + toward * 0.3, base * 0.8])
    for faces in ([(0, 1, 2), (3, 4, 5)], [(3, 4, 5), (0, 1, 2)]):
        colors = np.array([(255, 0, 0)] * 3 + [(0, 0, 255)] * 3, np.uint8)
        mesh = geometry.Mesh(points.astype("<f4"), colors, np.array(faces))
        img = Image.open(BytesIO(geometry.poster(mesh, 200, 200, "#FFFFFF", 4, 0.01)))
        r, g, b = img.getpixel((100, 100))
        assert r > 100 and g == b == 0
        assert img.getpixel((100, 140))[2] > 100
        assert img.getpixel((2, 2)) == (255, 255, 255)


@pytest.fixture
def deck(tmp_path):
    (tmp_path / "part.PLY").write_bytes(ply("ascii"))
    file = tmp_path / "content.md"
    file.write_text('# Part\n\n![A "small" part](part.PLY "up=-y")\n', encoding="utf-8")
    return file


def test_model_block(deck):
    block = parse(deck.read_bytes()).blocks[1]
    assert (block.kind, block.up, block.asset) == ("model", "-y", "part.PLY")
    ir = Project(deck).build()
    e = next(e for e in ir.slides[0].elements if e.type == "model")
    assert e.view.points == 4 and e.view.triangles == 2 and "2 triangles" in e.view.label
    blob = (deck.parent / "build/resources" / e.view.asset).read_bytes()
    assert len(blob) == 4 * 16 + 2 * 12
    html = (deck.parent / "dist/web/index.html").read_text(encoding="utf-8")
    assert html.count(f'id="model-{e.view.asset}"') == 1 and "A &quot;small&quot; part" in html
    assert "webgl2" in html and "<script src=" not in html
    slide = Presentation(str(deck.parent / "dist/presentation.pptx")).slides[0]
    assert [s.shape_type for s in slide.shapes].count(13) == 1
    check = Project(deck)
    check.build(verify_only=True)
    assert check.log[-2:] == ["web: verified", "pptx: verified"]


def test_model_change_rebuilds(deck):
    first = Project(deck).compile()
    (deck.parent / "part.PLY").write_bytes(ply("ascii").replace(b"0 0 3", b"0 0 5"))
    assert Project(deck).compile().models != first.models


def test_bad_up_option(deck):
    deck.write_text('![x](part.PLY "up=w")')
    with pytest.raises(ValueError, match="up=y"):
        parse(deck.read_bytes())


def test_viewer_code_only_when_needed(deck):
    deck.write_text("# Plain")
    Project(deck).build("web")
    assert "webgl2" not in (deck.parent / "dist/web/index.html").read_text(encoding="utf-8")


def test_vertex_limit(deck):
    (deck.parent / "view-rules.yaml").write_text("max_vertices: 1000\n")
    rows = "".join(f"v {i} {i % 7} {i % 5}\n" for i in range(2500))
    (deck.parent / "big.obj").write_text(rows)
    deck.write_text("# Big\n\n![Big](big.obj)")
    ir = Project(deck).compile()
    view = next(e.view for e in ir.slides[0].elements if e.view)
    assert view.points == 1000 and "1,000 of 2,500 points" in view.label
    (deck.parent / "big.obj").write_text(rows + "f 1 2 3\n")
    with pytest.raises(ValueError, match="max_vertices"):
        Project(deck).compile()


def test_3d_example(tmp_path):
    shutil.copytree(ROOT / "examples/3d-viewer", tmp_path / "deck",
                    ignore=shutil.ignore_patterns("build", "dist"))
    ir = Project(tmp_path / "deck/content.md").build()
    views = [e.view for page in ir.slides for e in page.elements if e.view]
    assert [(v.points, v.triangles) for v in views] == [(28800, 0), (4800, 9600), (256, 512)]


LINKED = '# Part\n\n[![A "small" part](part.preview.png)](part.PLY "up=-y")\n'


def test_linked_preview_keeps_the_block_id(deck):
    plain = parse(deck.read_bytes()).blocks[1]
    linked = parse(LINKED.encode()).blocks[1]
    assert linked.preview == "part.preview.png"
    assert linked.model_copy(update={"preview": ""}) == plain


@pytest.mark.parametrize("text", ["[![x](a.png)](b.html)", "[![x](a.ply)](b.ply)", "[![x](a.png)](b.ply) more"])
def test_other_linked_images_are_rejected(text):
    with pytest.raises(ValueError):
        parse(text.encode())


def test_previews(deck):
    root = deck.parent
    png = root / "part.preview.png"
    deck.write_text(LINKED, encoding="utf-8")
    job = Project(deck)
    job.build()
    assert any("is missing" in line for line in job.log) and not png.exists()
    assert main(["previews", str(deck)]) == 0
    assert Image.open(png).size == (1280, 800)
    job = Project(deck)
    job.build()
    assert not any("warning" in line for line in job.log)
    job = Project(deck)
    job.write_previews()
    assert job.log[-1] == "part.preview.png: current"
    (root / "part.PLY").write_bytes(ply("ascii").replace(b"0 0 3", b"0 0 5"))
    job = Project(deck)
    job.compile()
    assert any("out of date" in line for line in job.log)
    job = Project(deck)
    job.write_previews()
    assert job.log[-1] == "part.preview.png: written"


def test_previews_keep_other_pictures(deck):
    png = deck.parent / "part.preview.png"
    Image.new("RGB", (9, 9), "red").save(png)
    before = png.read_bytes()
    deck.write_text(LINKED, encoding="utf-8")
    job = Project(deck)
    job.compile()
    assert not any("warning" in line for line in job.log)
    assert main(["previews", str(deck)]) == 2 and png.read_bytes() == before
    assert main(["previews", str(deck), "--force"]) == 0 and png.read_bytes() != before


@pytest.mark.parametrize("name", ["../out.png", "part.jpg"])
def test_preview_target_is_checked(deck, name):
    deck.write_text(LINKED.replace("part.preview.png", name), encoding="utf-8")
    with pytest.raises(ValueError, match="inside the project"):
        Project(deck).write_previews()
    assert not (deck.parent / name).exists()


def test_previews_cannot_share_a_file(deck):
    deck.write_text(LINKED + "\n" + LINKED.split("\n\n")[1].replace("up=-y", "up=x"), encoding="utf-8")
    with pytest.raises(ValueError, match="share the preview"):
        Project(deck).write_previews()


def test_previews_suggest_the_linked_form(deck):
    job = Project(deck)
    job.write_previews()
    assert '[![A "small" part](part.preview.png)](part.PLY "up=-y")' in job.log[-1]
