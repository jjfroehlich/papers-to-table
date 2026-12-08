# AGENTS.md

## Purpose

Repository operating manual for papers-to-table.

The main product is a local-first paper-to-table review app that ingests PDFs plus a structured spreadsheet, generates evidence-backed cell proposals, supports human review in a browser UI, and exports audited XLSX updates.

## Must-follow rules

- Keep the browser UI as the primary operator surface for launch, status, review, and export.
- Keep the JSON config file as the authoritative advanced-control surface.
- Preserve the repo's local-first identity even when optional cloud providers exist.
- Keep provider naming, readiness behavior, and degraded-mode truth aligned across runtime, tests, docs, specs, and UI labels.
- Unknown or obsolete provider identifiers must fail early and clearly.
- Silent fallback to demo, stub, disabled, or misleadingly "successful" behavior is not acceptable.
- Update docs, specs, tests, and screenshots in the same pass when repo truth changes.
- Resolve disagreements across code, specs, docs, tests, config examples, screenshots, and run artifacts that are caused by or necessary to the requested change. Report unrelated drift separately.
- Keep specs and docs focused on current behavior; rely on Git history for superseded specs and old ledgers.

## Spec-driven development invariant

The specs are canonical implementation truth, not after-the-fact notes.

For any substantial change of: behavior, architecture, workflow, config, artifact, provider, UI, eval, optimizer, or CLI:

- update `specs/spec.md` plus the owning supporting spec in the same pass, or explicitly state why no spec update was needed
- keep specs detailed enough that a capable coding assistant could rebuild a similar app from the specs alone
- do not let implementation behavior exist only in code, tests, README, run artifacts, screenshots, or chat history
- do not add temporary notes to normative specs; promote durable truth into the correct owning spec section
- resolve code/spec disagreements caused by or necessary to the requested change before calling it done; report unrelated drift separately

## Rebuild standard

Every current spec file should be written as rebuild-grade implementation guidance.

A reader should be able to understand:

- what the subsystem does
- its inputs and outputs
- its contracts and artifacts
- failure modes and diagnostics
- operator-visible behavior
- relevant config fields
- testing expectations

Do not accept vague descriptions like "handles extraction" when the real behavior has structured phases, artifacts, or contracts.

## Rule priority

If instructions conflict, use this order while honoring the most specific applicable `AGENTS.md`:

1. Safety and data integrity.
2. Correctness and truthful behavior.
3. Specs as source of truth.
4. Tests and verification.
5. Minimal, maintainable changes.
6. Consistency with repo conventions.
7. Performance and polish.

For conflicts caused by or necessary to the requested change, identify the owning current spec, update code/docs/tests to match it, or update the owning spec first if the intended behavior has changed. Report unrelated drift separately.

## Evidence-first workflow

1. Read the owning spec and affected code for the requested change. Consult `specs/spec.md` for cross-component behavior and `specs/README.md` when ownership is unclear. Use `README.md` when install, startup, or operator entrypoints are affected.
2. Prefer the existing wrapper scripts in `scripts/` for install, run, test, and verification flows.
3. Trace the current code path before editing; do not rely on filenames or older docs alone.
4. Inspect relevant tests, fixtures, config examples, and run artifacts before changing behavior or declaring artifacts stale.
5. Distinguish a current-code bug from a stale artifact, stale screenshot, or stale doc mismatch.
6. Implement the smallest coherent slice a normal operator can actually use.
7. Verify behavior, not only structure.
8. Leave the repository more truthful than you found it.

Do not fabricate paths, config keys, commands, test results, model behavior, or run outcomes.

### Continue independently on large task bundles

When a task bundle is large but coherent:

- keep going independently through the full bundle
- solve adjacent issues revealed by the work when they are required for a coherent result
- complete the requested migration or bundle rather than stopping after its first batch; report unrelated unfinished work separately
- only stop for a true blocker, contradiction, missing secret, or safety issue
- prefer documenting the decision you made and continuing over asking for clarification on normal ambiguity

## Wrapper-script workflow

Use these as the default happy path unless the task specifically needs lower-level commands:

- install/update managed runtimes and all app dependencies: `python scripts/papers_to_table.py install` / `update`
- inspect setup: `python scripts/papers_to_table.py doctor`
- start browser review mode (backend + frontend): `python scripts/papers_to_table.py review`
- start individual dev servers or build frontend:
  - backend dev server: `python scripts/papers_to_table.py dev backend`
  - frontend dev server: `python scripts/papers_to_table.py dev frontend`
  - frontend production build: `python scripts/papers_to_table.py dev build-frontend`
- run test suites:
  - backend tests: `python scripts/papers_to_table.py test backend`
  - frontend tests: `python scripts/papers_to_table.py test frontend`
  - eval tests: `python scripts/papers_to_table.py test eval`
  - optimizer tests: `python scripts/papers_to_table.py test optimizer`
  - agent-kit tests: `python scripts/papers_to_table.py test agent-kit`
  - all test suites: `python scripts/papers_to_table.py test all`
- run development tools: `python scripts/papers_to_table.py exec python|node|npm ...`

## Definition of done

Match completion to the requested change:

- For end-to-end product work, complete a slice a normal local operator can use from install and startup through run launch, run-state visibility, review, and export.
- For a localized fix, verify the affected behavior and relevant failure path, update the owning contract and affected documentation when their truth changes, and run the narrowest meaningful checks. Include adjacent integration only where needed to establish correctness.
- For instruction or documentation changes, verify the affected rules, links, examples, and consistency; run `python scripts/check_specs.py` for spec/doc-governance changes. No full app launch, provider run, or screenshot refresh is required unless their behavior or documented appearance changed.

For end-to-end product work, do not treat any of the following as done:

- a backend-complete but operator-confusing slice
- a browser shell with vague or misleading empty/loading/failure states
- provider scaffolding that never proves the documented LM Studio path works
- a nominally completed run that cannot produce reviewer-usable proposals on the canonical fixture path
- a UI change that leaves screenshots and operator docs stale

For the affected workflow, the operator must understand what to do next without reading source code, and its docs, UI, runtime behavior, tests, and screenshots must agree. Resolve inconsistencies caused by or necessary to the change; report unrelated drift without expanding the task.

### Completion checklist

Apply each item to the affected scope; do not use the checklist to expand a localized task into a product-wide audit.

- Behavior was changed or deliberately reviewed against the owning specs.
- `specs/spec.md` and the owning supporting spec were updated, or the final response states why no spec update was needed.
- README/manual docs were updated if operator or developer workflow changed.
- Config files, examples, fixtures, screenshots, and run-artifact expectations were updated if relevant.
- Relevant tests were added or updated when needed to verify changed executable behavior; instruction-only edits use focused validation.
- The narrowest relevant verification command was run, or the final response states the exact gap.
- Stale paths, commands, provider names, and obsolete behavior claims were removed where caused by or necessary to the change; unrelated drift was reported.
- No secrets, machine-local absolute paths, or local-only assumptions were introduced.

## Verification expectations

- Verify behavior; do not stop at structural correctness.
- Use focused checks for localized changes and integration/end-to-end validation when the affected behavior crosses those boundaries.
- For UI-affecting work, browser-level verification or equivalent e2e coverage is part of done.
- Preflight and readiness checks are required when the change affects startup, providers, run launch, or the documented live extraction path.
- Provider-affecting work must verify parity across runtime validation, config examples, docs, tests, and UI summaries.
- Spec/doc-governance changes should run `python scripts/check_specs.py`.
- A new or changed documented live extraction path is not done unless it either:
  - produces at least one non-empty proposal with reviewer-usable evidence on the canonical checked-in fixture path, or
  - fails early with a clear readiness error explaining why proposal generation cannot proceed.

## Documentation and spec rules

- Current source of truth: `specs/README.md` for the spec-system guide, `specs/spec.md` for integrated current product/system truth, `specs/architecture.md` for layout/integration boundaries, `specs/contracts.md` for human-readable shared contracts, `specs/ui-review-workflow.md` for browser review workflow, `specs/eval-and-optimizer.md` for companion-tool behavior, `specs/decisions.md` for durable decisions, `specs/improvement-ideas.md` for active improvement ideas, `specs/experiment-results.md` for tested improvement evidence and decisions, `specs/improvement-loop-agent-prompt.md` for the reusable experiment-loop prompt, `specs/plan.md` for current direction, `specs/tasks.md` for living status/backlog, `specs/contracts/schemas/*.json` for machine-readable contracts, and this file for repo-level operating rules.
- Use the Evidence-first workflow to route spec reading. Consult `specs/decisions.md` for relevant durable choices, the improvement/results ledgers for experiment work, and `specs/plan.md`/`specs/tasks.md` when direction or status matters.
- Do not maintain a `specs/archive/` directory; Git history preserves superseded specs, rationale, and old ledgers.
- When working inside `specs/`, follow `specs/AGENTS.md` for the spec-specific workflow.
- When working inside `docs/`, follow `docs/AGENTS.md` for human-facing manual rules and style.
- `README.md` is the short repo entry point. `docs/` is the human-facing MkDocs manual for users and operators (keep rebuild-grade implementation internals and experiment ledgers in `specs/`). `specs/` is canonical implementation truth.
- Update only the docs whose truth changed, but do it in the same pass as the behavior change.
- When adding, removing, or renaming manual pages, update `tools/docs/mkdocs.yml` navigation in the same pass.
- Remove stale links when moving docs pages.
- Keep docs/test tooling optional or dev-scoped when possible; do not make manual-building dependencies part of the runtime path unless the app requires them.
- Remove stale text rather than letting old and new descriptions coexist.
- Preserve the existing canonical section structure when editing `README.md`, `AGENTS.md`, and files under `specs/`.
- Prefer editing the correct existing section over appending ad hoc notes.
- If `skills/` procedures change, update the corresponding manual page under `/docs/tools/` and keep skill references aligned with current CLI/config/artifact truth.
- Do not solve drift by copying the same truth into multiple files. Promote durable truth into the owning canonical spec, replace stale references, and delete obsolete duplicates.
- Do not add active normative spec files without updating `specs/README.md`, `specs/AGENTS.md`, root `AGENTS.md`, relevant docs, and drift checks in the same pass.
- `specs/tasks.md` is a living current tracker, not a historical ledger; drop completed items once no longer needed (Git history preserves older status).
- `specs/plan.md` is current direction only, not a completed phase-plan archive.
- `specs/improvement-ideas.md` and `specs/experiment-results.md` are active supporting ledgers for experiments; durable behavior from them still must be promoted into the owning specs.

## Dependency policy

- Keep runtime dependencies minimal and local-first.
- Before adding a dependency, check whether an existing dependency or standard-library solution is enough.
- Prefer optional/dev dependencies for docs, tests, diagnostics, and one-off tooling.
- Document why every new dependency exists in the relevant install docs, requirements/package file, and owning spec when behavior depends on it.
- Update lockfiles/configs consistently when dependency metadata changes.
- Validate the narrowest relevant install/build/test path affected by dependency changes.

## Git and change safety

- Do not commit, push, rebase, reset, clean, force-update branches, or rewrite history unless explicitly asked.
- Do not run destructive commands or delete/rename unexpected generated, historical, or user-owned files without explicit permission.
- Treat unrecognized worktree changes as possibly belonging to another user or agent; work around them and keep edits scoped.
- Prefer editing the owning file over adding duplicate new files.
- Do not hide behavior changes in formatting churn or unrelated cleanup.

## Repo map

- `README.md`: repo landing page and happy-path operator/developer entrypoint
- `docs/main-app/`: main app operator and artifact docs
- `docs/screenshots/`: browser screenshots referenced by docs
- `specs/`: canonical normative/supportive spec system
- `skills/`: agent operating procedures and portable skill workflows
- `benchmark_datasets/`: canonical checked-in benchmark and fixture corpus
- `app/tests/`: backend, frontend-adjacent, and e2e test fixtures/helpers
- `app/backend/src/backend/app/`: FastAPI app, pipeline logic, and runtime services
- `app/frontend/`: React review UI
- `tools/eval/`: evaluator tool
- `tools/optimizer/`: optimizer tool

## Platform and conventions

- Primary environment is Windows.
- Preferred shell is Git Bash on Windows; use bash-friendly commands in docs and scripts.
- Do not use PowerShell in repo docs unless there is a separate audience that truly needs it.
- Prefer relative paths in docs. If absolute paths are required, document both `/d/...` and `D:\...` forms.
- Canonical checked-in benchmark/fixture root: `benchmark_datasets/`.

## Final rule

Leave the affected scope more truthful than you found it:

- code aligned with behavior
- tests aligned with code
- docs aligned with reality
- stale remnants removed where caused by or necessary to the requested change; unrelated drift reported separately
