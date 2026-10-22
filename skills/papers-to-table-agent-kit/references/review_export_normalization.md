# Review/Export Normalization

Review actions carry action identifiers. Undo appends compensating records; `reopened` means pending and must never authorize export. Preserve full decision history on import and apply only the latest content-bound effective accepted decisions. Export preview is revision-bound; a conflict requires refreshing it. Offline review previews before decision download and does not claim that a reviewed CSV has been written.

## Boundary

For workflow authority, output exceptions, evidence reuse, and completion states, read [SKILL.md](../SKILL.md). Ordinary evidence-backed extraction starts from `RUN_DIR/extraction/review_input.json`. The file references inputs by path and is the only agent-authored control file.

`build_review_package.py` owns normalization. It generates deterministic proposal, evidence, and cell identifiers when authored input omits them.

## Default Generated Artifacts

After a successful default build:

```text
OUTPUT_DIR/
  <requested_or_dataset>_filled.csv
  runs/
    RUN_ID/
      extraction/
        review_input.json
        proposals.jsonl
        evidence.jsonl
        validation_report.json
        extraction_summary.json
```

`<requested_or_dataset>_filled.csv` is generated from proposed values before review. It is a usable agent-extracted table, but it is not human-reviewed.

`extraction/proposals.jsonl` and `extraction/evidence.jsonl` are the durable generated streams used by optional review and decision application.

## Proposal Shape

Generated proposal records use a stable review/export shape:

```json
{
  "proposal_schema_version": "papers_to_table.agent_normalized_proposal.v1",
  "run_id": "agent_review_001",
  "proposal_id": "prop_...",
  "cell_id": "cell_...",
  "row_id": "row_1",
  "pdf_id": "paper_a",
  "column_name": "Finding",
  "proposed_value": "Example value",
  "rationale": "The Results sentence names Example value as the study finding, supporting Example value for Finding.",
  "proposal_status": "value_proposed",
  "evidence_status": "direct_strong",
  "review_bucket": "review",
  "evidence_ids": ["ev_..."],
  "created_at": "2026-06-01T00:00:00Z"
}
```

Optional `evidence_reuse` records are preserved unchanged from authoring in normalized proposals; see the [shared-evidence record](shared_evidence.md).

Supported review-facing decisions:

- `accepted`
- `accepted_with_edit`
- `rejected`
- `confirmed_no_data`

Supported decision sources:

- `human_individual`
- `human_bulk_accept`
- `human_bulk_selection`
- `automation_accept_all`

## Evidence Shape

Generated evidence records use the canonical evidence schema tag `main_evidence`:

```json
{
  "evidence_schema_version": "main_evidence",
  "evidence_id": "ev_...",
  "proposal_id": "prop_...",
  "pdf_id": "paper_a",
  "page_number": 3,
  "source_type": "direct_quote",
  "quote_text": "Exact supporting sentence from the PDF.",
  "evidence_status": "direct_strong",
  "review_bucket": "review"
}
```

Evidence source-type inference:

- `quote_text`, `table_text`, `evidence_text`, or `caption_text` infer direct evidence.
- `page_number` plus `reasoning` and/or `source_location` infers `inferred_reasoning`.
- Optional exact and approximate highlight regions are normalized when supplied.

## Optional Human Review Artifacts

Generated only when review is explicitly requested:

```text
RUN_DIR/
  human_review/
    index.html
    assets/
    review_package.json
    decisions.jsonl
```

Generated after decisions are applied:

```text
OUTPUT_DIR/
  runs/
    RUN_ID/
      exports/
        <requested_or_dataset>_reviewed.csv
      human_review/
        reviewer_summary.json
        audit_log_*.json
        diagnostics_*.json
```

CSV exports default to `RUN_DIR/exports/`. Operator `--output-dir` may select another directory; artifact `output_table_path` is ignored. Repeated exports allocate numbered names without overwriting.

Only accepted and accepted-with-edit values populate the reviewed CSV. Rejected, confirmed-no-data, and undecided values remain in human review and audit artifacts.

The source table is never modified in place. Approved PDFs, schemas and tables are copied into contained `inputs/` resources. An explicitly selected authoritative source may produce `extraction/authoritative_baseline.csv` with original paths and hashes recorded in `baseline_manifest.json`.

## Browser Interaction

The generated review UI keeps the shared main-app review interaction: Ctrl/Command-click toggles proposal cells, Shift-click selects a queue range or proposal-containing table rectangle, and primary-button dragging selects a rectangle in table mode. The guarded selection bar applies Accept, Reject, or No data to pending proposals after confirmation. After confirmation, focus stays local by moving to the nearest still-pending proposal in the active visible order, preferring the next item and then the previous item; grouped queues preserve source order among groups with the same pending/completed state instead of re-sorting by exact pending count. Replacing reviewed decisions requires its explicit checkbox and records `decision_source=human_bulk_selection`. Field-before-Value hierarchy, persistent Details and exception-oriented Diagnostics disclosures after Evidence, centered decisions, and spatial keyboard controls (`A`/left previous, `D`/right next, `W`/up accept, `S`/down reject, Ctrl/Command plus left/right for evidence, and `E` to edit) remain aligned. Shift is reserved for selection. Offline viewers download digest-bound decisions; served viewers use launch-authenticated local APIs.

## Optional Later Outputs

Optional generated outputs, not authored inputs:

```text
extraction/proposal_index.json
extraction/review_lookup.json
```

## Browser Setup And Export

Follow the [root Completion Gate](../SKILL.md#completion-gate) and its existing review decision before building or starting review. Apply the root authorization rule before automatic acceptance.

Reviewed tables use `RUN_DIR/exports/<name>_reviewed.csv`, then numbered filenames, unless the operator supplies `--output-dir`. Explicit replacement requires the exact destination's current SHA-256 hash.

The trusted builder embeds PDF bytes and the PDF worker in standalone HTML, supporting offline PDF rendering and decision downloads without network access. The installed local server ignores run-contained HTML and serves its own application assets with authenticated data endpoints. Never use a generic static server for imported run directories.

When browser review is authorized, do not stop after building files or showing a server command. Start the localhost review server, verify the review URL responds, and complete the handoff in one of these ways:

- Open the review URL in the user's browser when the environment provides a browser-opening or browser-control tool and any required approval has been granted.
- Always include the exact clickable URL in the chat, even if the browser was opened, so the user can reload or reopen it.

Report the exact URL printed by `launch_review_servers.py`; it should end in `/human_review/index.html`. Do not shorten it to `/review`, because relative JS/CSS assets are resolved from the browser URL.

If the user wants browser review, build and serve the optional review UI:

```bash
python skills/papers-to-table-agent-kit/scripts/launch_review_servers.py --run RUN_DIR --build --start-port 8761 --quiet --json
```

For multiple independent run directories, pass `--run` once per directory in one launcher call:

```bash
python skills/papers-to-table-agent-kit/scripts/launch_review_servers.py --run RUN_1 --run RUN_2 --run RUN_3 --build --start-port 8761 --quiet --json
```

`launch_review_servers.py` starts detached localhost servers, probes each `/human_review/index.html`, prints the verified `review_url` values, and exits. Prefer it over handwritten shell loops. Do not run `serve_review.py` in the foreground when the next user-visible step is giving review links, and do not improvise long-running PowerShell `Start-Process` loops; those can leave the agent turn waiting without returning URLs.

Apply downloaded or server-written decisions:

```bash
python skills/papers-to-table-agent-kit/scripts/apply_review_decisions.py --run RUN_DIR --decisions RUN_DIR/human_review/downloaded_decisions.json
python skills/papers-to-table-agent-kit/scripts/apply_review_decisions.py --run RUN_DIR --use-existing-decisions
```

Use `apply_review_decisions.py --run RUN_DIR --accept-all` only under the [root skill's automatic-acceptance authorization rule](../SKILL.md#human-review), including applicable standing authorization. Its filename does not make automatically accepted values human-reviewed.

`apply_review_decisions.py` writes `exports/<stem>_reviewed.csv` (or the next numbered name) and `human_review/` audit files.
