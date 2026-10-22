# Outputs And Artifacts

The main-app writes bundles under `app/runs/{run_id}/` by default, unless `output_dir` is overridden.

## Main Directories and Files

- `run.json`: current run status and high-level provenance.
- `config.snapshot.json`: config that was used for the run.
- `inputs/`
- `style_profiles/`
- `parsed/`
- `matching/`
- `retrieval/`
- `retrieval/_indexes/`: generated prepared retrieval indexes keyed by PDF, retrieval mode, caption/table policy, and typed scoring context.
- `proposals/`
- `proposals/proposals.jsonl`: persisted proposals.
- `evidence/`
- `review/`
- `review/decisions.jsonl`: append-only review decisions.
- `summaries/`
- `summaries/run_summary.json`: run-level status and warning summary.
- `summaries/reviewer_summary.json`: review queue and decision summary. Records whether automation review was applied and how many proposals were auto-accepted.
- `diagnostics/`
- `exports/`
- `exports/workbook_*.xlsx`: exported workbook copy.
- `exports/audit_log_*.json`: export audit log.
- `exports/diagnostics_*.json`: export diagnostics.

## Proposal Records

Each proposal record keeps one target-cell outcome using canonical fields from `specs/contracts.md`: `proposal_status`, `evidence_status`, derived/validated `review_bucket`, and `reason_codes`. Records also keep evidence ids and optional diagnostics used by eval, optimizer, and review tooling:

- `candidate_answers`: generic candidates considered before the final value was selected. Sources are `first_pass_text`, `rescued_text`, `evidence_recovery`, and `figure_review`.
- `selection_diagnostics`: selector outcome, selected/rejected candidate ids, rationale, and whether additional evidence was requested.
- `figure_planner_diagnostics`: whether the text-only figure planner ran, skipped vision, selected figures, requested crops or full-page images, or fell back to heuristic shortlisting.
- `figure_review_diagnostics`: figure-review trigger, planner/attempt state, success, failure, suppression, image-source, fallback, retry, repair, dropped/no-hit reasons, accepted-hit count, and useful-evidence details.

## Run Stats

Run summaries and diagnostics include counters that roll up capability use:

- text and vision model call counts.
- prepared retrieval index source counts (`built`, `disk`, `memory`) and retrieval build/load overhead.
- figure planner attempts, successes, skips, and heuristic fallbacks.
- figure review triggered, attempted, succeeded, failed, suppressed, and actual vision-call counts.
- figure-derived evidence counts, accepted-hit counts, dropped/no-hit reasons, and `figure_review_succeeded_without_hit_count`, which counts successful vision calls that did not produce usable figure evidence.
- candidate-selection attempts and value changes.
- recall-rescue and whole-document eligibility, use, and skip reasons.

## Review Records

Decision logs retain the full history. Each new action has an `action_id`; undo appends compensating records with `undo_of`, including `reopened` for cells returned to pending. Existing exports remain unchanged after further review. Selective reruns record their parent digest, selected cells, frozen PDF mappings and inherited accepted decisions in `lineage.json`.


- Only explicitly accepted proposals become export candidates.
- Decision sources are recorded: `human_individual`, `human_bulk_accept`, and `automation_accept_all`.
- Headless auto-accept also adds a reviewer note stating that `--accept-all` was used.

## Spreadsheet files

Keep each spreadsheet with its `.raw.json` companion. The spreadsheet is formatted for safe opening in spreadsheet software; the companion preserves the original typed values for lossless processing and evaluation.

Formula-like CSV text is prefixed with an apostrophe, and XLSX text is stored as text rather than executable formulas. Unsupported characters or Excel cell-length limits can change the displayed value; the original remains in the companion. Source workbook formulas may remain in input copies, while reviewed exports use cached values and report unsupported formula features.

Exports use separate numbered files rather than silently overwriting previous results. If a spreadsheet/companion pair is missing or changed, regenerate it from the run data; see [Troubleshooting](../getting-started/troubleshooting.md#incomplete-or-changed-spreadsheet-export).

## Agent Kit exports and offline review

Agent Kit outputs default to `RUN/exports/`. Its build/export commands accept `--output-dir` to select another directory. The unreviewed filled CSV and reviewed CSV remain separate. Browser export offers explicit confirmation before replacing an existing result; the command-line equivalent is `apply_review_decisions.py --replace SHA256`, using the current hash of the default reviewed CSV.

To prepare an offline review package from the repository:

```bash
python skills/papers-to-table-agent-kit/scripts/build_review_package.py --run RUN --with-review
```

Open the generated standalone HTML, which includes its PDFs. Use **Finish review** to download decisions, then apply them to the unchanged run:

```bash
python skills/papers-to-table-agent-kit/scripts/apply_review_decisions.py --run RUN --decisions downloaded_decisions.json
```

Offline review does not save directly to the local app. Decisions must match the run they were reviewed against. Generate review HTML with the installed kit rather than opening executable review files from an unknown source.
