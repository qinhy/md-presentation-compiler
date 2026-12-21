"""Resolve compositions to non-overlapping absolute bounds and explicit lines."""

from io import BytesIO
from itertools import combinations
from math import ceil

from PIL import Image, ImageOps

from .models import IR, Bounds, Element, Page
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
        elif n.type in ("table", "metrics"):
            getattr(self, n.type)(src, b)
        elif n.type == "list":
            for item, slot in zip(src.items, split(b, False, [1] * len(src.items), 14)):
                self.text(item, slot, self.s.body, src.id)
        else:
            heading = n.type in ("heading", "title")
            size = getattr(self.s, n.type, self.s.body)
            align = (
                "end" if n.type == "title" else ("start" if self.cover else "center")
            )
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
            self.cover = slide.component == "cover"
            dark = self.cover or slide.component == "metric_grid"
            bg, self.ink = (
                (s.foreground, s.background) if dark else (s.background, s.foreground)
            )
            self.dim = self.ink if dark else s.muted
            self.page = Page(id=slide.id, background=bg, elements=[])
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
