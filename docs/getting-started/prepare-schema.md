# Prepare table and schema

Papers-to-table takes two input files alongside your PDFs: a **table** listing your rows and columns, and a **schema** defining what each column extracts. You can also download starter templates directly from the browser launch form.

## The table (CSV or XLSX)

Each row represents one paper (or one condition inside a paper), and each column is a field to fill or verify:

- PDFs match to rows using `DOI` (or Link/URL columns) plus `Title`, `Authors`, and `Publication Year`.
- In browser mode, unmatched PDFs stage new rows from parsed paper metadata.
- Blank target cells receive new proposals; pre-filled cells are skipped unless `verify_mode` is enabled.

```csv
Title,Authors,Publication Year,DOI,Species,Sample size (N),Uses UMI
Example paper title,"Smith, J.; Doe, A.",2024,10.1000/example,,,
```

## The schema (`schema.csv`)

Each row in `schema.csv` defines one target column. Omit bibliographic columns (`Title`, `Authors`, `Publication Year`, `DOI`) unless you want them extracted or verified.

```csv
column_name,description,field_type,allowed_values
Species,Species used in the primary assay or model system.,text,
Sample size (N),Total number of analyzed participants or biological samples in this study.,number,
Uses UMI,Whether unique molecular identifiers (UMIs) were used in library preparation; return no if the protocol describes library prep without UMIs.,categorical,yes|no
```

| Column | Required | Purpose |
| --- | --- | --- |
| `column_name` | Yes | Matches the table header verbatim |
| `description` | Yes | Defines what to extract, units, scope, and missing-data behavior |
| `field_type` | No | `text`, `number`, `categorical`, or `boolean` |
| `allowed_values` | No | Pipe-delimited choices (`yes\|no`) or JSON array for `categorical` fields |
| `is_row_scope` | No | `true` or `false` (default `false`); marks pre-filled columns that separate multiple rows from one PDF |

### Multi-row papers (`is_row_scope`)

When one PDF contributes multiple rows (such as separate experiments, cohorts, or alloys), add a pre-filled scoping column to your table and set `is_row_scope=true` in `schema.csv` (or list it in `matching.row_scope_columns`). Scoping values are never overwritten and keep sibling rows separate during retrieval and prompting:

```csv
Title,Authors,Publication Year,Target Experiment,Participants (N),Primary outcome
Body ownership study,"Samad, M.; Shams, L.",2015,Experiment 1,,
Body ownership study,"Samad, M.; Shams, L.",2015,Experiment 2,,
```

## Example extractions

| Column | Schema description | Proposed value | PDF evidence |
| --- | --- | --- | --- |
| `Total patients (N)` | Total analyzed patients in the main cohort after exclusions (`number`). | `200` | Verbatim quote (p. 2) reporting 200 analyzed patients |
| `Uses UMI` | Whether UMIs were used in library prep; return `no` if library prep omits UMIs (`yes\|no`). | `no` | Methods quote (p. 6) describing direct TruSeq amplification without barcoding |
| `Main conclusion` | 1–3 factual sentences summarizing the primary conclusion and stated limitation (`text`). | `CO-RADS showed high diagnostic accuracy, though single-center design limits generalizability.` | Highlighted quotes from Discussion and Limitations (pp. 7–8) |

When a paper does not report a requested value, the cell stays `unclear` instead of guessing so you can confirm **No data** during review.

## Writing clear descriptions

Specific column descriptions are the easiest way to improve accuracy. Keep one concept per column, specify units and scope, use `allowed_values` for fixed categories, and state whether an absent feature should stay `unclear` or map to `no`.

| Vague description | Clearer description |
| --- | --- |
| `Sample size` | `Total patients analyzed in the primary cohort (integer; exclude screened-only subjects).` |
| `Temperature` | `Annealing temperature in °C for the target alloy; leave unclear if no annealing was performed.` |
| `Main finding` | `In 1–3 factual sentences, summarize the primary conclusion and any stated limitation.` |
