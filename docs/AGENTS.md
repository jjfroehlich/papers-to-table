# AGENTS.md

## Scope

Applies to all files under `docs/`. Use this alongside the root `AGENTS.md`; this file is more specific for documentation work.

## Primary audience

`docs/` is the **human-facing MkDocs manual** for researchers, scientists, and operators who want to understand what papers-to-table can do, how to use it, and how it works conceptually.

Do not treat `docs/` as a second copy of `specs/` or `specs/experiment-results.md`.

## Boundary between `docs/` and `specs/`

| Belongs in `docs/` (human manual) | Belongs in `specs/` (canonical specs & ledgers) |
| --- | --- |
| Plain-English onboarding, task guides, and workflows | Rebuild-grade implementation contracts and edge-case specs |
| Conceptual architecture and visual schematics | Internal module/function names, JSON schema internals, and code paths |
| Configuration recipes, CLI commands, and troubleshooting | Experiment run IDs, ablation tables, and decision ledgers (`experiment-results.md`) |
| Clean high-level benchmark takeaways for model choice | Detailed benchmark protocols, raw run artifacts, and task backlogs |

## Hard guardrails (do not add to published `docs/`)

- **No colored admonition boxes or unfoldable `<details>` boxes:** Avoid MkDocs Material callout boxes (`!!! tip`, `!!! note`, `!!! warning`, `!!! info`, `!!! important`) and collapsible `<details>` sections. State essential operational facts in 1–2 plain sentences where they matter; leave low-level internals and diagnostic catalogs in `specs/`.
- **No bottom navigation trailers:** Do not append `Next step →`, `Where to go next`, or `Start here` footers—the always-visible left sidebar handles page navigation.
- **No internal experiment-log leakage:** Never paste internal run shorthands (`q38d2`, `ft_j4_g26`, timestamped optimizer folders outside historical plot paths), git branch/commit hashes, or internal batch/phase labels (`Batch 1`, `post-Batch-1`, `Batch 4b-3`) into published pages. Record those in `specs/experiment-results.md`.
- **No implementation jargon in primary prose or captions:** Avoid raw internal enum constants, Python source filenames, library trivia (`pypdfium2`), or internal scoring tags (`atomic_checklist_v2`) in user prose and figure captions.
- **No backticks on plain numbers:** Write `12 chunks`, `0 crashes`, `9 datasets`—not `` `12` chunks ``. Reserve backticks strictly for file paths, commands, flags, config keys, exact config model IDs, and literal string tokens (`NOT_FOUND`, `hybrid`).
- **No ad-hoc changelog appending:** Do not append dated engineering notes or old-vs-new comparisons onto user pages. Update current guidance in place and keep historical snapshots in `specs/experiment-results.md`.

## Natural human voice, tables, and figures

Write like a clear, grounded researcher explaining the tool directly to a colleague, not like generated marketing copy or a spec dump:

- **Prefer concise paragraphs over bold-lead bullet walls:** Avoid turning sections into repeated `- **Label:** One tidy sentence.` lists. Explain concepts in 1–3 short sentences, and use plain bullets only when enumerating discrete items.
- **Let plots do the work:** Above a chart, state the main takeaway in 1–2 sentences without reciting all bar numbers in prose. Below a chart, keep captions to one short descriptive line (or omit if self-explanatory).
- **Clean table dataviz:** Keep tables to 3–6 columns, one value per cell, and uniform font styling. Do not mix bold numbers, italic multipliers, inline code pills, and bold links inside comparison cells. Put units in column headers and keep precision consistent.
- **Keep em-dashes rare and skip filler adverbs:** Use periods, commas, and parentheses instead of chaining clauses with `—`, and omit padded adverbs (`deliberately`, `strictly`, `cleanly`, `seamlessly`, `explicitly`, `automatically`, `consistently`).
- **Keep pages lean and single-source:** Aim for roughly 250–900 words per page. Do not copy live repository data (such as `table_gold.csv`) into static HTML tables in `docs/`, and do not repeat an SVG schematic with an identical Mermaid flowchart on the same page.

## Writing, structure, and formatting standards

- **Audience-first structure:** Open every page with 1–2 plain-English sentences explaining what the page covers. Lead with the happy path.
- **Heading convention:** Use sentence case for all headings (`# Install and quickstart`, `## How scoring works`). Keep existing `.md` filenames and linked `#anchor` IDs stable—or update every internal reference in the same pass.
- **Keep internal files out of the public site:** `docs/AGENTS.md`, `docs/README.md`, `docs/diagrams/refined_svg/README.md`, and `docs/screenshots/refreshing-screenshots.md` must stay listed under `exclude_docs:` in `tools/docs/mkdocs.yml`.

## Diagrams, plots, and screenshots

- Regenerate schematics via `docs/diagrams/make_refined_svg_schematics.py` rather than hand-editing generated `.svg`/`.png` outputs.
- Preserve the unified semantic palette across MkDocs, tables, plots, and schematics:
  - **Neutrals:** White canvas (`#FFFFFF`), paper tint (`#F7F8FA`), border (`#D9E0E8`), and dark slate-navy ink (`#102033`, muted `#475569`).
  - **Teal (`#0D8A82` / dark `#095C56`):** Primary brand accent (MkDocs links/accents, local `papers-to-table` app in plots/schematics, accepted deliverables, and single-hue sequential heatmap tables).
  - **Cobalt Blue (`#2563EB`):** Cloud Agent / `Agent Kit` in plots and schematics.
  - **Muted Amber (`#C27803`):** Reserved sparingly in schematics for human review and optional bounded fallback gates.
- When adding new plot filename patterns under `docs/plots/`, add matching responsive centering/width rules to `docs/stylesheets/extra.css`.

## Verification checklist

Before finishing any `docs/` change:

1. Run `python scripts/check_specs.py` (verifies canonical links, wrapper commands, `mkdocs.yml` exclusions, and docs hygiene).
2. Run `python scripts/papers_to_table.py docs build --strict` and confirm zero warnings.
3. Confirm no internal files (such as `docs/AGENTS.md`) were emitted into `site/`.
4. Verify all modified internal links, `#anchor` fragments, and image paths resolve cleanly.
