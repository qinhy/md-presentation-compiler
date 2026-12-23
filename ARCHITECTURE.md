# Compiler architecture

## Data flow

The Markdown file owns visible content. The project directory owns optional style, constraints and planning choices. Each stage writes a versioned artifact into the source directory's build folder.

| Stage | Implementation | Output |
|---|---|---|
| Parse | source.py | document.json with semantic blocks, source lines and forced boundaries |
| Plan | planner.py | validated-plan.json with slide IDs and a recursive layout per slide |
| Compile | layout.py and typography.py | presentation-ir.json and content-addressed resources |
| Emit web | web.py | dist/web/index.html with embedded scripts, styles, images and font subsets |
| Emit PowerPoint | powerpoint.py | dist/presentation.pptx with native objects |
| Verify | compiler.py, powerpoint.py and tools/visual_check.py | state.json entries and optional visual comparison |

Pydantic models in models.py are authoritative. The five files in schemas are generated with `mdpres schemas`. Cross-reference checks, coverage, depth and layout rules also run in Python.

## Identity and planning

The parser normalizes newline conventions and strips a UTF-8 BOM before computing the source SHA-256. A section key comes from an optional explicit heading anchor or a Unicode slug. Non-heading IDs use a digest of the block payload within that section. Duplicates receive suffixes. Editing a block can change its ID. Reordering distinct blocks within an anchored section preserves their IDs. The full source fingerprint guards against stale hand-authored plans.

The planner uses headings, horizontal rules, content type, length, and group size. Lists are split into blocks of at most six items before planning. List numbering is preserved. Large tables and individual paragraphs that cannot fit raise diagnostics. A plan may combine sections within one forced boundary. A two-column table with short values can become metrics. Change its leaf to table to preserve a native grid.

The composition tree lives directly in the plan. Containers accept row or column, optional positive relative weights and small, medium or large gaps. Leaf types are title, heading, text, list, code, quote, table, metrics, chart, image and model. Each leaf consumes one typed source and may set a vertical align. Intent is metadata. The component describes the general layout. Cover and section select the dark divider styling, and metric_grid selects the dark metric styling. A custom slide can combine the same primitives. Every semantic block must occur exactly once across the slides. Visible blocks occur in a tree, and speaker-notes blocks occur in a slide's notes list. The automatic planner attaches notes to the slide that precedes them.

## Geometry and text

A 1920 by 1080 canvas maps to a 13⅓ by 7½ inch widescreen slide. One unit equals 6,350 EMU, or half a typographic point. The engine allocates integer boundaries from cumulative weights. It preserves image aspect ratios, measures text with Pillow, wraps words and CJK characters, and reduces sizes only to the configured minimum. Unsupported glyphs fail compilation. The default fallback is the first face of the bundled Noto Sans CJK collection, using Japanese glyph forms. Provide a project-relative cjk_font for another regional face and verify its redistribution terms.

The IR stores ordered elements, source references, explicit lines, text sizes and leading, image keys, table column widths and row heights, and each page's speaker notes. All coordinates describe final boxes. Charts and quotes resolve to the same text and rectangle elements as the rest of the slide, so renderers need no chart logic. Line breaking keeps CJK closing punctuation and small kana off the start of a line and opening brackets off the end. Overlap is disallowed in this version. Text frames disable automatic resizing and wrapping. Native table cells receive explicit margins. Web fonts are subset at build time. PowerPoint references installed fonts. Keep build/resources with the IR when moving it between systems.

## 3D models

geometry.py reads each 3D file once at compile time. It converts the points to a centered, Z-up unit sphere and stores one binary resource with float32 positions, RGBA bytes and uint32 triangle indices. It also draws a still of the opening view with a software depth buffer. The IR element holds both resource names and the camera, so the still and the live view match. PowerPoint places the still. web.py embeds the geometry and viewer.js, which draws every view through one shared WebGL2 context. The viewer code is included only in decks that contain a model.

## Resume and correctness

Each stage computes a dependency fingerprint and records running, completed or failed in build/state.json. Only completed stages with matching keys and verified artifact hashes can be reused. A build writes each file via a temporary sibling and atomic replacement. A partial build can leave older output on disk, so check the command status and run validate before sharing. Use one writer per project directory. No database or background service is required.

The compile key includes document, plan, style, rules, assets, fonts, layout code and measurement library versions. Each renderer has a separate code and resource fingerprint. If compilation produces the same IR, unchanged targets can be reused. The goal is repeatable content and geometry under the same environment. ZIP timestamps inside PPTX may change.

Structural checks cover the plan and IR, output fingerprints, web slide identifiers, and native PowerPoint slide order, shape geometry, text and cells. The visual tool separately checks browser overflow and extracted text from a LibreOffice PDF. Inspect the paired renderings manually for typography, spacing, and visual balance. Visual verification in Microsoft PowerPoint remains a separate compatibility check.
