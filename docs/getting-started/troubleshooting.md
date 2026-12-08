# Troubleshooting

Start with terminal preflight to isolate config, file-path, parser, and LM Studio issues in a few seconds:

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

For Python, Node, or package issues, run offline environment checks:

```bash
python scripts/papers_to_table.py doctor
```

## Provider and extraction issues

### LM Studio not reachable
Confirm LM Studio's Developer server is running at `http://localhost:1234`, `provider.token` is `"lm_studio"`, and `model_id` matches the exact identifier shown in LM Studio.

### Model unavailable or degraded output
Confirm the model is downloaded in LM Studio and rerun `preflight`. Check `run.json`, `summaries/reviewer_summary.json`, and `diagnostics/provider_model_management.json` inside the run folder for load, timeout, or fallback messages.

### Parser issues
Check `parsed/{pdf_id}/diagnostics.json`, `matching/`, and `diagnostics/run_stats.json` in the run folder, and verify parser packages with `python scripts/papers_to_table.py doctor`.

### Headless export refused (`review_required`)
`--export` blocks unreviewed exports by default. Open the run in `python scripts/papers_to_table.py review` first, or pass `--accept-all --export` for unattended export.

## Installation problems

If a brand-new Python minor version lacks dependency wheels, stop running servers, move `.venv` aside, and rerun `python scripts/papers_to_table.py install` with the previous stable Python release. If a download or checksum check fails, fix the network issue and rerun `install` rather than bypassing integrity checks. If `.runtime/install.lock` reports an active installer, wait for any running `install` or `update` process to finish before removing the lock file.

## Review and export problems

### Review link no longer works
Every server restart generates a new `#` session token. Relaunch `python scripts/papers_to_table.py review` (or ask your agent to relaunch Agent Kit review) and open the full new URL printed in the terminal.

### Save conflict or changed run
If another browser tab saved decisions concurrently, download the recovery file offered by the UI before reloading (or click **Refresh review** in Agent Kit).

### Incomplete or changed spreadsheet export
Keep every exported spreadsheet paired with its `.raw.json` companion file. If either file is missing or edited externally, re-export from the run bundle (see [Spreadsheet files](../main-app/outputs-and-artifacts.md#spreadsheet-files)).

### Processing limit reached
A `resource_limit_exceeded` error names the tripped safety cap and observed size. Split the input or raise that [processing limit](configuration.md#processing-limits) for a trusted workload.

### Legacy runs
Migrate an older run only if the current app cannot open it. Migration writes a new folder and leaves the original run untouched:

```bash
# Main-app run
python scripts/migrate_main_run.py \
  --run OLD_RUN \
  --destination NEW_RUN \
  --input table_path=TABLE_PATH \
  --input pdf:PDF_ID=PDF_PATH

# Agent Kit run
python skills/papers-to-table-agent-kit/scripts/migrate_run.py \
  --run OLD_RUN \
  --destination NEW_RUN \
  --input source_table_path=TABLE_PATH \
  --input pdf:PDF_ID=PDF_PATH
```

Repeat `--input RESOURCE_ID=PATH` for any external files listed in the error message.
