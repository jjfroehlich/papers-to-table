# Headless mode

Headless mode runs the same extraction pipeline and writes the same run bundle as browser mode, controlled from a terminal, script, or AI agent.

## Extract headless, review later in the browser

Run batch extraction unattended, then inspect highlighted PDF quotes in the browser afterward:

```bash
python scripts/papers_to_table.py headless --config app/config.json
python scripts/papers_to_table.py review
```

## Unattended extract and export (`--accept-all`)

`--export` refuses to export unreviewed proposals unless you pass `--accept-all`. Auto-accepted cells are recorded as `automation_accept_all` in the audit log so automated outputs stay distinct from human-reviewed tables:

```bash
python scripts/papers_to_table.py headless \
  --config app/config.json \
  --accept-all \
  --export
```

You can also override paths on the command line without editing `app/config.json`:

```bash
python scripts/papers_to_table.py headless \
  --config app/config.json \
  --table-path /absolute/path/to/table.xlsx \
  --schema-path /absolute/path/to/schema.csv \
  --pdf-dir /absolute/path/to/pdfs \
  --accept-all \
  --export
```

## Checking headless output

The command prints a JSON summary with resolved config, preflight status, run ID, and output paths. Check `summaries/run_summary.json` and `summaries/reviewer_summary.json` for warnings or missing cells before using exported values downstream (see [Outputs and artifacts](outputs-and-artifacts.md#review-history-and-selective-reruns)).
