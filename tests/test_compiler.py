import json
import shutil
from pathlib import Path

import jsonschema
import pytest
from PIL import Image
from pptx import Presentation

from presentation import layout, powerpoint
from presentation.cli import main
from presentation.compiler import SCHEMAS, Project, dump
from presentation.models import Node, Rules, Style
from presentation.planner import plan, validate
from presentation.source import parse
from presentation.typography import Faces, wrap

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def source(tmp_path):
    file = tmp_path / "content.md"
    file.write_text(
        "# Trial\n\nHello world\n\n## Two\n\n- Red\n- Green\n", encoding="utf-8"
    )
    return file


def test_full_example(tmp_path):
    for file in ("content.md", "style.yaml", "view-rules.yaml"):
        shutil.copy(ROOT / file, tmp_path)
    shutil.copytree(ROOT / "assets", tmp_path / "assets")
    job = Project(tmp_path / "content.md")
    ir = job.build()
    assert len(ir.slides) == 6
    for name, model in SCHEMAS.items():
        schema = json.loads((ROOT / "schemas" / f"{name}.schema.json").read_bytes())
        assert schema == model.model_json_schema()
        jsonschema.Draft202012Validator.check_schema(schema)
    for filename, schema in [
        ("document", "document"),
        ("validated-plan", "presentation-plan"),
        ("presentation-ir", "presentation-ir"),
    ]:
        jsonschema.validate(
            json.loads((tmp_path / "build" / f"{filename}.json").read_bytes()),
            SCHEMAS[schema].model_json_schema(),
        )
    ppt = Presentation(str(tmp_path / "dist/presentation.pptx"))
    assert any(shape.has_table for shape in ppt.slides[4].shapes)
    assert any("山峰" in s.text for s in ppt.slides[5].shapes if s.has_text_frame)
    assert any(s.shape_type == 13 for s in ppt.slides[2].shapes)
    assert all(any(s.has_text_frame for s in page.shapes) for page in ppt.slides)
    html = (tmp_path / "dist/web/index.html").read_text(encoding="utf-8")
    assert html.count("data-slide-id=") == 6 and "data:image/png;base64" in html
    assert "data:font/otf;base64" in html and "<script src=" not in html


def test_breaks_and_fences():
    doc = parse(b"---\ntitle: Demo\n---\n# Demo\n\n```\n---\n```\n\n---\n\nSecond")
    assert len(plan(doc).slides) == 2 and doc.blocks[1].text == "---"
    assert doc.blocks[0].line == 4
    p = plan(doc)
    p.slides.reverse()
    with pytest.raises(ValueError, match="forced break"):
        validate(doc, p, Rules())


def test_stable_references():
    a = parse(b"## Results {#scores}\n\nCorrect")
    b = parse(b"## New\n\nMore\n\n## Scores {#scores}\n\nCorrect")
    assert [v.id for v in a.blocks] == [v.id for v in b.blocks[-2:]]


@pytest.mark.parametrize(
    "change", ["unknown", "duplicate", "omit", "wrong_kind", "stale"]
)
def test_bad_plan(source, change):
    doc = parse(source.read_bytes())
    p = plan(doc)
    node = p.slides[0].layout.children[1]
    if change == "unknown":
        node.source = "unknown"
    elif change == "duplicate":
        p.slides[0].layout.children.append(node)
    elif change == "omit":
        p.slides.pop()
    elif change == "wrong_kind":
        node.type = "table"
    else:
        p.source_hash = "old"
    with pytest.raises(ValueError):
        validate(doc, p, Rules())


def test_composition(source):
    job = Project(source)
    p = plan(job.inspect())
    p.slides[1].layout.type = "row"
    p.slides[1].layout.ratios = [1, 2]
    job.planfile.write_bytes(dump(p))
    ir = job.compile()
    x = [e.bounds.x for e in ir.slides[1].elements if e.source]
    assert x[0] < x[1] == x[2]
    with pytest.raises(ValueError):
        Node(type="row", children=[Node(type="text", source="p")], ratios=[1, 2])


def test_resume_after_partial_failure(source, monkeypatch):
    with monkeypatch.context() as m:

        def broken(*args):
            raise RuntimeError("controlled failure")

        m.setattr(powerpoint, "render", broken)
        with pytest.raises(RuntimeError):
            Project(source).build()
    job = Project(source)
    assert job.state["pptx"]["status"] == "failed"
    job.build()
    assert job.log == [
        "parse: cached",
        "plan: cached",
        "compile: cached",
        "web: cached",
        "pptx: built",
    ]


def test_corrupt_output(source):
    job = Project(source)
    job.build()
    (source.parent / "dist/web/index.html").write_bytes(b"broken")
    with pytest.raises(ValueError, match="altered"):
        Project(source).build(verify_only=True)
    job = Project(source)
    job.build()
    assert job.log[-2:] == ["web: built", "pptx: cached"]


def test_missing_resource_recovered(source):
    job = Project(source)
    ir = job.build()
    asset = source.parent / "build/resources" / next(iter(ir.fonts.values()))
    asset.unlink()
    job = Project(source)
    assert job.build() == ir
    assert "compile: built" in job.log and asset.exists()


def test_asset_change(source):
    source.write_text("# Image\n\n![test](test.png)")
    image = source.parent / "test.png"
    with pytest.raises(ValueError, match="Missing file"):
        Project(source).build()
    Image.new("RGB", (50, 40), "blue").save(image)
    first = Project(source).compile()
    Image.new("RGB", (50, 40), "red").save(image)
    assert Project(source).compile().images != first.images


def test_path_escape(source):
    source.write_text("# Image\n\n![test](../test.png)")
    with pytest.raises(ValueError, match="outside project"):
        Project(source).compile()


def test_escaped_html(source):
    source.write_text("# <script>alert(7)</script>")
    Project(source).build("web")
    out = (source.parent / "dist/web/index.html").read_text(encoding="utf-8")
    assert "<script>alert(7)</script>" not in out and "&lt;script&gt;" in out


def test_style_and_overflow(source):
    cfg = source.parent / "style.yaml"
    cfg.write_text('foreground: "#FFFFFF"')
    with pytest.raises(ValueError, match="contrast"):
        Project(source).compile()
    cfg.unlink()
    source.write_text(
        "# Title\n\n" + "\n".join("- point " + "word " * 150 for _ in range(6))
    )
    with pytest.raises(ValueError, match="overflow|Empty layout"):
        Project(source).compile()


def test_overlap(source):
    ir = Project(source).compile()
    e = ir.slides[0].elements
    e[-1].bounds.x = e[-2].bounds.x
    e[-1].bounds.y = e[-2].bounds.y
    with pytest.raises(ValueError, match="Overlap"):
        layout.check(ir, Rules())


def test_cli_plan_safety(source):
    assert main(["plan", str(source)]) == 0
    assert main(["plan", str(source)]) == 2
    source.write_text("# Changed")
    assert main(["build", str(source)]) == 2
    assert main(["plan", str(source), "--force"]) == 0
    assert main(["build", str(source)]) == 0
    assert main(["validate", str(source)]) == 0


def test_long_list_keeps_all_items(source):
    source.write_text(
        "## Queue\n\n" + "\n".join(f"{i}. Item {i}" for i in range(1, 16))
    )
    ir = Project(source).build()
    lines = [
        line
        for page in ir.slides
        for e in page.elements
        for line in e.lines
        if "Item" in line
    ]
    assert len(ir.slides) == 3
    assert lines == [f"{i}. Item {i}" for i in range(1, 16)]


def test_long_section_can_split(source):
    source.write_text(
        "## Intro\n\n" + "\n\n".join("Paragraph " + str(i) for i in range(7))
    )
    job = Project(source)
    assert len(job.compile().slides) == 3


def test_semantic_determinism(source):
    first = Project(source, force=True).build()
    assert first == Project(source, force=True).build()


def test_table_rejected_when_too_large(source):
    source.write_text(
        "## Counts\n\n| Item | Value |\n| --- | --- |\n" + "| row | 40 |\n" * 9
    )
    with pytest.raises(ValueError, match="max_rows"):
        Project(source).compile()


def test_research_plan(tmp_path):
    src = ROOT / "examples/retinaface"
    for name in ("content.md", "presentation-plan.json"):
        shutil.copy(src / name, tmp_path)
    job = Project(tmp_path / "content.md")
    ir = job.build()
    assert len(ir.slides) == 4
    txt = " ".join(line for e in ir.slides[2].elements for line in e.lines)
    for original in ("35.40%", "12,880", "1.58-bit"):
        assert original in txt


@pytest.mark.parametrize("enabled", [True, False])
def test_page_numbers(source, enabled):
    (source.parent / "style.yaml").write_text(f"slide_numbers: {enabled}\n")
    ir = Project(source).compile()
    for i, page in enumerate(ir.slides, 1):
        numbers = [e for e in page.elements if e.lines == [f"{i:02} / 02"]]
        assert len(numbers) == int(enabled)
        if enabled:
            box = numbers[0].bounds
            assert box.y >= 980 and box.x + box.w == ir.width - 104


def test_branding(source):
    root = source.parent
    (root / "style.yaml").write_text(
        "branding:\n"
        "  company: Northline\n"
        "  logo: normal.png\n"
        "  logo_on_foreground: inverse.png\n"
        "  classification: CONFIDENTIAL\n"
        '  classification_color: "#C51627"\n'
        '  classification_color_on_foreground: "#FF6868"\n'
        "  footer: Q2 review\n"
    )
    for name, color in [("normal", "blue"), ("inverse", "white")]:
        Image.new("RGB", (200, 100), color).save(root / f"{name}.png")
    ir = Project(source).build()
    assert len(ir.images) == 2
    assert ir.slides[0].elements[0].asset != ir.slides[1].elements[0].asset
    for page in ir.slides:
        logo = page.elements[0]
        label = next(e for e in page.elements if e.lines == ["CONFIDENTIAL"])
        assert label.color == ("#FF6868" if page is ir.slides[0] else "#C51627")
        assert logo.type == "image" and logo.bounds.w == 2 * logo.bounds.h
        assert all(e.bounds.y + e.bounds.h <= 980 for e in page.elements if e.source)
    html = (root / "dist/web/index.html").read_text(encoding="utf-8")
    assert html.count("CONFIDENTIAL") == len(ir.slides)
    for slide in Presentation(str(root / "dist/presentation.pptx")).slides:
        labels = [s.text for s in slide.shapes if s.has_text_frame]
        assert {"Northline", "CONFIDENTIAL", "Q2 review"} <= set(labels)
        assert any(s.shape_type == 13 for s in slide.shapes)
    Image.new("RGB", (200, 100), "red").save(root / "normal.png")
    assert Project(source).compile().images != ir.images


def test_missing_logo(source):
    (source.parent / "style.yaml").write_text("branding:\n  logo: ../outside.png\n")
    with pytest.raises(ValueError, match="outside project"):
        Project(source).compile()


RICH = """# Review

> “Routes finish earlier.”
>
> — Supervisor, Kobe

```notes
Say hello.
```

## Trend

| Month | 2025 | 2026 |
| --- | --- | --- |
| Jan | 89.1% | 92.8% |
| Feb | 1,204 | 0 |

```yaml
depot: kobe
```

```notes
Point at February.
```
"""


def test_quote_notes_and_chart(tmp_path):
    source = tmp_path / "content.md"
    source.write_text(RICH, encoding="utf-8")
    doc = parse(source.read_bytes())
    quote = next(b for b in doc.blocks if b.kind == "quote")
    assert quote.text == "“Routes finish earlier.”" and quote.cite == "— Supervisor, Kobe"
    p = plan(doc)
    # The table and the code block plan as separate slides; notes follow the last one.
    assert [len(s.notes) for s in p.slides] == [1, 0, 1]
    trend = p.slides[1]
    trend.component = "chart"
    trend.layout.children[1].type = "chart"
    job = Project(source)
    job.planfile.write_bytes(dump(p))
    ir = job.build()
    assert [page.notes for page in ir.slides] == ["Say hello.", "", "Point at February."]
    chart = [e for e in ir.slides[1].elements if e.source and e.source.startswith("trend.table")]
    bars = [e for e in chart if e.type == "rectangle"]
    # Two legend keys, one baseline, three non-zero bars; the zero value draws no bar.
    assert len(bars) == 6
    labels = {line for e in chart for line in e.lines}
    assert {"89.1%", "92.8%", "1,204", "0", "Jan", "Feb", "2025", "2026"} <= labels
    accent = [e for e in ir.slides[0].elements if e.type == "rectangle" and e.source]
    assert accent and accent[0].source == quote.id
    code = next(e for e in ir.slides[2].elements if e.lines == ["depot: kobe"])
    assert any(e.type == "rectangle" and e.source == code.source for e in ir.slides[2].elements)
    deck = Presentation(str(tmp_path / "dist/presentation.pptx"))
    assert deck.slides[2].notes_slide.notes_text_frame.text == "Point at February."
    assert not deck.slides[1].has_notes_slide
    html = (tmp_path / "dist/web/index.html").read_text(encoding="utf-8")
    assert '<aside class="notes">Say hello.</aside>' in html
    check = Project(source)
    check.build(verify_only=True)
    assert check.log[-2:] == ["web: verified", "pptx: verified"]


@pytest.mark.parametrize("change", ["leaf", "drop", "not_notes", "bad_value", "series"])
def test_rich_plan_errors(tmp_path, change):
    source = tmp_path / "content.md"
    source.write_text(RICH, encoding="utf-8")
    if change == "bad_value":
        source.write_text(RICH.replace("1,204", "n/a"), encoding="utf-8")
    elif change == "series":
        wide = RICH.replace(" 2026 |", " 2026 | a | b |").replace("| --- | --- | --- |", "| --- | --- | --- | --- | --- |")
        source.write_text(wide.replace("92.8% |", "92.8% | 1 | 2 |").replace("| 0 |", "| 0 | 1 | 2 |"), encoding="utf-8")
    p = plan(parse(source.read_bytes()))
    table = p.slides[1].layout.children[1]
    table.type = "chart"
    if change == "leaf":
        p.slides[0].layout.children.append(Node(type="text", source=p.slides[0].notes[0]))
    elif change == "drop":
        p.slides[2].notes = []
    elif change == "not_notes":
        p.slides[2].notes = [table.source]
    Project(source).planfile.write_bytes(dump(p))
    with pytest.raises(ValueError):
        Project(source).compile()


def test_notes_need_content():
    with pytest.raises(ValueError, match="slide content first"):
        parse(b"```notes\nToo early\n```\n\n# Title")


def test_japanese_line_breaking():
    face = layout.font(Faces(ROOT, Style()).cjk, 40)
    text = "「積み込み順がルート順と一致したので、出発が平均20分早くなりました。」"
    for width in range(160, 700, 37):
        lines = wrap(text, face, width)
        assert "".join(lines) == text
        assert not any(line[0] in "、。」ー" for line in lines[1:])
        assert not any(line[-1] == "「" for line in lines[:-1])


def test_route_rollout_example(tmp_path):
    shutil.copytree(ROOT / "examples/route-rollout", tmp_path / "deck",
                    ignore=shutil.ignore_patterns("build", "dist"))
    job = Project(tmp_path / "deck/content.md")
    ir = job.build()
    assert len(ir.slides) == 19
    assert sum(1 for page in ir.slides if page.notes) == 13
    text = " ".join(
        line
        for page in ir.slides
        for e in page.elements
        for line in e.lines + [x for row in e.cells for cell in row for x in cell]
    )
    for original in ("96.4%", "12,480", "97.6%", "391", "¥48M", "−13%"):
        assert original in text
