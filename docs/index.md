# Papers-to-table

Papers-to-table is a local-first tool for extracting structured information from scientific PDFs into tables—whether that's technical parameters, experimental results, or author claims. Every proposed value is linked to a quote and highlighted in the source PDF so you can verify it before exporting. Companion tools handle benchmark scoring and parameter sweeps.

![Benchmark score distributions for local papers-to-table models and Codex with the agent-kit skill](plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_main_plot_docs.jpg)

*The realistic ceiling is [closer to 80–90% than 100%](tools/benchmark-datasets.md#interpreting-benchmark-scores) because some benchmark fields have more than one valid answer. Shown: [Eval scores](tools/eval.md) across 3 replicates × 3 benchmark datasets (15 papers, 31 fields = 1,395 extractions per tool). Each point is one dataset replicate; bars show the mean.*

## What It Does

- Takes a spreadsheet, a column schema, and a folder of PDFs.
- Parses the PDFs and matches them to your table rows.
- Proposes source-linked values for empty cells.
- Lets you accept, edit, reject, or mark proposals as no data in a browser UI.
- Exports a clean workbook copy alongside full audit artifacts.

## Primary Workflow

The main way to use papers-to-table is **browser mode**, where you launch runs, inspect highlighted PDF evidence, and export only the values you accept.

![Technical papers-to-table workflow](diagrams/refined_svg/01_readme_overview_refined.svg)

## Other Workflows

- **Headless CLI:** run extraction from the terminal or a script without the browser UI.
- **Eval:** score extracted tables against human-verified "gold" benchmark datasets.
- **Optimizer:** run repeatable sweeps comparing models, prompts, and config settings.

## Agent Skills

- **[Local App skill](tools/papers-to-table-local-app.md):** lets an AI agent drive your local papers-to-table install with LM Studio.
- **[Agent Kit](tools/papers-to-table-agent-kit.md):** standalone skill for commercial agents (like Codex or Claude) with its own evidence-backed review UI—no local app install needed.
