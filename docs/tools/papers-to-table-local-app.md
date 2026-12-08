# Papers-to-table Local App skill

The **Local App** skill lets an AI agent drive your installed papers-to-table pipeline through local LM Studio. Your PDFs stay on your machine, with repeatable batch configs and full run diagnostics.

![Two agent skills, with the local app skill highlighted](../diagrams/refined_svg/04_agent_skills_local_app_refined.svg)

## Installation

First complete [Install and quickstart](../getting-started/installation.md) and [LM Studio setup](../getting-started/model-choice.md#lm-studio-setup). Then ask your agent:

```text
Install the papers-to-table Local App skill from https://github.com/jjfroehlich/papers-to-table/tree/main/skills/papers-to-table-local-app/
```

Or copy `skills/papers-to-table-local-app/` (including `references/`) into your agent's skills directory.

## How it works

1. Verifies your app installation, input files, schema, and LM Studio model readiness (see [LM Studio and models](../getting-started/model-choice.md)).
2. Clarifies ambiguous column descriptions or multi-row scoping columns before launching.
3. Runs extraction through the headless pipeline and checks proposals, quote grounding, and warnings.
4. Opens [Browser review](../main-app/browser-review.md) for human sign-off (or runs `--accept-all --export` only when you explicitly request unattended export; see [Headless mode](../main-app/headless.md)).

Readiness failures stop the run early rather than falling back silently, and your source tables, schemas, and configs are never modified in place. If you do not have LM Studio or the local app installed, use the standalone [Agent Kit](papers-to-table-agent-kit.md) instead (for review or migration issues, see [Troubleshooting](../getting-started/troubleshooting.md#review-and-export-problems)).
