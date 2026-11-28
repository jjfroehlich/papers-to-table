# Prepare Table and Schema

Papers-to-table needs two small files to know what to extract: a **table** (your papers and columns) and a **schema** (what each column means).

You can download starter templates right from the browser launch form. Clicking **Check inputs** previews the first 10 rows and all schema fields, validates column names and categories, and flags overly short descriptions before you start a run.

## Table

Each row is a paper and each column is a field to fill or verify. The app uses `Title`, `Authors`, and `Publication Year` to match PDFs to existing rows. Any PDF that doesn't match an existing row gets a new row created automatically from its extracted metadata.

Leave cells empty where you want proposals generated. Pre-filled cells are skipped in normal mode and checked in `verify` mode.

```csv
Title,Authors,Publication Year,Species,Model system,DNA extraction kit
Example paper title,"Smith, J.; Doe, A.",2024,,,
```

## Schema

Your schema CSV is the extraction prompt contract—it tells the LLM exactly what to look for. Each row maps a table column to a description:

```csv
column_name,description
Species,Species used in the assay or model system.
Model system,Cell line or organism context used for the reported experiments.
DNA extraction kit,Name of the DNA extraction kit used for genomic DNA extraction.
```

Don't include `Title`, `Authors`, or `Publication Year` in the schema—the app handles those automatically.

**Rules:**
- `column_name` must match the table header exactly.
- `description` should clearly define the target value and what counts as valid evidence.

**Optional columns:**
- `field_type`: `text`, `number`, `categorical`, or `boolean`.
- `allowed_values`: pipe-delimited options such as `yes|no` (or a JSON array such as `["yes", "no"]`) for `categorical` fields only.
- `is_row_scope`: `true` / `false` (default `false`). Optional explicit marker for pre-filled scoping columns (e.g. `Target Experiment`, `Cohort`, `Arm`, or `Claim`) when multiple rows share the same PDF; pre-filled distinguishing columns are also auto-detected automatically in normal runs. Scoping columns are never extracted or masked in eval mode and are forwarded into retrieval queries and extraction prompts.

## Writing Good Descriptions

Because descriptions go straight into the extraction prompt, clear descriptions make a big difference. Feel free to draft them with an LLM, then review them carefully—clarify what you want without smuggling in default answers that might encourage guessing.

- Ask for the reported parameter, result, or claim—not a workflow step.
- Specify units, scope, and what counts as supporting evidence.
- Keep one extractable concept per column.
- Use `allowed_values` (e.g. `yes|no`) whenever the answer should come from a fixed set.
- For free-text summary, author-claim, mechanism, protocol, limitation, or recommendation columns, set `field_type=text`, describe the desired 1–3 sentence synthesis directly in `description`, and state whether absent recommendations or caveats should remain unresolved (`unclear`) rather than inferred.
