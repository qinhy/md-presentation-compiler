---
name: build-presentation
description: Design and compile a source-linked Markdown slide deck in this project when asked for an offline presentation, editable PowerPoint, or changes to slide composition.
---

Read the deck workflow in AGENTS.md at the repository root. Use the installed mdpres CLI or python -m presentation from that root. Run `mdpres inspect` with its output discarded, then read only the block IDs you need from build/document.json. Read the existing plan once. Choose the narrative and group blocks to fit the intended audience. Create or update presentation-plan.json beside the source. Model custom composition on examples/retinaface/presentation-plan.json. Open schemas/presentation-plan.schema.json only when validation rejects the plan. Skip README.md, ARCHITECTURE.md and the compiler source unless the compiler must change. For visual checks, view one contact sheet, then only the slides that changed. Work without subagents.

Keep exact source values in the deck. Use intent for private planning context only. Set ratios and gaps without coordinates. Each leaf references a single source. Resolve missing references, stale fingerprints, and layout diagnostics before declaring success. Build both targets unless the request specifies one. Report any visual checks that were unavailable.
