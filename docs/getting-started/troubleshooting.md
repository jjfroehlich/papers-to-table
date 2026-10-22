# Troubleshooting

## First diagnostic step

Run terminal preflight:

```bash
python scripts/papers_to_table.py preflight --config app/config.json
```

This is the fastest way to confirm resolved inputs, PDF scope, and provider readiness.

## Common issues

### LM Studio not reachable

Symptoms:

- preflight readiness fails
- run exits early with provider readiness errors

Checks:

- LM Studio is running locally
- the config uses `provider.token = "lm_studio"`
- `provider.base_url` points at the local OpenAI-compatible LM Studio endpoint
- the configured model ids are available in LM Studio
- if required test deps are missing, install with `python scripts/papers_to_table.py install`

### Model unavailable or structured-output mismatch

Symptoms:

- readiness fails with model errors
- run artifacts show degraded or prompt-only behavior

Checks:

- inspect `run.json` and `summaries/reviewer_summary.json`
- inspect `diagnostics/provider_model_management.json`
- verify the configured model supports the expected structured-output path
- load/download the configured model in LM Studio, then rerun preflight

### Parser issues

Symptoms:

- preflight or run warnings mention parser availability
- PDFs parse poorly or fail early

Checks:

- inspect `parsed/{pdf_id}/diagnostics.json`
- inspect `matching/` and `diagnostics/run_stats.json`
- confirm parser dependencies are installed in the active environment

### Headless export refused

Symptoms:

- headless run ends with `review_required`

Cause:

- you asked for `--export` while reviewable proposals were still pending and `--accept-all` was not provided

Fix:

- use browser review, or
- rerun with `--accept-all --export` if unattended export is intentionally acceptable

### Eval confusion

Remember:

- eval scores run bundles; it does not run extraction
- missing or weak judge settings can change text-field scoring behavior
- comparison outputs are written under the eval `--out` directory

### Optimizer confusion

Remember:

- optimizer orchestrates main app + eval; it is not another extraction runtime
- smoke configs are only for contract checks
- real benchmark configs should not silently use fixture inputs
## Installation problems

Run `python scripts/papers_to_table.py doctor` to inspect installed runtimes and dependency readiness. It does not check whether a newer runtime has been released.

- **Unsupported Python dependency:** use a Python version supported by the reported dependency. An incompatible existing `.venv` is preserved; close running processes, move it aside and rerun installation with the compatible Python.
- **Download, checksum or package-audit failure:** resolve the reported error and rerun `install`. Do not bypass verification or run automatic `npm audit fix`; dependency corrections should come from a tested repository update.
- **Interrupted update:** the previous Node runtime is retained, but dependency installation may be incomplete. Rerun `install` after fixing the error.
- **Installer already running:** wait for it to finish. Remove `.runtime/install.lock` only after confirming no installer remains running.

## Review and export problems

### Review link no longer works

Restart with `python scripts/papers_to_table.py review` and open the complete newly printed URL. A link from an earlier server session will not work. For Agent Kit review, ask the agent to relaunch the workspace. Keep session URLs private.

### Save conflict or changed run

If another tab has changed decisions, download the unsaved request offered by the interface before reloading. In Agent Kit review, select **Refresh review**, then check the affected cells again. The downloaded request is a recovery aid, not an accepted review result. Changed inputs or proposals may require re-review.

### Incomplete or changed spreadsheet export

Keep the spreadsheet and its `.raw.json` companion together. If validation reports a missing or changed companion, preserve the files and regenerate the export from the original run data. See [Spreadsheet files](../main-app/outputs-and-artifacts.md#spreadsheet-files).

### Processing limit reached

A `resource_limit_exceeded` message identifies the limit and observed size. Use smaller inputs or adjust the relevant [processing limit](configuration.md#processing-limits) for a trusted workload. If reparsing is required, use a new run; cache refresh does not delete an existing parsed destination.

### Legacy runs

Migration is only needed when an older run cannot be opened under the current format. It creates a new directory and leaves the original unchanged. Existing decisions remain as history and must be reviewed again.

For a main-app run, from the repository root:

```bash
python scripts/migrate_main_run.py --run OLD_RUN --destination NEW_RUN --input table_path=TABLE_PATH --input pdf:PDF_ID=PDF_PATH
```

For an Agent Kit run, use its installed scripts (repository example):

```bash
python skills/papers-to-table-agent-kit/scripts/migrate_run.py --run OLD_RUN --destination NEW_RUN --input source_table_path=TABLE_PATH --input pdf:PDF_ID=PDF_PATH
```

Replace placeholders with actual paths and PDF identifiers. The destination must be new and outside the source. Repeat `--input RESOURCE_ID=PATH` for resources requested by the migration error. Agent Kit resources also include `schema_path` and `baseline_manifest_path`. For invalid legacy identifiers, repeat `--id OLD_ID=NEW_ID` as needed. If migration is interrupted, keep the original and use a different new destination for the retry.
