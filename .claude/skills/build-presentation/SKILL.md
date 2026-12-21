---
name: build-presentation
description: Design and compile a source-linked Markdown slide deck in this project when asked for an offline presentation, editable PowerPoint, or changes to slide composition.
---

Read the deck workflow in AGENTS.md at the repository root. Use the installed mdpres CLI or python -m presentation from that root. Inspect the document and existing plan. Choose the narrative and group blocks to fit the intended audience. Create or update presentation-plan.json beside the source. Follow schemas/presentation-plan.schema.json and the custom composition in examples/retinaface.

Keep exact source values in the deck. Use intent for private planning context only. Set ratios and gaps without coordinates. Each leaf references a single source. Resolve missing references, stale fingerprints, and layout diagnostics before declaring success. Build both targets unless the request specifies one. Report any visual checks that were unavailable.
