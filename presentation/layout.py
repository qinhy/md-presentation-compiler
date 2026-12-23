"""Resolve compositions to non-overlapping absolute bounds and explicit lines."""

import re
from io import BytesIO
from itertools import combinations
from math import ceil

from PIL import Image, ImageOps

from . import geometry
from .models import IR, Bounds, Element, Page, View
from .source import digest, local
from .typography import Faces, font, wrap


def rect(x, y, w, h):
    return Bounds(x=x, y=y, w=w, h=h)


def split(b, horizontal, weights, gap):
    usable = (b.w if horizontal else b.h) - gap * (len(weights) - 1)
    if usable <= 0:
        raise ValueError("Gaps consume the available area")
    start = 0
    for i in range(len(weights)):
        end = round(usable * sum(weights[: i + 1]) / sum(weights))
        off = start + i * gap
        if end <= start:
            raise ValueError("Empty layout cell")
        yield (
            rect(b.x + off, b.y, end - start, b.h)
            if horizontal
            else rect(b.x, b.y + off, b.w, end - start)
        )
        start = end


def number(cell):
    """Read the first numeric value in a cell. The cell keeps its original label."""
    match = re.search(r"-?\d[\d,]*(?:\.\d+)?", cell)
    if not match:
        raise ValueError(f"Chart value needs a number: {cell!r}")
    value = float(match[0].replace(",", ""))
    if value < 0:
        raise ValueError(f"Chart values must not be negative: {cell!r}")
    return value


def contrast(a, b):
    def lum(color):
        def channel(i):
            v = int(color[i : i + 2], 16) / 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

        return sum(channel(i) * c for i, c in zip((1, 3, 5), (0.2126, 0.7152, 0.0722)))

    lo, hi = sorted([lum(a), lum(b)])
    return (hi + 0.05) / (lo + 0.05)


def check(ir, rules):
    for page in ir.slides:
        for e in page.elements:
            b = e.bounds
            if b.x < 0 or b.y < 0 or b.x + b.w > ir.width or b.y + b.h > ir.height:
                raise ValueError(f"Outside canvas: {e.id}")
            if e.type in ("text", "table"):
                if e.size < rules.min_font:
                    raise ValueError(f"Below min_font: {e.id}")
                if contrast(e.color, page.background) < rules.min_contrast:
                    raise ValueError(f"Low contrast: {e.id}")
                if e.type == "text" and len(e.lines) * e.leading > b.h:
                    raise ValueError(f"Overflow: {e.id}")
                if (
                    e.type == "table"
                    and contrast(e.header, e.paper) < rules.min_contrast
                ):
                    raise ValueError(f"Low contrast table header: {e.id}")
        for u, v in combinations(page.elements, 2):
            a, b = u.bounds, v.bounds
            if (
                a.x < b.x + b.w
                and b.x < a.x + a.w
                and a.y < b.y + b.h
                and b.y < a.y + a.h
            ):
                raise ValueError(f"Overlap: {u.id}, {v.id}")


class Layout:
    def __init__(self, root, doc, style, rules):
        self.root = root
        self.blocks = {b.id: b for b in doc.blocks}
        self.s = style
        self.rules = rules
        self.faces = Faces(root, style)
        self.ir = IR(title=doc.title, author=doc.author, slides=[])
        self.resources = {}

    def add(self, kind, bounds, source=None, **kw):
        els = self.page.elements
        els.append(
            Element(
                id=f"{self.page.id}.{len(els) + 1}",
                type=kind,
                bounds=bounds,
                source=source,
                color=kw.pop("color", self.ink),
                **kw,
            )
        )

    def text(self, txt, b, size, source=None, bold=False, color=None, align="center"):
        path, family, bold = self.faces.choose(txt, bold)
        for pt in range(min(size, b.h), self.rules.min_font - 1, -1):
            lines = wrap(txt, font(path, pt), b.w * 0.95)
            leading = ceil(pt * self.s.line_height)
            h = leading * len(lines) + ceil(0.12 * pt)
            if h <= b.h:
                off = {"center": (b.h - h) // 2, "end": b.h - h, "start": 0}[align]
                self.add(
                    "text",
                    rect(b.x, b.y + off, b.w, h),
                    source,
                    lines=lines,
                    size=pt,
                    leading=leading,
                    family=family,
                    bold=bold,
                    color=color or self.ink,
                )
                return
        raise ValueError(
            f"Text overflow at {source or txt[:30]}. Split the source or enlarge its cell"
        )

    def table(self, src, b):
        rows = src.cells
        path, family, _ = self.faces.choose(
            " ".join(value for row in rows for value in row), False
        )
        widths = [c.w for c in split(b, True, [1] * len(rows[0]), 0)]
        pad = 18
        for size in range(self.s.body, self.rules.min_font - 1, -1):
            face = font(path, size)
            leading = ceil(size * self.s.line_height)
            cells = [
                [wrap(v, face, (w - 2 * pad) * 0.90) for v, w in zip(row, widths)]
                for row in rows
            ]
            heights = [max(map(len, row)) * leading + 2 * pad + 8 for row in cells]
            if sum(heights) <= b.h:
                self.add(
                    "table",
                    rect(b.x, b.y + (b.h - sum(heights)) // 2, b.w, sum(heights)),
                    src.id,
                    cells=cells,
                    widths=widths,
                    heights=heights,
                    padding=pad,
                    leading=leading,
                    size=size,
                    family=family,
                    paper=self.page.background,
                    header=self.ink,
                )
                return
        raise ValueError(f"Table overflow at {src.id}. Split rows or columns")

    def metrics(self, src, b):
        head, values = src.cells[0], src.cells[1:]
        label, body = split(b, False, [1, 4], 24)
        self.text(
            "   /   ".join(head),
            label,
            self.s.caption,
            src.id,
            color=self.dim,
            align="end",
        )
        for slot, (key, value) in zip(
            split(body, True, [1] * len(values), self.s.gap), values
        ):
            top, bottom = split(slot, False, [6, 4], 12)
            self.text(value, top, self.s.title, src.id, True, align="end")
            self.text(key, bottom, self.s.body, src.id, align="start")

    def label(self, txt, centre, y, h, limit, size, source, color=None):
        """Place a single line of text centred on x within at most limit units."""
        path, _, _ = self.faces.choose(txt, False)
        for pt in range(size, self.rules.min_font - 1, -1):
            w = ceil(font(path, pt).getlength(txt) / 0.95) + 2
            if w <= limit:
                self.text(txt, rect(centre - w // 2, y, w, h), pt, source, color=color)
                return
        raise ValueError(f"Chart label too wide at {source}: {txt!r}")

    def quote(self, src, b):
        bar, inset = 12, 48
        body = rect(b.x + inset, b.y, b.w - inset, b.h)
        first = len(self.page.elements)
        if src.cite:
            words, cite = split(body, False, [4, 1], round(self.s.gap * 0.5))
            self.text(src.text, words, self.s.heading, src.id, align="end")
            self.text(src.cite, cite, self.s.caption, src.id, True, self.dim, "start")
        else:
            self.text(src.text, body, self.s.heading, src.id)
        placed = [e.bounds for e in self.page.elements[first:]]
        top = min(e.y for e in placed)
        bottom = max(e.y + e.h for e in placed)
        self.add("rectangle", rect(b.x, top, bar, bottom - top), src.id, color=self.s.accent)

    def code(self, src, b, align):
        inset = 40
        first = len(self.page.elements)
        self.text(src.text, rect(b.x + inset, b.y, b.w - inset, b.h), self.s.body, src.id, align=align)
        placed = self.page.elements[first].bounds
        self.add("rectangle", rect(b.x, placed.y, 6, placed.h), src.id, color=self.s.muted)

    def chart(self, src, b):
        """Resolve a table to editable bars, a baseline and direct value labels."""
        head, rows = src.cells[0], src.cells[1:]
        series = head[1:]
        values = [[number(c) for c in row[1:]] for row in rows]
        top = max(max(v) for v in values)
        if top <= 0:
            raise ValueError(f"Chart {src.id} needs a positive value")
        colors = [self.s.accent, self.ink, self.s.muted][: len(series)]
        size = self.s.caption
        line = ceil(size * self.s.line_height) + ceil(0.12 * size)
        band = line + 8
        if b.h < 7 * band:
            raise ValueError(f"Chart area too small at {src.id}. Enlarge its cell")
        legend, plot, names = split(b, False, [band, b.h - 3 * band, 2 * band], 0)
        plot = rect(plot.x, plot.y + 24, plot.w, plot.h - 48)
        x = legend.x
        for name, color in zip(series, colors):
            path, _, _ = self.faces.choose(name, False)
            w = min(ceil(font(path, size).getlength(name) / 0.95) + 2, legend.x + legend.w - x - 40)
            if w <= 0:
                raise ValueError(f"Chart legend too wide at {src.id}")
            self.add("rectangle", rect(x, legend.y + (band - 24) // 2, 24, 24), src.id, color=color)
            self.text(name, rect(x + 40, legend.y, w, band), size, src.id, color=self.dim)
            x += 40 + w + 2 * self.s.gap
        base = plot.y + plot.h - 3
        self.add("rectangle", rect(plot.x, base, plot.w, 3), src.id, color=self.dim)
        reach = plot.h - 3 - band
        slots = list(split(plot, True, [1] * len(rows), 0))
        for slot, row, nums in zip(slots, rows, values):
            group = round(slot.w * (0.62 if len(series) == 1 else 0.8))
            left = slot.x + (slot.w - group) // 2
            for j, sub in enumerate(split(rect(left, slot.y, group, slot.h), True, [1] * len(series), 0)):
                inner = sub.w - (10 if len(series) > 1 else 0)
                height = round(reach * nums[j] / top)
                if height >= 1:
                    self.add("rectangle", rect(sub.x, base - height, inner, height), src.id, color=colors[j])
                centre = sub.x + inner // 2
                limit = sub.w if len(series) > 1 else slot.w
                self.label(row[j + 1], centre, base - height - band, band, limit, size, src.id)
        for slot, row in zip(split(names, True, [1] * len(rows), 0), rows):
            path, _, _ = self.faces.choose(row[0], False)
            if font(path, size).getlength(row[0]) / 0.95 + 2 <= slot.w - 12:
                self.label(row[0], slot.x + slot.w // 2, slot.y + 8, band, slot.w - 12, size, src.id, self.dim)
            else:
                self.text(row[0], rect(slot.x + 6, slot.y + 8, slot.w - 12, names.h - 8), size, src.id, color=self.dim, align="start")

    def image(self, asset, b, alt, source=None):
        with Image.open(local(self.root, asset)) as original:
            if original.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Use PNG, JPEG or WebP")
            img = ImageOps.exif_transpose(original).convert("RGBA")
            data = BytesIO()
            img.save(data, format="PNG")
            payload = data.getvalue()
            name = digest(payload) + ".png"
            self.resources[name] = payload
            self.ir.images[name] = digest(payload)
            scale = min(b.w / img.width, b.h / img.height)
            w, h = round(img.width * scale), round(img.height * scale)
            self.add(
                "image",
                rect(b.x + ((b.w - w) // 2 if source else 0), b.y + (b.h - h) // 2, w, h),
                source,
                asset=name,
                alt=alt,
            )
            return w

    def model(self, src, b):
        """Store normalized geometry for the web and a still of its opening view."""
        path = local(self.root, src.asset)
        mesh, total = geometry.prepare(
            path, src.up, self.rules.max_vertices, self.ink, self.s.accent, self.s.muted
        )
        # A slight tint of the ink sets the viewer window apart from the slide.
        mix = geometry.hexrgb(self.page.background) * 0.94 + geometry.hexrgb(self.ink) * 0.06
        paper = "#" + "".join(f"{round(c):02X}" for c in mix)
        distance, point = geometry.camera(mesh, b.w / b.h)
        still = geometry.poster(mesh, b.w, b.h, paper, distance, point)
        payload = geometry.pack(mesh)
        image, name = digest(still) + ".png", digest(payload) + ".bin"
        self.resources[image], self.resources[name] = still, payload
        self.ir.images[image], self.ir.models[name] = digest(still), digest(payload)
        shown = len(mesh.points)
        if mesh.faces is not None:
            size = f"{len(mesh.faces):,} triangles"
        elif shown < total:
            size = f"{shown:,} of {total:,} points"
        else:
            size = f"{total:,} points"
        self.add(
            "model",
            b,
            src.id,
            asset=image,
            alt=src.text,
            paper=paper,
            view=View(
                asset=name,
                points=shown,
                triangles=0 if mesh.faces is None else len(mesh.faces),
                yaw=geometry.YAW,
                pitch=geometry.PITCH,
                fov=geometry.FOV,
                distance=distance,
                point=point,
                label=f"{path.name}  ·  {size}",
            ),
        )

    def place(self, n, b):
        if n.children:
            gap = round(self.s.gap * {"small": 0.5, "medium": 1, "large": 2}[n.gap])
            for node, slot in zip(
                n.children,
                split(b, n.type == "row", n.ratios or [1] * len(n.children), gap),
            ):
                self.place(node, slot)
            return
        src = self.blocks[n.source]
        if n.type == "image":
            self.image(src.asset, b, src.text, src.id)
        elif n.type in ("table", "metrics", "quote", "chart", "model"):
            getattr(self, n.type)(src, b)
        elif n.type == "list":
            for item, slot in zip(src.items, split(b, False, [1] * len(src.items), 14)):
                self.text(item, slot, self.s.body, src.id, align=n.align or "center")
        else:
            heading = n.type in ("heading", "title")
            size = getattr(self.s, n.type, self.s.body)
            align = n.align or (
                "end" if n.type == "title" else ("start" if self.cover else "center")
            )
            if n.type == "code":
                self.code(src, b, align)
                return
            self.text(src.text, b, size, src.id, heading, align=align)

    def footer(self, index, total):
        s = self.s
        brand = s.branding
        width = 1920 - 2 * s.margin
        label, note = brand.classification, brand.footer
        if not (label or note or s.slide_numbers):
            return 1080 - s.margin
        if s.slide_numbers:
            number = f"{index:02} / {total:02}"
            size = min(s.caption, int(72 / (s.line_height + 0.12)))
            number_width = ceil(font(self.faces.reg, size).getlength(number) / 0.95)
            self.text(
                number,
                rect(1920 - s.margin - number_width, 980, number_width, 72),
                size,
                color=self.dim,
            )
            width -= number_width + s.gap
        band = rect(s.margin, 980, width, 72)
        left, right = split(band, True, [2, 3], s.gap) if label and note else (band, band)
        if label:
            color = brand.classification_color
            if self.page.background == s.foreground:
                color = brand.classification_color_on_foreground or color
            self.text(label, left, s.caption, bold=True, color=color)
        if note:
            self.text(note, right, s.caption, color=self.dim)
        return min(1080 - s.margin, band.y - s.gap)

    def build(self, plan):
        s = self.s
        m = s.margin
        for i, slide in enumerate(plan.slides, 1):
            self.cover = slide.component in ("cover", "section")
            dark = self.cover or slide.component == "metric_grid"
            bg, self.ink = (
                (s.foreground, s.background) if dark else (s.background, s.foreground)
            )
            self.dim = self.ink if dark else s.muted
            self.page = Page(
                id=slide.id,
                background=bg,
                elements=[],
                notes="\n\n".join(self.blocks[k].text for k in slide.notes),
            )
            self.ir.slides.append(self.page)
            brand = s.branding
            logo = (brand.logo_on_foreground if dark else "") or brand.logo
            if logo:
                width = self.image(logo, rect(m, 42, 300, 72), brand.company or "Logo")
            else:
                width = 100
                self.add("rectangle", rect(m, 72, width, 10), color=s.accent)
            header = "  /  ".join(dict.fromkeys(filter(None, [brand.company, self.ir.author])))
            if header:
                start = m + width + 34
                self.text(
                    header,
                    rect(start, 42, 1920 - m - 200 - start, 72),
                    s.caption,
                    bold=bool(brand.company),
                    color=self.dim,
                )
            bottom = self.footer(i, len(plan.slides))
            self.place(slide.layout, rect(m, 160, 1920 - 2 * m, bottom - 160))
        check(self.ir, self.rules)
        for key, payload in self.faces.export():
            name = digest(payload) + ".otf"
            self.resources[name] = payload
            self.ir.fonts[key] = name
        return self.ir, self.resources
