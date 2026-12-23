"""Native DrawingML text, geometry, tables and pictures on a widescreen slide."""

from io import BytesIO

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt


def emu(n):
    return round(n * 6350)


def rgb(color):
    return RGBColor.from_string(color[1:])


def paint(fill, color):
    fill.solid()
    fill.fore_color.rgb = rgb(color)


def write(frame, e, lines, color, pad=0):
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = False
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = (
        emu(pad)
    )
    p = frame.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    p.space_before = p.space_after = Pt(0)
    p.line_spacing = Pt(e.leading / 2)
    for i, line in enumerate(lines):
        if i:
            p.add_line_break()
        run = p.add_run()
        run.text = line
        f = run.font
        f.name = e.family
        f.bold = e.bold
        f.size = Pt(e.size / 2)
        f.color.rgb = rgb(color)
        prop = run._r.get_or_add_rPr()
        ea = OxmlElement("a:ea")
        ea.set("typeface", e.family)
        prop.append(ea)


def table_shape(shapes, e, pos):
    shape = shapes.add_table(len(e.cells), len(e.widths), *pos)
    tab = shape.table
    tab.first_row = False
    tab.horz_banding = False
    for j, width in enumerate(e.widths):
        tab.columns[j].width = emu(width)
    for i, row in enumerate(e.cells):
        tab.rows[i].height = emu(e.heights[i])
        for j, lines in enumerate(row):
            cell = tab.cell(i, j)
            paint(cell.fill, e.header if i == 0 else e.paper)
            cell.margin_top = cell.margin_bottom = cell.margin_left = (
                cell.margin_right
            ) = emu(e.padding)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            write(cell.text_frame, e, lines, e.paper if i == 0 else e.color)
            prop = cell._tc.get_or_add_tcPr()
            for side in reversed(["L", "R", "T", "B"]):
                edge = OxmlElement("a:ln" + side)
                edge.set("w", "6350")
                if side == "B":
                    fill = OxmlElement("a:solidFill")
                    col = OxmlElement("a:srgbClr")
                    col.set("val", "B5B5B5")
                    fill.append(col)
                    edge.append(fill)
                else:
                    edge.append(OxmlElement("a:noFill"))
                prop.insert(0, edge)
    return shape


def render(ir, resources):
    ppt = Presentation()
    ppt.slide_width = emu(ir.width)
    ppt.slide_height = emu(ir.height)
    ppt.core_properties.title = ir.title
    ppt.core_properties.author = ir.author
    for page in ir.slides:
        slide = ppt.slides.add_slide(ppt.slide_layouts[6])
        slide.name = page.id
        paint(slide.background.fill, page.background)
        if page.notes:
            slide.notes_slide.notes_text_frame.text = page.notes
        for e in page.elements:
            b = e.bounds
            pos = [emu(n) for n in (b.x, b.y, b.w, b.h)]
            sh = slide.shapes
            if e.type == "text":
                shape = sh.add_textbox(*pos)
                write(shape.text_frame, e, e.lines, e.color)
            elif e.type in ("image", "model"):  # A 3D view becomes its still image.
                shape = sh.add_picture(BytesIO(resources[e.asset]), *pos)
                shape._element.find(".//" + qn("p:cNvPr")).set("descr", e.alt)
            elif e.type == "rectangle":
                shape = sh.add_shape(MSO_SHAPE.RECTANGLE, *pos)
                paint(shape.fill, e.color)
                shape.line.fill.background()
                shape.shadow.inherit = False
            else:
                shape = table_shape(sh, e, pos)
            shape.name = e.id
    buf = BytesIO()
    ppt.save(buf)
    return buf.getvalue()


def verify(ir, payload):
    ppt = Presentation(BytesIO(payload))
    if [s.name for s in ppt.slides] != [s.id for s in ir.slides]:
        raise ValueError("PPTX slide mismatch")
    for page, slide in zip(ir.slides, ppt.slides):
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        if notes != page.notes:
            raise ValueError(f"Speaker notes mismatch: {page.id}")
        if len(page.elements) != len(slide.shapes):
            raise ValueError(f"Shape count mismatch: {page.id}")
        for e, obj in zip(page.elements, slide.shapes):
            b = e.bounds
            if obj.name != e.id or [obj.left, obj.top, obj.width, obj.height] != list(
                map(emu, (b.x, b.y, b.w, b.h))
            ):
                raise ValueError(f"Geometry mismatch: {e.id}")
            if e.type == "text" and obj.text != "\v".join(e.lines):
                raise ValueError(f"Text mismatch: {e.id}")
            if e.type == "table":
                for i, row in enumerate(e.cells):
                    for j, lines in enumerate(row):
                        if obj.table.cell(i, j).text != "\v".join(lines):
                            raise ValueError(f"Table mismatch: {e.id}")
