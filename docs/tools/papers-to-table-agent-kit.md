# Papers-To-Table Agent Kit

The **Agent Kit** turns a general-purpose AI agent (like Codex or Claude) into an evidence-first paper-to-table assistant. It is completely standalone—you don't need to install the papers-to-table app, LM Studio, or any local model.

Hand the agent your PDFs, table, and column descriptions. It returns a filled CSV with page-level evidence and can open a local browser workspace so you can verify every value against its source PDF before exporting.

![Two agent skills, with the portable agent kit highlighted](../diagrams/refined_svg/04_agent_skills_agent_kit_refined.svg)

## Why Use It

- **Use the agent you already have:** relies on the agent's own reading and reasoning—no local app setup required.
- **Structured tables, not chat summaries:** fills your exact rows and columns and outputs a clean CSV.
- **Inspectable by default:** every proposed value carries supporting passages, page references, and a brief rationale.
- **Visual review when it counts:** the bundled browser UI shows each proposed value side by side with the PDF.
- **Safe with existing data:** pre-filled cells are preserved unless you explicitly ask the agent to check them.

## What Your Agent Will Do

1. Read your table and schema, asking you to clarify anything ambiguous.
2. Match PDFs to table rows (including multi-row tables where one paper contributes multiple experiments, conditions, or materials) and flag uncertain matches.
3. Extract missing values—matching schema granularity from concise values to multi-sentence attributed syntheses, and distinguishing closed-world negative answers (`no` from `allowed_values`) from open-world missing data—along with supporting quotes, page numbers, and explanations.
4. Deliver an agent-extracted CSV—and, if you ask for review, open the browser workspace and export a separate reviewed CSV of accepted cells.

You don't need to edit internal JSON files or run helper scripts yourself. (You can ask for CSV-only output, though skipping the evidence package means browser review won't be available.)

## Browser Review

![Agent Kit browser review workspace](../screenshots/agent-kit-review-workspace.png)

Compare each proposed value against its quoted passages (numbered `Quote 1`, `Quote 2`, … when multiple quotes support a cell) and source PDF, then accept, edit, or reject it. The workspace supports search, per-cell drafts, typed and length-adaptive multiline editors, 3-line table previews, PDF fit/focus controls, bulk selection (`Ctrl/Cmd`-click, `Shift`-click, or drag), **Undo last action**, and a before/after export preview. Exporting writes a new reviewed CSV without touching your original table.

## Installation

Tell your agent:

```text
Install the papers-to-table Agent Kit from https://github.com/jjfroehlich/papers-to-table/tree/main/skills/papers-to-table-agent-kit/
```

Or copy the full `skills/papers-to-table-agent-kit/` folder (keeping `assets/`, `references/`, `scripts/`, and `templates/` together) into your agent's skills directory.

Then prompt naturally:

```text
Use the papers-to-table Agent Kit to fill this literature table from these PDFs. Preserve evidence for every proposed value.
```

## When to Use the Local App Instead

Choose the [Local App skill](papers-to-table-local-app.md) if you want inference to stay local via LM Studio, need repeatable batch runs from a single config, or want the main app's full diagnostic run bundle.

## Trust & Benchmarks

Evidence makes extraction auditable, not infallible—still review important values, especially inferred ones without direct quotes.

In our 2026-06-15 benchmark (`20260615_004637_compare_models`, 3 replicates × 15 papers × 31 columns), Codex with GPT-5.5 xhigh achieved similar accuracy with and without the Agent Kit—meaning the structured evidence workflow didn't hurt extraction quality.

![Codex benchmark score distributions with and without the Agent Kit](../plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_agent_kit.jpg)

*See [Benchmark Datasets](benchmark-datasets.md) for how to interpret these scores.*

## Help with review and exports

Open the full review URL printed by the agent. For save conflicts or legacy runs, see [Troubleshooting](../getting-started/troubleshooting.md#review-and-export-problems). For offline HTML review and `.raw.json` companions, see [Outputs and Artifacts](../main-app/outputs-and-artifacts.md#agent-kit-exports-and-offline-review).
