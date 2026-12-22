"""Offline Reveal.js document. Only trusted, vendored runtime code is inlined."""

from base64 import b64encode
from html import escape

from .typography import VENDOR


def uri(mime, data):
    return "data:" + mime + ";base64," + b64encode(data).decode("ascii")


def render(ir, resources):
    styles = [(VENDOR / "reveal.css").read_text(encoding="utf-8")]
    for key, name in ir.fonts.items():
        family, weight = key.split("|")
        styles.append(
            f"@font-face{{font-family:'{family}';font-weight:{weight};src:url({uri('font/otf', resources[name])})}}"
        )
    styles.append("""
    body {background:#171717}
    .reveal .slides section {padding:0; width:1920px;height:1080px;text-align:left}
    .reveal .slides section .el {position:absolute;box-sizing:border-box;margin:0;padding:0;
        max-width:none;max-height:none;white-space:pre;text-transform:none;letter-spacing:normal}
    .reveal .slides section table.el {border-collapse:collapse;table-layout:fixed;border:0}
    .reveal .slides section table.el :is(td,th) {box-sizing:border-box;vertical-align:middle;
        text-align:left;font:inherit;border:0;box-shadow:inset 0 -1px #8888}
    .reveal .controls, .reveal .progress {color:#c45d35}
    .reveal .controls {bottom:calc(100% - 9em);font-size:min(10px, 1vw)}
    """)
    pages = []
    for slide in ir.slides:
        parts = []
        for e in slide.elements:
            b = e.bounds
            style = (
                f"left:{b.x}px;top:{b.y}px;width:{b.w}px;height:{b.h}px;color:{e.color};"
                f"font:{700 if e.bold else 400} {e.size}px/{e.leading}px '{e.family}',sans-serif;"
            )
            attr = f'class="el" id="{e.id}" data-source="{e.source or ""}"'
            if e.type == "text":
                txt = escape("\n".join(e.lines))
                parts.append(f'<div {attr} style="{style}">{txt}</div>')
            elif e.type == "rectangle":
                parts.append(
                    f'<div {attr} aria-hidden="true" style="{style}background:{e.color}"></div>'
                )
            elif e.type == "image":
                src = uri("image/png", resources[e.asset])
                parts.append(
                    f'<img {attr} alt="{escape(e.alt)}" style="{style}" src="{src}">'
                )
            else:
                rows = []
                for i, row in enumerate(e.cells):
                    tag = "th" if i == 0 else "td"
                    fg, bg = (e.paper, e.header) if i == 0 else (e.color, e.paper)
                    cells = []
                    for lines, w in zip(row, e.widths):
                        txt = escape("\n".join(lines))
                        cells.append(
                            f'<{tag} style="width:{w}px;padding:{e.padding}px;color:{fg};background:{bg}">{txt}</{tag}>'
                        )
                    rows.append(
                        f'<tr style="height:{e.heights[i]}px">{"".join(cells)}</tr>'
                    )
                parts.append(f'<table {attr} style="{style}">{"".join(rows)}</table>')
        if slide.notes:
            parts.append(f'<aside class="notes">{escape(slide.notes)}</aside>')
        pages.append(
            f'<section data-slide-id="{slide.id}" data-background-color="{slide.background}" style="background:{slide.background}">{"".join(parts)}</section>'
        )
    runtime = (VENDOR / "reveal.js").read_text(encoding="utf-8")
    licenses = "\n".join(
        (VENDOR / file).read_text(encoding="utf-8")
        for file in ["Reveal-LICENSE", "Noto-LICENSE", "CJK-LICENSE"]
    )
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(ir.title)}</title>
<style>{"".join(styles)}</style></head><body>
<div class="reveal"><div class="slides">{"".join(pages)}</div></div>
<script>{runtime}
</script><script>
Reveal.initialize({{width:1920,height:1080,margin:0,center:false,transition:'none',
backgroundTransition:'none',hash:true,controls:true,progress:true,viewDistance:3,
minScale:0.05,maxScale:6,disableLayout:false,keyboard:true,touch:true}});</script>
<template id="licenses">{escape(licenses)}</template></body></html>""".encode()
