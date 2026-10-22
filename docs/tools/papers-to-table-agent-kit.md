# Papers-To-Table Agent Kit

The **Agent Kit** turns a capable general-purpose agent such as Codex or Claude into an evidence-first paper-to-table assistant. It is standalone: you do not need to install the papers-to-table app, run LM Studio, or configure a local model.

Give the agent your PDFs, table, and field descriptions. It returns a filled CSV with source-linked evidence and can launch a browser workspace where you inspect each proposed value beside the relevant PDF passage before exporting reviewed results.

![Two agent skills, with the portable agent kit highlighted](../diagrams/refined_svg/04_agent_skills_agent_kit_refined.svg)

The portable skill includes its review interface; installing the full app is unnecessary.

## Why Use It

- **Start with the agent you already use.** The skill works through the agent's own document-reading and reasoning capabilities.
- **Get a table, not a chat summary.** Results follow your rows and fields and are delivered as a reusable CSV.
- **Keep every value inspectable.** Proposals carry page-level evidence and a concise extraction rationale.
- **Review visually when it matters.** The optional browser interface keeps the proposed field, value, evidence, and source PDF together.
- **Stay portable.** The output package can travel with the project and does not depend on a running papers-to-table backend.
- **Preserve existing work.** Existing values are kept, and the agent asks you to resolve conflicting source tables before proceeding.

It is especially useful for one-off literature tables, benchmark datasets, collaborative evidence gathering, and projects where a strong hosted agent is available but the local app is not installed.

## What Your Agent Will Do

1. Read your table and field descriptions, clarifying ambiguous requirements.
2. Match PDFs to table rows and flag uncertain matches.
3. Fill missing values and record supporting passages, page references and explanations.
4. Check the results and deliver a CSV labeled as agent-extracted.
5. If requested, open browser review and export a separate CSV of accepted results.

Existing values are preserved by default. If you ask the agent to check them, it proposes corrections for review rather than silently replacing them. It also checks with you before changing what a field means, such as its units or allowed categories.

Browser review requires supporting evidence. You can request CSV-only output, but that omits the evidence package needed for review. Automatic acceptance requires your authorization, and automatically accepted values are not human-reviewed.

You do not need to prepare internal JSON files or run the helper scripts yourself.

## Browser Review

Review supports proposal-scoped drafts, typed editors, search, PDF fit/focus controls and **Undo last action**, including bulk actions. Export opens a before/after preview. Offline review still downloads decisions for explicit application; served review writes the reviewed CSV. Undo preserves the audit history and cannot overwrite a newer review revision.


Compare each proposed value with its supporting passage and source PDF, then accept, edit or reject it. Export creates a separate reviewed CSV; the original table remains unchanged.

Use Ctrl/Command-click or Shift-click to select several proposals, or drag across table cells. Bulk actions skip already reviewed cells unless you explicitly choose to replace their decisions.

![Agent Kit browser review workspace](../screenshots/agent-kit-review-workspace.png)

## Installation

Tell your agent:

```text
Install the papers-to-table Agent Kit from https://github.com/jjfroehlich/papers-to-table/tree/main/skills/papers-to-table-agent-kit/
```

Alternatively, copy the complete `skills/papers-to-table-agent-kit/` directory into your agent system's skill directory. Keep its `assets/`, `references/`, `scripts/`, and `templates/` directories together.

Then ask naturally, for example:

```text
Use the papers-to-table Agent Kit to fill this literature table from these PDFs. Preserve evidence for every proposed value.
```

## When To Choose The Local App Instead

Choose the [Local App skill](papers-to-table-local-app.md) when you want the agent to operate an installed papers-to-table pipeline, keep model inference local through LM Studio, process repeatable batches with one configuration, or produce the main app's full diagnostic run bundle.

## Trust Boundary

The kit makes extraction auditable; it does not make every extracted value correct or prove that a paper's claim is scientifically sound. Review important results, especially inferred values and fields without direct quotations. A reviewed CSV contains accepted decisions; an agent-extracted CSV does not imply human validation.

## Benchmark Note

Codex with GPT-5.5 xhigh produced similar content-correctness score distributions with its default workflow and with the Agent Kit. So the enforced structured workflow of the skill does not seem to reduce extraction quality compared to the native agent.

![Codex benchmark score distributions with and without the Agent Kit](../plots/20260615_004637_compare_models_plots_v2/20260615_004637_compare_models_plots_v2_agent_kit.jpg)

*Three replicates across 15 papers and 31 target columns in optimizer run `20260615_004637_compare_models`; see [Benchmark Datasets](benchmark-datasets.md) for interpretation limits.*

## Help with review and exports

Use the complete review URL supplied by the agent. For older runs or save conflicts, see [Troubleshooting](../getting-started/troubleshooting.md#review-and-export-problems). For offline review and spreadsheet companion files, see [Outputs and Artifacts](../main-app/outputs-and-artifacts.md#agent-kit-exports-and-offline-review).
