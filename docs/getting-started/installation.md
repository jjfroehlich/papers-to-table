# Installation

## Main App and Companion Tools

You'll need Python 3.11+ (with `pip` and `venv`) and Git. Node and npm are installed automatically—you don't need to set them up yourself. On Windows, Git Bash is only needed if you run Bash wrapper scripts or optimizer shell workflows.

Supported platforms are Windows, macOS, and glibc-based Linux (x64 or ARM64) with a modern browser. If a brand-new Python release isn't yet supported by one of the dependencies, use the previous minor Python version.

```bash
git clone https://github.com/jjfroehlich/papers-to-table.git papers-to-table
cd papers-to-table
python scripts/papers_to_table.py install
python scripts/papers_to_table.py doctor
python scripts/papers_to_table.py review
```

The installer sets up a project-local Python `.venv` and the latest Node LTS without touching your system runtimes, configs, or existing results. First-time setup needs internet access and downloads several large dependencies.

To actually run extractions, install [LM Studio](lm-studio.md) and download [a model](model-choice.md).

When you run `review`, open the complete URL printed in your terminal (including the `#` fragment). From there you can pick your table, schema, PDFs, and output folder, approve folder access when prompted, and start a run. See [Browser Review](../main-app/browser-review.md) for the full walkthrough.

## Updating and Diagnostics

Stop any running app servers, pull the latest Git changes, and refresh the local environment:

```bash
python scripts/papers_to_table.py update
python scripts/papers_to_table.py doctor
```

`update` refreshes dependencies and Node LTS without running `git pull`. After installation, normal startup and `doctor` work offline (assuming your local model is already downloaded).

If something goes wrong, check [Troubleshooting](troubleshooting.md). For migrating old run folders, see [Legacy runs](troubleshooting.md#legacy-runs).

## Development Commands

Run tools inside the managed environment without manually activating `.venv`:

```bash
python scripts/papers_to_table.py exec node --version
cd app && python ../scripts/papers_to_table.py exec python -m pytest tests/backend
python scripts/papers_to_table.py exec npm --prefix app/frontend run build
```

For building these docs locally or running platform checks, see the [documentation guide](https://github.com/jjfroehlich/papers-to-table/blob/main/docs/README.md).
