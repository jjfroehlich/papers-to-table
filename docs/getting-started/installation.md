# Install and quickstart

Papers-to-table installs into an isolated, project-local Python and Node environment so your system runtimes and global packages stay untouched.

## Requirements

- Windows, macOS, or Linux (x64 or ARM64) with a modern browser
- Python 3.11+ (`pip` and `venv`) and Git (if a brand-new Python minor release lacks wheels, use the previous stable version; Git Bash on Windows is only needed for Optimizer shell scripts under `tools/optimizer/scripts/`)
- [LM Studio](model-choice.md#lm-studio-setup) for local model inference (Node.js is downloaded and managed automatically by the installer)

## Install

Clone the repository and run setup from a terminal:

```bash
git clone https://github.com/jjfroehlich/papers-to-table.git papers-to-table
cd papers-to-table
python scripts/papers_to_table.py install
python scripts/papers_to_table.py doctor
```

`install` creates `.venv`, verifies Node LTS under `.runtime/`, and installs the main app, Eval, and Optimizer. Once installation finishes and your model is downloaded in LM Studio, `review`, `preflight`, `headless`, and `doctor` all run offline.

## Try a 5-minute test run

With [LM Studio running and a model downloaded](model-choice.md#lm-studio-setup), test the workflow on a small built-in dataset (`benchmark_datasets/massively_parallel_reporter_assays/`):

1. Copy the example config and set `provider.text_model.model_id` to your downloaded model:
   ```bash
   cp app/config.example.json app/config.json
   ```
2. Check your config, file paths, parser, and LM Studio connection:
   ```bash
   python scripts/papers_to_table.py preflight --config app/config.json
   ```
3. Launch the browser app and open the full URL printed in your terminal (including the `#` session token fragment):
   ```bash
   python scripts/papers_to_table.py review
   ```
4. Click **Check inputs**, then **Start run**. When extraction finishes, click **Start human review** to verify cells beside their PDF highlights and **Export reviewed workbook** (see [Browser review](../main-app/browser-review.md)).

## Core CLI commands

| Task | Command |
| --- | --- |
| Check readiness | `python scripts/papers_to_table.py preflight --config app/config.json` |
| Browser review UI | `python scripts/papers_to_table.py review` |
| Browse other runs | `python scripts/papers_to_table.py review --runs-dir /path/to/runs` |
| Headless extract | `python scripts/papers_to_table.py headless --config app/config.json` |
| Headless auto-export | `python scripts/papers_to_table.py headless --config app/config.json --accept-all --export` |
| Check environment | `python scripts/papers_to_table.py doctor` |

Headless `--export` requires prior browser review unless you pass `--accept-all` (see [Headless mode](../main-app/headless.md)).

## Updating and developer commands

After `git pull`, stop any running app servers and refresh dependencies (configs and existing run folders stay untouched):

```bash
python scripts/papers_to_table.py update
python scripts/papers_to_table.py doctor
```

To run tests, build the frontend, or invoke tools inside the managed environment without activating `.venv` manually:

```bash
python scripts/papers_to_table.py test backend
python scripts/papers_to_table.py dev build-frontend
python scripts/papers_to_table.py exec node --version
```
