<p align="center">
  <img src="./app/frontend/public/banner_1.jpg" width="900" alt="Title banner" />
</p>

<p align="center">
  <a href="https://papers-to-table.readthedocs.io/en/latest/">
    <img src="https://readthedocs.org/projects/papers-to-table/badge/?version=latest"
         alt="Documentation status" />
  </a>
</p>

## Purpose
Papers-to-table is an experimental, local-first tool that extracts structured data from scientific PDFs into tables using large language models. Use it to pull out technical parameters, experimental results, or author claims—complete with source highlights, a human review UI, audit logs, and built-in benchmarking tools.

<p align="center">
  <img src="docs/diagrams/refined_svg/01_readme_user_overview_refined_larger.svg" width="760" alt="Illustrative papers-to-table workflow" />
</p>

## Relevance
Commercial literature tools like [Google Labs Science](https://labs.google/science/), [Elicit](https://elicit.com/), and [Scite](https://scite.ai/) turn papers into structured tables. Papers-to-table is free, open source, and runs entirely on your own machine—whether you're doing a literature review, experimenting with local LLMs, or plugging extraction into an agentic research workflow.

## Capability
Papers-to-table handles long-running batch extraction across many papers completely locally, approaching commercial-tool quality where general local agents (such as Hermes or Codex with a local LLM) struggled to finish even simple extraction jobs. Every extracted cell is backed by source evidence you can inspect in the review interface.

<p align="center">
  <img src="docs/plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_main_plot_readme.jpg" width="260" alt="Benchmark scores for two local papers-to-table models and Codex with GPT-5.5 xhigh" />
</p>

*The realistic ceiling is [closer to 80–90% than 100%](docs/tools/benchmark-datasets.md#interpreting-benchmark-scores) because some benchmark fields have more than one valid phrasing. Shown: [Eval scores](docs/tools/eval.md) across 3 replicates × 3 benchmark datasets (15 papers, 31 fields = 1,395 extractions per tool). Each point is one dataset replicate; bars show the mean.*

## Runtime
On an RTX 3090 (24 GB VRAM), the current default model (`qwen/qwen3.8-27b` `Q4_K_M`, **`86.7%`** cell-weighted across all 9 canonical datasets / `666` cells in `198.9 min`) is closely followed by `thinkingmachines/inkling-2-mini` (`Q4_K_M`, **`85.7%`**, #1 on 4 of 9 domains, `385.5 min`). For faster 24 GB iteration, `google/gemma-4-26b-a4b` (`Q4_K_M`, **`78.8%`**) finishes all 9 datasets in `135.1 min`, and `google/gemma-4-e4b` (~6.3 GB `Q4_K_M`, `63.3%`, `122.7 min`) runs on `<16 GB` VRAM GPUs. See [model choice](docs/getting-started/model-choice.md) and [benchmark datasets](docs/tools/benchmark-datasets.md) for full trade-offs.

## Hardware
Developed and benchmarked on:
- Windows 11 Pro 64-bit
- AMD Ryzen 9 5950X (16 cores / 32 threads)
- 32 GB RAM
- NVIDIA GeForce RTX 3090 (24 GB VRAM)

## Use with an AI agent

Papers-to-table ships with two installable agent skills under [`skills/`](skills/):

- **[Agent Kit](docs/tools/papers-to-table-agent-kit.md):** standalone and portable for Codex, Claude, and other capable agents. No app install or LM Studio required—the agent builds an evidence-backed table and can open a browser view to inspect every value against its PDF.
- **[Local App](docs/tools/papers-to-table-local-app.md):** lets an agent drive the installed local pipeline (typically via LM Studio) for private, repeatable batch runs and full diagnostic bundles.

Point your agent to either folder under [`skills/`](skills/) to install it.

## Quickstart
### 1. Install
Make sure Python (3.11+) and Git are installed; Node/npm are managed automatically. See the [installation guide](docs/getting-started/installation.md) for platform notes. From the repository root:

```bash
python scripts/papers_to_table.py install
```

This creates a project-local Python environment, fetches and verifies Node LTS, and installs all dependencies without touching your system runtimes. Use `update` after pulling new changes and `doctor` to verify your setup. You'll also need [LM Studio](docs/getting-started/lm-studio.md) and a [local model](docs/getting-started/model-choice.md) (default: `qwen/qwen3.8-27b` on 24 GB VRAM; `google/gemma-4-e4b` on `<16 GB` VRAM).

### 2. Define your task
[Prepare a table and a schema](docs/getting-started/prepare-schema.md). Your table has one column per target field, and your schema `.csv` maps each `column_name` to a clear `description` of what to extract.

### 3. Run

```bash
python scripts/papers_to_table.py review
```

Open the full session URL printed by the launcher (including the `#` fragment) to use the [browser review interface](docs/main-app/browser-review.md).

## Review interface

<img src="docs/screenshots/review-workspace.png" width="800" alt="Review workspace screenshot" />

## Architecture

![Technical papers-to-table workflow](docs/diagrams/refined_svg/01_readme_overview_refined.svg)

![Main-app extraction, review, and export lifecycle](docs/diagrams/refined_svg/02_main_app_lifecycle_refined.svg)

## Core commands

### Main app
Launch the [browser interface](docs/main-app/browser-review.md) to run extractions, inspect PDF evidence, and export reviewed tables:

```bash
python scripts/papers_to_table.py review
```

Pass `--runs-dir PATH` to browse existing run bundles in another folder (this doesn't change where new runs are written).

### Command-line interface
Use [headless mode](docs/main-app/headless.md) for scripted or agent-driven runs without the browser UI:

```bash
python scripts/papers_to_table.py headless \
  --config app/config.json \
  --accept-all \
  --export
```

### Optimizer tool
[Optimizer](docs/tools/optimizer.md) automates multi-run sweeps across models, prompts, and config parameters:

```bash
python scripts/papers_to_table.py optimizer dev-check
python scripts/papers_to_table.py optimizer diff --baseline <base_dir> --candidate <cand_dir>
python scripts/papers_to_table.py optimizer compare-models
python scripts/papers_to_table.py optimizer full-benchmark
```

### Eval tool
[Eval](docs/tools/eval.md) scores extracted tables against [benchmark datasets](docs/tools/benchmark-datasets.md):

```bash
python scripts/papers_to_table.py eval \
  --run /absolute/path/to/run_bundle \
  --gold /absolute/path/to/gold.csv \
  --schema /absolute/path/to/schema.json \
  --out /absolute/path/to/eval_out
```

## Documentation
Read the [online manual](https://papers-to-table.readthedocs.io/en/latest/) or browse [`docs/`](docs/).

## Support
Open an issue on [GitHub Issues](https://github.com/jjfroehlich/papers-to-table/issues) for bugs, feedback, or contributions.

## License
[Apache License 2.0](LICENSE).
