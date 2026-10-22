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
Papers-to-table is an experimental system to extract information from scientific PDFs into structured tables, using large language models. It can extract technical parameters, descriptions of results, or claims made by the authors. It runs fully local, and includes an interface for human review, auditable source evidence, and tools for benchmarking and development.

<p align="center">
  <img src="docs/diagrams/refined_svg/01_readme_user_overview_refined_larger.svg" width="760" alt="Illustrative papers-to-table workflow" />
</p>

## Relevance
Commercial literature tools extract structured information into table formats, see for example [Google Labs Science](https://labs.google/science/), [Elicit](https://elicit.com/), or [Scite](https://scite.ai/). This project here is free, open source, and can run fully local. It can be used for literature reviews, to experiment with large language models, or to be integrated in larger agentic research systems.

## Capability
Papers-to-table can successfully extract information from many papers as a long-running job and entirely local. And performance closes in on commercial systems. While other local agents (Hermes, or Codex with local LLM) failed to complete even the simplest extraction jobs. On top of that, there is a review interface so you can verify everything.

<p align="center">
  <img src="docs/plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_main_plot_readme.jpg" width="260" alt="Benchmark scores for two local papers-to-table models and Codex with GPT-5.5 xhigh" />
</p>

*The achievable ceiling [is not 100%, but more likely 80-90%](docs/tools/benchmark-datasets.md#interpreting-benchmark-scores) because some fields in the current benchmark datasets do not have a single correct answer. Shown: [Eval scores](docs/tools/eval.md) for different tools. 3 replicates x 3 benchmark datasets (15 papers, 31 information fields) = total of 1,395 extractions for each tool. Each point = one replicate of one benchmark dataset. Bars show mean.*

## Runtime
**3 hrs** to extract information for **30 columns from 50 publications** with model `google/gemma-4-12b-qat`. This was the best-scoring model in the latest benchmark (14.06.2026), with an eval score of 68% (close to the ceiling of probably 80-90%). For development tests, models `openai/gpt-oss-20b` or `google/gemma-4-e4b` can be used that take **5 or 10 minutes** for **50 individual extractions**. Runtime and capability depends on [model choice](docs/getting-started/model-choice.md).

## Hardware
Developed and benchmarked on 
 - Windows 11 Pro 64-bit
 - AMD Ryzen 9 5950X processor (16 cores / 32 threads)
 - 32 GB RAM
 - NVIDIA GeForce RTX 3090, 24 GB VRAM.

## Use with an AI agent

Papers-to-table includes two installable agent skills:

- **[Agent Kit](docs/tools/papers-to-table-agent-kit.md):** the portable option for Codex, Claude, and other capable agents. It does not require this app or LM Studio; the agent extracts an evidence-backed table and can give you a browser interface to inspect every proposed value against the source PDF.
- **[Local App](docs/tools/papers-to-table-local-app.md):** lets an agent operate the installed papers-to-table pipeline with a local model, normally through LM Studio. Choose it for private, repeatable, app-backed batch extraction and standard run bundles.

Tell your agent to install either skill directly from the corresponding folder under [`skills/`](skills/).

## Quickstart
### 1. Install
Install Python (3.11 or newer, supported by the app dependencies) and Git first; Node/npm are installed automatically. See the [installation guide](docs/getting-started/installation.md) for platforms and troubleshooting. From the repository root:

```bash
python scripts/papers_to_table.py install
```

This creates a project-local Python environment, downloads and verifies the latest Node LTS, and installs backend, frontend, eval, and optimizer dependencies without modifying system runtimes. Use `python scripts/papers_to_table.py update` to refresh the runtime and dependencies after updating the checkout, and `python scripts/papers_to_table.py doctor` to check setup. You also need [LM Studio](docs/getting-started/lm-studio.md), and [a model](docs/getting-started/model-choice.md), current default is `google/gemma-4-e4b` (capable and faster).

### 2. Define task
To define which information to extract, [prepare a table and a schema](docs/getting-started/prepare-schema.md). The table carries one column for each information, and the schema .csv file contains two columns `column_name` (matching the table column name) and `description` (clarify what information is sought for this field). 

### 3. Run

```bash
python scripts/papers_to_table.py review
```

This starts the [browser-based app](docs/main-app/browser-review.md), at the complete authenticated session URL printed by the launcher. Open that URL including its fragment.


## Review interface

<img src="docs/screenshots/review-workspace.png" width="800" alt="Review workspace screenshot" />


## Architecture

![Technical papers-to-table workflow](docs/diagrams/refined_svg/01_readme_overview_refined.svg)

![Main-app extraction, review, and export lifecycle](docs/diagrams/refined_svg/02_main_app_lifecycle_refined.svg)


## Core commands

### Main app 
This is the primary workflow where the [browser interface](docs/main-app/browser-review.md) can be used to inspect evidence, and accept or edit proposals. 

```bash
python scripts/papers_to_table.py review
```

Use `--runs-dir PATH` to choose the initial directory shown in the run list. This review directory remains independent from the output directory used to create a new run.

### Command-line interface
Use [headless mode](docs/main-app/headless.md) when a terminal workflow or agent needs to run the app without human review. 

```bash
python scripts/papers_to_table.py headless \
  --config app/config.json \
  --accept-all \
  --export
```

### Optimizer tool
[Optimizer](docs/tools/optimizer.md) is an orchestration tool for testing models, prompts, and configuration parameters.

```bash
python scripts/papers_to_table.py optimizer dev-check
python scripts/papers_to_table.py optimizer compare-models
python scripts/papers_to_table.py optimizer full-benchmark
```

### Eval tool
[Eval](docs/tools/eval.md) scores main-app output against [benchmarking datasets](docs/tools/benchmark-datasets.md) to create benchmark scores. 

```bash
python scripts/papers_to_table.py eval \
  --run /absolute/path/to/run_bundle \
  --gold /absolute/path/to/gold.csv \
  --schema /absolute/path/to/schema.json \
  --out /absolute/path/to/eval_out
```

## Documentation
Read the [manual](https://papers-to-table.readthedocs.io/en/latest/) or browse its [source files](docs/).

## Support

Get in touch if you have feedback or want to contribute.

## License

See [Apache License 2.0](LICENSE).
