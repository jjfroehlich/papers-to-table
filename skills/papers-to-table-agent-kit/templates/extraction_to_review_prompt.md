# Research Document Extraction Prompt

Use the complete local `skills/papers-to-table-agent-kit/` skill.
Read its [SKILL.md](../SKILL.md) before starting and follow that authoritative contract, including its input-authority checks, evidence-reuse resolution, minimal-output exception, and completion/review states. Do not infer an open review decision when review was already requested, declined, or completed.

Task inputs:

- Input folder: `<INPUT_FOLDER>`
- Output folder: `<OUTPUT_DIR>`
- Run folder for evidence-backed extraction: `<OUTPUT_DIR>/runs/<RUN_ID>`
- Requested output/scope: `<USER_REQUEST>`
- Existing review decision: `<UNDECIDED_REQUESTED_DECLINED_OR_COMPLETED>`

Preserve the user's supplied schema semantics and existing table values according to the skill's extraction mode. Use [extraction_workflow.md](../references/extraction_workflow.md) for scaffold, authoring, and build mechanics and [review_export_normalization.md](../references/review_export_normalization.md) for generated artifacts and authorized review/export. Read [shared_evidence.md](../references/shared_evidence.md) only when evidence reuse needs resolution. Follow the root authorization rule for automatic acceptance, including applicable standing authorization. Report success only when the applicable Completion Gate is satisfied; report unresolved blockers truthfully.
