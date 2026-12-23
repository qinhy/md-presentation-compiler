# md-presentation-compiler · 0.1.0

Build an offline Reveal.js presentation and an editable PowerPoint from the same Markdown file. The Python compiler runs locally. Use its deterministic planner, or let a coding agent prepare a JSON plan that you can review and reuse.

## Quick start

From this directory with Python 3.10 or newer, preferably in a virtual environment, run

```sh
python -m pip install .
mdpres build
mdpres validate
```

Open **dist/web/index.html** directly in a browser. Use the arrow keys to navigate and Escape for the overview. Open **dist/presentation.pptx** to edit text, shapes, pictures and tables. For the closest PowerPoint match, install the Noto Sans regular and bold fonts and the Noto Sans CJK collection included under presentation/vendor. The HTML already includes its own fonts.

To develop the compiler, use `python -m pip install -e ".[test]"`. If the command is outside your PATH, run `python -m presentation build` or `python -m presentation.cli build`.

## Try the examples

```sh
mdpres build content.md --target all
mdpres build examples/retinaface/content.md
mdpres validate examples/retinaface/content.md
mdpres build examples/binary-search/content.md
mdpres validate examples/binary-search/content.md
```

The root example plots a synthetic point cloud. Its six slides exercise every built-in layout, including an editable table and Japanese and Chinese paragraphs. Run `python tools/terrain.py` to recreate the figure and print the sampled heights.

The four-slide RetinaFace example adapts the supplied proposal and demonstrates a hand-edited nested layout. Its numbers are sample data from the proposal. The original architecture image was unavailable and that section is omitted. Each example writes to its own dist directory.

The [binary search tutorial](examples/binary-search/content.md) walks through a successful search and a missing value. It uses explicit slide breaks, fenced Python code, a trace table and a dark theme. It relies on automatic planning.

The [business example](examples/business/content.md) uses fictional pilot data and a reusable company theme. Run `mdpres build examples/business/content.md` and `mdpres validate examples/business/content.md`.

The [route rollout review](examples/route-rollout/content.md) is a full 19-slide steering-committee deck with fictional data. It uses every component in one hand-edited plan. The deck includes a cover, an agenda, section dividers and a metric grid. It also has a two-series and a single-series bar chart, a native table, a before-and-after comparison, an image with commentary, a code block, two quotes (one in Japanese), a four-step timeline and a closing slide. Thirteen slides carry speaker notes, and both logos, a classification label and a footer are set. Run `mdpres build examples/route-rollout/content.md` and `mdpres validate examples/route-rollout/content.md`. To recreate its logo and route map, run `python tools/route_assets.py`.

The [3D viewer example](examples/3d-viewer/content.md) shows a point cloud and two meshes in interactive windows. Run `mdpres build examples/3d-viewer/content.md`. To recreate its synthetic PCD, PLY and OBJ files, run `python tools/model_assets.py`, then `mdpres previews examples/3d-viewer/content.md`.

## Company branding

Copy the [business theme](examples/business/style.yaml) and its [logo](examples/business/assets/northline.png) into your deck folder, keeping the logo under `assets/`. Customize any of these optional fields in `style.yaml`.

```yaml
branding:
  company: Northline
  logo: assets/northline.png
  classification: CONFIDENTIAL
  classification_color: "#C51627"
  classification_color_on_foreground: "#FF6868"
  footer: Executive review  /  Q2 2026
```

The logo replaces the accent bar. The header shows the company and the Markdown author. Use a local PNG, JPEG or WebP image. A transparent PNG works well. The logo keeps its proportions within a 300 × 72 box. For a second logo on covers and metric slides, set `branding.logo_on_foreground` to its file path.

The classification and footer appear on every slide in both formats. Omit both to reclaim the footer space. Keep labels short and run a build to check fit. A confidentiality label is a visible notice only. It does not restrict access to the files.

## Write a deck

Put each deck in its own directory. Start with a UTF-8 file named content.md and add optional style.yaml and view-rules.yaml files beside it. Relative paths resolve from this folder.

```markdown
---
title: Field trial
author: Vision Team
aspect_ratio: "16:9"
---
# Field trial

Camera placement and inference time

## Findings {#findings}

- The fixed camera captured the full row.
- Shadows reduced contrast near the edge.

---

## Next trial

Repeat the run in the afternoon.
```

Run `mdpres build path/to/content.md`. The first pair of delimiters encloses YAML front matter. Put blank lines around a later horizontal rule to force a slide break. Headings suggest slide boundaries. Keep paragraphs short. The compiler supports simple headings, paragraphs, flat lists, fenced code, pipe tables, block quotes and standalone local PNG, JPEG or WebP images. Markdown emphasis and links retain their visible labels as plain text. Code is rendered as plain text beside a marker bar. Raw HTML is escaped. Nested lists are outside the supported dialect.

A block quote holds plain paragraphs. If its last paragraph starts with a dash (—, – or --), it becomes the attribution.

```markdown
> “Now I review the draft and go home.”
>
> — Depot supervisor, Kobe
```

A fenced block with the info string `notes` holds speaker notes for the slide it follows. Notes appear in the PowerPoint notes pane and as hidden notes in the HTML. They never appear on the slide.

````markdown
```notes
Pause here for questions.
```
````

### Interactive 3D files

Place a local 3D file on a line by itself with the image syntax. The compiler supports PCD (text, binary and compressed), PLY (text and binary), OBJ and STL.

```markdown
![Scan of the test field](assets/field.pcd)

![Gear housing](assets/housing.obj "up=z")
```

Markdown editors and GitHub cannot draw these files. To show a picture there, link a PNG to the 3D file and let the compiler draw it. An `up` title goes with the 3D file.

```markdown
[![Gear housing](assets/housing.preview.png)](assets/housing.obj "up=z")
```

Run `mdpres previews path/to/content.md` to create the linked PNGs. The slides still show the interactive view. A build never writes previews, but it warns when one is missing or out of date. The command keeps pictures made by other tools unless you add `--force`.

In the HTML, drag to rotate, right-drag or Shift-drag to pan, and scroll or pinch to zoom. Buttons spin the model, reset the view and open it full screen. The arrow keys still change slides after mouse use. Press Tab to focus the view, then use the arrow keys to rotate, + and - to zoom, 0 to reset and Escape to leave. The viewer needs WebGL2 and works offline. Without WebGL2, and in PowerPoint, the slide shows a still image of the opening view.

PCD, PLY and STL files are read as Z-up and OBJ files as Y-up. Override this with a title such as `"up=-y"`. Vertex colors are used when present. Otherwise clouds are colored by height and meshes use the muted style color. Materials, textures, normals and glTF files are not supported.

The HTML embeds the geometry, so anyone with the file can extract it. The view rule `max_vertices` (300,000 by default) limits its size. Larger clouds are thinned evenly, and the label shows the count, for example `300,000 of 1,000,000 points`. Larger meshes stop the build.

## Change the design

Edit style.yaml for the palette, type sizes and spacing. The view rules control minimum contrast, minimum size, maximum table rows and tree depth. Defaults are available in schemas. For full control over grouping, run

```sh
mdpres inspect
mdpres plan
mdpres compile
mdpres build
mdpres validate
```

The plan command creates presentation-plan.json. Edit it between plan and compile. Each source ID in build/document.json belongs to exactly one leaf. Speaker notes are the exception: list their IDs in the slide's `notes` array instead. Use row and column containers with relative ratios, e.g. `[3, 2]`. See examples/retinaface/presentation-plan.json for a compact example and examples/route-rollout/presentation-plan.json for every leaf type. The inspect command prints the document as JSON.

| Leaf | Source | Result |
|---|---|---|
| `title`, `heading`, `text` | heading or paragraph | Wrapped text |
| `list` | list | One item per row |
| `code` | fenced code | Text with a marker bar |
| `quote` | block quote | Large text, an accent bar and the attribution |
| `table` | table | Native PowerPoint table |
| `metrics` | two-column table, 1–4 data rows | Large values over labels |
| `chart` | table with 1–3 numeric series | Editable bars, legend, baseline and the original values as labels |
| `image` | image | Picture scaled to fit |
| `model` | 3D file | Interactive view in HTML, still image in PowerPoint |

A chart reads the first number in each cell, so values such as `89.1%`, `1,204` or `$42k` work, and each label shows the cell's original text. Bars start at zero, and negative values are rejected. A leaf may set `align` to `start`, `center` or `end` to place its text within its cell. The `section` component draws a dark divider slide like the cover.

When there is no saved plan, build replans automatically. A saved plan is protected against source changes. Reconcile its references and hash after reviewing the new document, or use `mdpres plan --force` to discard custom planning and regenerate. The separate `mdpres build --force` refreshes cached stages and leaves your plan intact.

Repository-local instructions for Codex and Claude Code are included. Ask the agent to use `$build-presentation` or `/build-presentation` in a supported client. The agent edits the plan. The compiler makes no network or model calls during a build.

## Preview and verification

| Command | Result |
|---|---|
| `mdpres serve --watch` | Serve locally on port 8000 and rebuild web on edits. Refresh the browser after a change. |
| `mdpres previews` | Draw the PNG previews that linked 3D files show in Markdown editors |
| `mdpres build --target pptx` | Emit only PowerPoint |
| `mdpres build --target web` | Emit only standalone HTML |
| `mdpres validate --target web` | Check an existing web build against the current inputs |
| `python -m pytest -q` | Run the test suite after installing the test extra |
| `mdpres schemas` | Regenerate the five JSON schemas in the current directory |

For visual QA, install LibreOffice with soffice on PATH, install the bundled fonts, and run these commands from the example directory with the compiler installed. The script path below assumes the root example.

```sh
python -m pip install ".[visual]"
python -m playwright install chromium
mdpres build
python tools/visual_check.py
```

The result is build/visual/comparison.png and a pair of PNGs per slide. Set CHROMIUM_PATH to use an existing Chromium binary. The LibreOffice render is an approximation of the PowerPoint display.

## Scope and deployment

This release uses a fixed 16:9 canvas and strict content binding. A metric grid uses editable text boxes. A table leaf creates a native PowerPoint table. The compiler does not generate prose, embed desktop fonts in PPTX, or import custom PowerPoint masters. Charts are drawn as editable shapes, not native PowerPoint charts. The HTML keeps speaker notes in hidden `aside` elements. The Reveal.js notes window is not bundled. If a block cannot fit, shorten or split it to keep the text readable.

The test workflow builds and validates the root deck and every example. The optional GitHub Pages workflow runs only on manual dispatch after Pages is configured for GitHub Actions. It publishes dist/web from the root project. Review the deck for private content first.

Read ARCHITECTURE.md for implementation details. Bundled assets include the Reveal.js 5.2.1 npm distribution under MIT and Noto fonts under the SIL Open Font License. See the license notices in presentation/vendor.
