# Papers-To-Table Local App Skill

The **Local App** skill lets an AI agent operate your installed papers-to-table pipeline—combining repeatable local extraction, full diagnostics, and a local LLM provider (normally LM Studio).

Choose it when privacy, local inference, repeatable batch jobs, and full run bundles matter more than letting a hosted agent read the PDFs directly.

![Two agent skills, with the local app skill highlighted](../diagrams/refined_svg/04_agent_skills_local_app_refined.svg)

## Why Use It

- **Keep PDFs local:** inference stays on your machine through LM Studio.
- **Repeatable pipeline:** runs the exact same config, schema, matching, and extraction stages across batches and reruns.
- **Handles large jobs:** uses the app's headless workflow for long-running extractions that don't fit in an interactive chat.
- **Full diagnostics:** produces standard run bundles with matching records, evidence, warnings, decisions, and export logs.
- **Hands-off mechanics:** the agent checks readiness, runs extraction, inspects warnings, and reports results instead of just printing commands for you.

## Installation

First install the [papers-to-table app](../getting-started/installation.md) and set up [LM Studio](../getting-started/lm-studio.md). Then tell your agent:

```text
Install the papers-to-table Local App skill from https://github.com/jjfroehlich/papers-to-table/tree/main/skills/papers-to-table-local-app/
```

Or copy `skills/papers-to-table-local-app/` (including `references/`) into your agent's skills directory.

## What Your Agent Will Do

1. Check the app install, inputs, schema, and local model readiness (typically LM Studio with `load_context_length: 16384` and a VRAM-appropriate model: `qwen/qwen3.8-27b` `Q4_K_M` default for 24 GB VRAM, `google/gemma-4-26b-a4b` `Q4_K_M` fast 24 GB MoE, or `google/gemma-4-e4b` `Q4_K_M` for `<16 GB`, with a paired vision model when `text_model` is text-only).
2. Clarify ambiguous column definitions, verify row-scoping columns when multiple rows share one PDF, keep Windows `output_dir` paths concise, and flag setup blockers before running.
3. Run extraction and inspect proposals, evidence, and warnings.
4. Open browser review for you—or auto-export if you explicitly authorized `--accept-all`.
5. Report output paths and any unresolved issues.

Your original files and configs stay intact. In browser launches, **Check inputs** runs before **Start run**, and selective reruns create new linked runs from accepted values without overwriting the parent run.

## When to Use the Agent Kit Instead

Pick the standalone [Agent Kit](papers-to-table-agent-kit.md) when LM Studio or the local app isn't installed and you want Codex or Claude to extract directly into an evidence-backed CSV with optional browser review.

## Key Boundaries

- Requires an installed papers-to-table app and a reachable model provider (readiness failures block runs rather than silently degrading).
- Auto-accepted values are never human-reviewed.
- Evidence makes results verifiable, not guaranteed—check important outputs before relying on them.

## Help with review and exports

See [Browser Review](../main-app/browser-review.md) for reviewing and exporting, and [Troubleshooting](../getting-started/troubleshooting.md#review-and-export-problems) for save conflicts or legacy runs.
