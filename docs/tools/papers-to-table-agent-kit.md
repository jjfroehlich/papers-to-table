# Papers-to-table Agent Kit

The **Agent Kit** lets an AI coding agent (such as Codex, Claude, or Antigravity) fill tables from PDFs with verifiable source quotes. It runs on its own, without installing the papers-to-table app or LM Studio.

![Two agent skills, with the portable agent kit highlighted](../diagrams/refined_svg/04_agent_skills_agent_kit_refined.svg)

## Installation and usage

Ask your agent to install the skill:

```text
Install the papers-to-table Agent Kit from https://github.com/jjfroehlich/papers-to-table/tree/main/skills/papers-to-table-agent-kit/
```

Or copy `skills/papers-to-table-agent-kit/` (including `assets/`, `references/`, `scripts/`, and `templates/`) into your agent's skills directory, then prompt naturally:

```text
Use the papers-to-table Agent Kit to fill this literature table from these PDFs. Preserve evidence for every proposed value.
```

## How it works

1. Checks your table and schema, asking before proceeding if column definitions are ambiguous.
2. Matches each PDF to its row (including multi-row papers covering multiple experiments or conditions).
3. Fills blank cells with values, quotes, page numbers, and short notes. It also separates explicit `no` answers from missing data (`unclear`).
4. Writes an unreviewed CSV first, then opens a browser review view so you can check quotes and export a reviewed CSV.

On corpora larger than roughly 5–8 PDFs, the kit asks before delegating paper batches to subagents (or you can add *"Subagent batching is authorized"* to your prompt). Cloud models can run 2–4 subagents in parallel. On a single local GPU, run 1 subagent at a time so the model stays in GPU memory.

## Browser review

![Agent Kit browser review workspace](../screenshots/agent-kit-review-workspace.png)

Open the URL printed by your agent to check each proposed value beside its numbered quotes and highlighted PDF page. Accept, edit, reject, or mark no data (with undo and multi-cell selection), then preview changes before exporting your reviewed CSV.

## Offline HTML review and exports

Exports are written to `RUN/exports/` (keep exported CSVs paired with their `.raw.json` files; see [Spreadsheet files](../main-app/outputs-and-artifacts.md#spreadsheet-files)). To export a single offline HTML file that bundles the PDFs for sharing or offline review:

```bash
python skills/papers-to-table-agent-kit/scripts/build_review_package.py --run RUN --with-review
```

Click **Finish review** in your browser to download `decisions.json`, then apply your decisions back to the run. Always generate review HTML yourself with the installed kit rather than opening untrusted HTML files:

```bash
python skills/papers-to-table-agent-kit/scripts/apply_review_decisions.py --run RUN --decisions downloaded_decisions.json
```

## When to use Agent Kit vs. Local App

Agent Kit is built for cloud coding agents so you get verifiable PDF quotes without any local setup (see [Approaches compared](../approaches-compared.md)). Because 24 GB local models tend to stall inside general coding agents, use the [papers-to-table local app](../main-app/browser-review.md) (or the [Local App skill](papers-to-table-local-app.md)) for local GPU runs. For expired review links or legacy runs, see [Troubleshooting](../getting-started/troubleshooting.md#review-and-export-problems).
