"""The same validation applies to rule-based plans and agent edits."""

from collections import Counter

from .models import Document, Node, Plan, Rules, Slide

PICTURES = {"image", "model"}


def leaf(block, kind=None):
    return Node(type=kind or block.kind, source=block.id)


def box(kind, nodes, ratios=(), gap="medium"):
    if len(nodes) == 1:
        return nodes[0]
    return Node(type=kind, children=nodes, ratios=list(ratios), gap=gap)


def compose(blocks, number):
    heading = blocks[0] if blocks[0].kind == "heading" else None
    body = blocks[1:] if heading else blocks
    kind = "bullet_points"
    if heading and heading.level == 1 and all(b.kind == "text" for b in body):
        kind = "cover"
        tree = box(
            "column",
            [leaf(heading, "title")] + [leaf(b) for b in body],
            [2] + [1] * len(body),
        )
    else:
        nodes = [leaf(b) for b in body]
        if any(b.kind in PICTURES for b in body):
            kind = "image_feature"
            photo = next(b for b in body if b.kind in PICTURES)
            other = [leaf(b) for b in body if b != photo]
            nodes = (
                [box("row", [leaf(photo), box("column", other)], [6, 4], "large")]
                if other
                else [leaf(photo)]
            )
        elif len(body) == 1 and body[0].kind == "table":
            cells = body[0].cells
            if (
                len(cells[0]) == 2
                and 3 <= len(cells) <= 5
                and all(len(r[1]) <= 12 for r in cells[1:])
            ):
                kind = "metric_grid"
                nodes = [leaf(body[0], "metrics")]
            else:
                kind = "data_table"
        elif len(body) == 2 and all(b.kind in {"text", "list"} for b in body):
            kind = "two_columns"
            nodes = [box("row", nodes, gap="large")]
        tree = (
            box("column", [leaf(heading), box("column", nodes)], [21, 79])
            if heading and nodes
            else (leaf(heading) if heading else box("column", nodes))
        )
    return Slide(id=f"slide-{number:03}", component=kind, layout=tree)


def plan(doc: Document):
    groups = []
    notes = []
    for b in doc.blocks:
        if b.kind == "notes":
            notes[-1].append(b.id)
            continue
        body = [x for x in groups[-1] if x.kind != "heading"] if groups else []
        split = bool(body) and (
            len(body) >= 3
            or b.kind == "table"
            or body[-1].kind == "table"
            or (b.kind == "list" and body[-1].kind == "list")
            or (b.kind in PICTURES and any(x.kind in PICTURES for x in body))
            or sum(len(x.text) for x in body) + len(b.text) > 540
        )
        if (
            split
            or not groups
            or b.kind == "heading"
            or groups[-1][-1].boundary != b.boundary
        ):
            groups.append([])
            notes.append([])
        groups[-1].append(b)
    slides = [compose(g, i) for i, g in enumerate(groups, 1)]
    for slide, ids in zip(slides, notes):
        slide.notes = ids
    return Plan(source_hash=doc.source_hash, slides=slides)


def validate(doc: Document, p: Plan, rules: Rules):
    if p.source_hash != doc.source_hash:
        raise ValueError(
            "Stale plan. Inspect source changes and refresh references or run plan --force"
        )
    blocks = {b.id: b for b in doc.blocks}
    seen = Counter()
    last = -1
    if len({s.id for s in p.slides}) != len(p.slides):
        raise ValueError("Duplicate slide ID")

    def walk(node, depth):
        if depth > rules.max_depth:
            raise ValueError("Layout nesting exceeds max_depth")
        if node.children:
            for child in node.children:
                yield from walk(child, depth + 1)
        else:
            if node.source not in blocks:
                raise ValueError(f"Unknown source {node.source}")
            b = blocks[node.source]
            if b.kind != {"metrics": "table", "chart": "table", "title": "heading"}.get(
                node.type, node.type
            ):
                raise ValueError(f"{node.type} cannot display {b.id}")
            if node.type == "chart" and not 2 <= len(b.cells[0]) <= 4:
                raise ValueError(f"Chart {b.id} needs a label column and one to three series")
            if node.type == "metrics" and not (
                len(b.cells[0]) == 2 and 2 <= len(b.cells) <= 5
            ):
                raise ValueError("Metrics need two columns and one to four data rows")
            if b.kind == "table" and len(b.cells) > rules.max_rows:
                raise ValueError(f"Split table {b.id} (max_rows includes header)")
            seen[b.id] += 1
            yield b.boundary

    for s in p.slides:
        for key in s.notes:
            if key not in blocks or blocks[key].kind != "notes":
                raise ValueError(f"{s.id} notes must reference speaker notes, not {key}")
            seen[key] += 1
        boundaries = set(walk(s.layout, 1))
        if len(boundaries) != 1 or min(boundaries) < last:
            raise ValueError(f"{s.id} crosses a forced break")
        last = min(boundaries)
    bad = [k for k in blocks if seen[k] != 1]
    if bad:
        raise ValueError("Missing or repeated source: " + ", ".join(bad))
