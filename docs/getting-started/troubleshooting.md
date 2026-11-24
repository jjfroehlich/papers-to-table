# Troubleshooting

## Start With Preflight

When something isn't working, run terminal preflight first:

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

It quickly checks your config, input paths, PDF scope, and LM Studio connection.

## Common Issues

### LM Studio Not Reachable
- Make sure LM Studio's local server is running.
- Check that `provider.token` is `"lm_studio"` and `provider.base_url` points to your local endpoint (`http://localhost:1234` by default).
- Confirm the configured model IDs exist in LM Studio.

### Model Unavailable or Degraded Output
- Check `run.json`, `summaries/reviewer_summary.json`, and `diagnostics/provider_model_management.json` for details.
- Verify the model is downloaded/loaded in LM Studio and supports structured output, then rerun preflight.

### Parser Issues
- Check `parsed/{pdf_id}/diagnostics.json`, `matching/`, and `diagnostics/run_stats.json`.
- Confirm parser dependencies are installed (`python scripts/papers_to_table.py doctor`).

### Headless Export Refused (`review_required`)
`--export` won't export unreviewed proposals unless you explicitly pass `--accept-all`. Either review the run in the browser or rerun with `--accept-all --export` if auto-acceptance is what you want.

### Eval & Optimizer Notes
- **Eval** only scores existing run bundles or tables—it never runs extraction. Use two distinct judge models for real benchmarks.
- **Optimizer** orchestrates main-app + eval runs. Smoke configs are only for contract checks, not real benchmark numbers.

## Installation Problems

Run `python scripts/papers_to_table.py doctor` to inspect your local Python/Node setup (it runs offline).

- **Unsupported Python version:** if a dependency doesn't support your Python version yet, stop running processes, move `.venv` aside, and rerun `install` with a supported Python version.
- **Download, checksum, or audit failure:** fix the reported issue and rerun `install`. Don't bypass checks or run `npm audit fix` manually.
- **Interrupted update:** your previous Node runtime stays intact, but dependencies may be half-installed—just rerun `install`.
- **Installer already running:** wait for it to finish. Only delete `.runtime/install.lock` once you're sure no installer process is still running.

## Review and export problems

### Review link no longer works
Every server restart generates a new session token. Relaunch with `python scripts/papers_to_table.py review` (or ask your agent to relaunch Agent Kit review) and open the full new URL. Keep session URLs private.

### Save conflict or changed run
If another tab modified decisions, download the unsaved recovery file offered by the UI before reloading. In Agent Kit review, click **Refresh review** and re-check the affected cells.

### Incomplete or changed spreadsheet export
Always keep an exported spreadsheet together with its `.raw.json` companion file. If either is missing or edited, preserve them and re-export from the run bundle. See [Spreadsheet files](../main-app/outputs-and-artifacts.md#spreadsheet-files).

### Processing limit reached
A `resource_limit_exceeded` error tells you which bound was hit and how large the input was. Either shrink the input or raise the relevant [processing limit](configuration.md#processing-limits) for a trusted workload.

### Legacy runs
You only need to migrate an old run if the current app can't open it. Migration writes a brand-new folder and leaves the original untouched (old decisions are kept as history and need fresh review).

Main-app run (from the repository root):

```bash
python scripts/migrate_main_run.py --run OLD_RUN --destination NEW_RUN --input table_path=TABLE_PATH --input pdf:PDF_ID=PDF_PATH
```

Agent Kit run:

```bash
python skills/papers-to-table-agent-kit/scripts/migrate_run.py --run OLD_RUN --destination NEW_RUN --input source_table_path=TABLE_PATH --input pdf:PDF_ID=PDF_PATH
```

Repeat `--input RESOURCE_ID=PATH` for any external files requested by the error (and `--id OLD_ID=NEW_ID` for invalid legacy IDs). If migration fails partway, leave the original alone and retry with a fresh destination path.
