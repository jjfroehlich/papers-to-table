# Headless usage reference

Browser setup requires **Check inputs** and input approval before launch. Selective reruns are a browser/API workflow creating a linked run; do not simulate them by editing a parent run or accepting pending values.

Follow the [main skill](../SKILL.md) for schema authority and acceptance permission.

Ordinary extraction (proposals remain pending for browser review):

```bash
python scripts/papers_to_table.py preflight --config app/config.json
python scripts/papers_to_table.py headless --config app/config.json
```

Prefer task-specific path overrides for one-off runs, using the same inputs in both commands:

```bash
python scripts/papers_to_table.py preflight --config app/config.json --table-path TASK/table.xlsx --schema-path TASK/schema.csv --pdf-dir TASK/pdfs
python scripts/papers_to_table.py headless --config app/config.json --table-path TASK/table.xlsx --schema-path TASK/schema.csv --pdf-dir TASK/pdfs
```

For other config fields, copy the config to a task-specific file, preserve or correctly rebase path resolution, and validate the resolved paths in preflight. Do not alter persistent configuration merely for a one-off run.

When user authorization covers automatic acceptance and export, including applicable standing authorization:

```bash
python scripts/papers_to_table.py headless --config TASK/config.json --accept-all --export
```

Run preflight against that same task config first. This records `automation_accept_all` decisions; the results are not human-reviewed. Without that authorization, review in the browser before export. A request for unattended extraction alone is insufficient.
