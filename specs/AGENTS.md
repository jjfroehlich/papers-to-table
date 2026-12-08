# AGENTS.md

## Scope

Applies to all files under `specs/`. Use this with the root `AGENTS.md`; this file is more specific for spec work.

## Canonical Spec Set

Active normative/spec-support files:

- `README.md`: spec-system index, reading routes, and add/remove/rename rules.
- `spec.md`: integrated product and system truth.
- `architecture.md`: repo layout, boundaries, and integration flow.
- `contracts.md`: human-readable shared contracts.
- `ui-review-workflow.md`: browser review, evidence, diagnostics, and export workflow.
- `eval-and-optimizer.md`: eval and optimizer behavior, benchmarks, suites, replicates, reports, and trust caveats.
- `decisions.md`: durable ADR-style decisions.
- `improvement-ideas.md`: active untested or unresolved improvement ideas.
- `experiment-results.md`: tested evidence and decision records for improvement ideas.
- `improvement-loop-agent-prompt.md`: reusable prompt template for isolated experiment loops.
- `plan.md`: current roadmap and direction only.
- `tasks.md`: living current backlog/status only.
- `contracts/schemas/*.json`: machine-readable artifact contracts.

Git history preserves superseded specs, old task ledgers, and historical rationale; do not recreate `specs/archive/`.

## Required Workflow

1. Read the spec that owns the requested change and the affected code or documentation.
2. Consult `spec.md` for cross-component behavior and `README.md` when ownership is unclear.
3. Read the relevant parts of `decisions.md` when a durable product or architecture choice is involved.
4. Read `improvement-ideas.md` and `experiment-results.md` when planning or interpreting experiments.
5. Read `plan.md` and `tasks.md` only when direction or status matters.

Substantial behavior, architecture, workflow, config, artifact, provider, UI, eval, optimizer, or CLI changes must update `spec.md` plus the focused owner in the same pass, or the final response must state why no spec update was needed.

## Drift Prevention

- Specs must be rebuild-grade: a capable coding agent should be able to rebuild a similar app from the active specs alone.
- Do not solve drift by copying the same truth into multiple files. Promote durable truth into the owning canonical file, replace stale references, and delete obsolete duplicates.
- Do not add a new active normative file unless the truth cannot fit cleanly into an existing owner.
- Any active spec add, remove, or rename must update `README.md`, this file, root `AGENTS.md`, relevant docs/tests, and drift checks in the same pass.
- `tasks.md` is not a historical ledger. Keep current work and recently verified milestones there and drop obsolete history (Git retains it).
- `plan.md` is current roadmap only. Do not preserve old completed phase plans there.
- `improvement-ideas.md` owns untested or still-open ideas. When an idea is benchmarked, rejected, superseded, or partly kept, move the evidence to `experiment-results.md` and update or remove the idea entry.
- `experiment-results.md` owns tested evidence and decisions. Run-table `Model` columns should contain only model ids.
- Improvement ledgers are active supporting files, but they do not own durable product behavior. Promote durable behavior changes into `spec.md` and the focused owner.

## Conflict Rule

Resolve disagreements caused by or necessary to the requested change: identify the owning active spec and either fix the implementation/docs/tests to match it or update the owning spec first if intended behavior changed. Report unrelated drift separately.

When a machine-readable schema conflicts with prose, resolve both in the same pass. Schemas own validation shape; prose owns human-readable contract intent.

## Documentation Sync

- README and MkDocs pages may summarize workflows, but they must not become the only source of implementation truth.
- Follow `docs/AGENTS.md` when updating user-facing manual pages: translate behavior changes into plain human language and keep internal run IDs, batch labels, and rebuild-grade internals in `specs/`.
- Update docs and screenshots when operator-visible behavior changes.
- Update `tools/docs/mkdocs.yml` when manual pages are added, removed, or renamed.
- Remove stale links instead of leaving old and new paths side by side.

## Completion Checklist

Apply this checklist to the affected scope. A localized spec or instruction edit requires focused consistency/link checks and the spec checker; a full installation, provider run, browser review, or export cycle is required only when needed to verify the changed behavior.

- Active specs remain rebuild-grade and agree with each other.
- `spec.md` and the focused owner were updated for durable behavior changes, or no spec update was needed.
- `plan.md` contains only current direction.
- `tasks.md` contains only current backlog/status and recently verified work.
- Improvement ideas/results are in the active support ledgers when experiment planning or evidence changed.
- JSON schemas remain in `contracts/schemas/` and are updated when validation shape changes.
- Stale paths, provider names, benchmark names, and moved spec links were removed from affected active files; unrelated drift was reported.
- Relevant checks were run, including `python scripts/check_specs.py` for spec/doc-governance changes.
