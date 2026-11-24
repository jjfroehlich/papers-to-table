# Headless And Accept-All

Use headless mode when you want to run extraction from the terminal, a script, or an AI agent without opening the browser UI.

## Basic Command

```bash
python scripts/papers_to_table.py headless \
  --config app/config.json \
  --accept-all \
  --export
```

You can also override paths on the command line instead of editing `app/config.json`:

```bash
python scripts/papers_to_table.py headless \
  --config app/config.json \
  --table-path /absolute/path/to/table.xlsx \
  --schema-path /absolute/path/to/schema.csv \
  --pdf-dir /absolute/path/to/pdfs \
  --accept-all \
  --export
```

## How `--accept-all` Works

- `--export` refuses to export unreviewed proposals unless you explicitly pass `--accept-all`.
- Auto-accepted values are **not** human-reviewed—the run artifacts record them as `automation_accept_all` so nothing looks falsely verified.

## Output & What to Check

The command prints a JSON summary with your resolved config, preflight status, run ID, artifact paths, reviewer summary, and export paths.

Before trusting exported values downstream, inspect:
- `summaries/run_summary.json` and `summaries/reviewer_summary.json` for warnings or degraded-mode flags.
- `review/decisions.jsonl`, `exports/audit_log_*.json`, and `exports/diagnostics_*.json` for the full audit trail.

### Decision Sources
- `human_individual`: individually reviewed in the browser UI.
- `human_bulk_accept`: bulk-accepted in the browser UI.
- `automation_accept_all`: auto-accepted via headless or agent `--accept-all`.
