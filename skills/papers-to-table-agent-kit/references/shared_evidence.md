# Shared Evidence

Read this reference when a source passage supports several columns or validation flags reused evidence. The [root skill](../SKILL.md#evidence-requirements) owns source-grounding and completion requirements.

## Auditable Shared Evidence

A shared passage must directly support every affected value. For every proposal in a flagged group, add `evidence_reuse` with exactly these four fields:

```json
{
  "column_name": "Organism",
  "proposed_value": "mouse",
  "rationale": "Methods identifies mouse hepatocytes as the assayed cells, supporting mouse for Organism.",
  "source_excerpt": "mouse hepatocytes"
}
```

The first three fields must exactly match that proposal's current `column_name`, `proposed_value` (including JSON type), and proposal-level `rationale`. The excerpt must be a nonempty verbatim substring of a page-specific `quote_text`, `table_text`, `caption_text`, or `evidence_text` in its evidence. Each grouped proposal needs a distinct, non-generic rationale explaining its own value and any normalization. Inspect the source to ensure the excerpt actually supports the field; an arbitrary substring is not justification. This narrow lane covers shared textual support, not blanket approval of paper-level evidence bundles or unsupported inference.

Both authoring and generated validation check these records. Invalid/stale records are errors; missing records or repeated/generic rationales leave reuse unresolved and handoff-blocking. The builder preserves the record in normalized proposals for audit. These checks establish record consistency, not scientific correctness. Accurate quotations must never be changed to evade reuse detection.
