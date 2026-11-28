# Diagnostics reference

Inspect these indicators before claiming success:

- readiness/provider warnings in `run.json` and `summaries/run_summary.json` (including LM Studio context-length mismatches if `load_context_length` was below `16384`, or vision-model unavailability when `figure_review.enabled` is `true` with a text-only `text_model`)
- proposal coverage and unresolved / `no_data` cell rates
- evidence quality and anchor validity warnings
- matching issues (unmatched/ambiguous papers) and multi-row scoping warnings when multiple rows share a PDF (verify distinguishing scope columns prevented cross-row bleed)
- Windows path-length errors when `output_dir` or run IDs are overly long (shorten `output_dir` to e.g. `./runs`)
- auto-accept markers in decisions (`decision_source=automation_accept_all`)
