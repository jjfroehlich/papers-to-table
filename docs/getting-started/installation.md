# Installation

## Main app and companion apps

Install Python 3.11 or newer with `pip` and `venv`, and Git. Node/npm are installed for you. Windows users need Git Bash only for Bash wrapper scripts and optimizer shell workflows.

Supported systems are Windows, macOS and glibc-based Linux on x64 or ARM64 with an official Node distribution. Use a current browser. If a newly released Python version is not yet supported by a dependency, use a supported Python version instead.

```bash
git clone https://github.com/jjfroehlich/papers-to-table.git papers-to-table
cd papers-to-table
python scripts/papers_to_table.py install
python scripts/papers_to_table.py doctor
python scripts/papers_to_table.py review
```

The installer sets up project-local Python dependencies and the latest stable Node LTS. It preserves existing configuration, inputs, results and system runtimes. First installation requires internet access and may download substantial dependencies.

For extraction, also install [LM Studio](lm-studio.md) and [a suitable model](model-choice.md). App installation does not download models or run extraction.

Open the complete URL printed by `review`. Select your table, schema, PDFs and output folder, then start a run. The app may ask you to approve access to selected folders and inputs. See [Browser Review](../main-app/browser-review.md) for the workflow.

## Updates and diagnostics

Stop running app processes and update your checkout through your normal Git workflow, then run:

```bash
python scripts/papers_to_table.py update
python scripts/papers_to_table.py doctor
```

`update` refreshes the managed runtimes and dependencies; it does not pull Git changes. Normal startup and `doctor` do not download updates. Offline startup works after setup, although cloud providers and uncached models may still need internet access.

If installation or startup fails, see [Troubleshooting](troubleshooting.md). Instructions for opening older runs are under [Legacy runs](troubleshooting.md#legacy-runs); they are not part of ordinary installation.

## Development tools

Use the managed environment without activating it manually:

```bash
python scripts/papers_to_table.py exec node --version
python scripts/papers_to_table.py exec python -m pytest app/tests/backend
python scripts/papers_to_table.py exec npm --prefix app/frontend run build
```

Repository build/test wrappers use the same runtimes. For documentation builds and platform checks, see the [documentation development guide](https://github.com/jjfroehlich/papers-to-table/blob/main/docs/README.md).
