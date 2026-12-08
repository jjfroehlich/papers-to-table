<p align="center">
  <img src="./app/frontend/public/banner_1.jpg" width="860" alt="papers-to-table" />
</p>

<p align="center">
  <a href="https://papers-to-table.readthedocs.io/en/latest/">
    <img src="https://readthedocs.org/projects/papers-to-table/badge/?version=latest" alt="Documentation" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/license-Apache%202.0-0D8A82" alt="Apache 2.0 License" />
  </a>
  <a href="https://papers-to-table.readthedocs.io/en/latest/getting-started/installation/">
    <img src="https://img.shields.io/badge/python-3.11%2B-0D8A82" alt="Python 3.11+" />
  </a>
</p>

<p align="center">
  <strong>Extract structured data from scientific PDFs into spreadsheets using local or cloud LLMs, with every value linked to its highlighted source quote for fast human review.</strong>
</p>

<p align="center">
  <img src="docs/diagrams/refined_svg/01_readme_user_overview_refined_larger.svg" width="780" alt="Papers-to-table workflow from source PDF to reviewed table" />
</p>

<p align="center">
  <img src="docs/screenshots/review-workspace.png" width="780" alt="Three-pane browser review workspace with highlighted PDF quotes" />
</p>

<p align="center">
  <em>Inspect each proposed cell beside its highlighted PDF quote, then export only accepted values to a new spreadsheet.</em>
</p>

## Two ways to use it

### 1. Local app (private, offline, 1 GPU + LM Studio)

Keep unpublished PDFs on your own machine. Requires Python 3.11+, Git, and [LM Studio](https://papers-to-table.readthedocs.io/en/latest/getting-started/model-choice/#lm-studio-setup) (Node is managed automatically).

```bash
git clone https://github.com/jjfroehlich/papers-to-table.git
cd papers-to-table
python scripts/papers_to_table.py install
python scripts/papers_to_table.py review
```

Open the session URL printed in your terminal to launch runs, verify PDF highlights, and export audited XLSX workbooks. See [Install and quickstart](https://papers-to-table.readthedocs.io/en/latest/getting-started/installation/) or [Headless mode](https://papers-to-table.readthedocs.io/en/latest/main-app/headless/) for scripted batch runs.

### 2. Standalone Agent Kit (no app install — Codex, Claude, Antigravity)

Add verifiable PDF quotes and a browser review workspace to your cloud coding agent without installing the local app or LM Studio. Ask your agent:

```text
Install the papers-to-table Agent Kit from https://github.com/jjfroehlich/papers-to-table/tree/main/skills/papers-to-table-agent-kit/
```

To let an agent drive your local LM Studio pipeline instead, install the [Local App skill](https://papers-to-table.readthedocs.io/en/latest/tools/papers-to-table-local-app/) from [`skills/`](skills/).

## Benchmarks

Across our 9-domain benchmark (57 open-access PDFs, 666 target cells), cloud coding agents score 92.6–97.8%, and with [Agent Kit](https://papers-to-table.readthedocs.io/en/latest/tools/papers-to-table-agent-kit/) an agent adds reviewable PDF quotes and a browser review UI while keeping its accuracy. On a single 24 GB GPU (`qwen/qwen3.8-27b`, `Q4_K_M`), local papers-to-table reaches 88.6% at roughly 0.6¢ per paper in electricity. Running those same local models inside general coding agents (Hermes, OpenCode) stalled on 7 of 8 runs and scored 20.2–78.5% after longer runtimes.

<p align="center">
  <img src="docs/plots/20261130_9dataset_release/9dataset_main_plot_summary.png" width="760" alt="9-domain benchmark scores across cloud coding agents and local papers-to-table models" />
</p>

<p align="center">
  <em>Unweighted 9-domain scores across 57 PDFs and 666 target cells. See <a href="https://papers-to-table.readthedocs.io/en/latest/approaches-compared/">Approaches compared</a> for the full comparison table, cost, and runtime charts.</em>
</p>

## Documentation & tools

| Guide | Covers |
| --- | --- |
| [Getting Started](https://papers-to-table.readthedocs.io/en/latest/getting-started/installation/) | Install, LM Studio, model choice, and schema setup |
| [Approaches compared](https://papers-to-table.readthedocs.io/en/latest/approaches-compared/) | Accuracy, claim synthesis, cost, and runtime |
| [Main App](https://papers-to-table.readthedocs.io/en/latest/main-app/browser-review/) | Browser review, table verification, headless CLI, and architecture |
| [Agent Skills](https://papers-to-table.readthedocs.io/en/latest/tools/papers-to-table-agent-kit/) | Standalone Agent Kit and Local App skill |
| [Benchmarks & Eval](https://papers-to-table.readthedocs.io/en/latest/tools/benchmark-datasets/) | 9 datasets, automated scoring, and sweep runner |

## Support & license

Open an issue on [GitHub Issues](https://github.com/jjfroehlich/papers-to-table/issues) for bugs, feedback, or contributions. Released under the [Apache License 2.0](LICENSE).
