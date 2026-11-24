# Decisions

This file records compact durable decisions. It is not a historical ledger; superseded rationale lives in Git history.

## D001 Local-first default identity

Decision: papers-to-table remains local-first by default.

Rationale: The product handles scientific PDFs, local spreadsheets, and local review artifacts where reproducibility, privacy, and offline use matter.

Implications: Optional cloud providers may exist later, but provider locality and readiness truth must remain explicit in UI, configs, specs, tests, and artifacts.

## D002 Browser-first human review

Decision: The browser UI is the primary human operator surface.

Rationale: The core product promise is reviewed spreadsheet updates with evidence inspection, not autonomous terminal extraction.

Implications: Headless mode is additive for agents and batch runs. It must not erase review gating, evidence inspection, or explicit export semantics.

## D003 JSON config as advanced-control surface

Decision: The JSON config file is the authoritative advanced-control surface.

Rationale: Provider, parser, retrieval, prompt, diagnostics, and figure-review settings must be reproducible and diffable.

Implications: The UI may provide path pickers and narrow overrides, but broad configuration remains file-owned.

## D004 Run bundles as cross-tool contract

Decision: Run bundles are the stable integration contract between main app, eval, optimizer, review, and audit tooling.

Rationale: Persisted artifacts keep tool boundaries clear and make runs inspectable without hidden in-process coupling.

Implications: Eval reads files rather than importing main-app runtime code; optimizer launches tools and consumes artifacts rather than reimplementing extraction or scoring.

## D005 Source workbook is never mutated in place

Decision: Export writes a new workbook and audit artifacts.

Rationale: Review decisions should be auditable and reversible until explicit export, and source data must remain intact.

Implications: Only accepted decisions are exported. Rejected, unreviewed, diagnostic, and confirmed-no-data outcomes are not written as accepted values.

## D006 Eval and optimizer are companions

Decision: Eval and optimizer support the main app; they are not separate end-user products.

Rationale: Keeping extraction, scoring, and orchestration separate prevents benchmark workflows from redefining the product.

Implications: Eval owns scoring. Optimizer owns study orchestration and reports. Main app owns extraction, review, and export.

## D007 LM Studio token and label

Decision: The canonical local live provider config token is `lm_studio`; the operator-visible label is `LM Studio`.

Rationale: Provider naming drift caused readiness and docs ambiguity.

Implications: Unknown or obsolete provider identifiers fail early. UI, runtime, config examples, tests, docs, and specs must use the same naming.

## D008 Current skill directory name

Decision: Agent skills live under `skills/`.

Rationale: The actual repo directories are `skills/papers-to-table-agent-kit/` and `skills/papers-to-table-local-app/`.

Implications: New docs and specs must use `skills/` and must not introduce an alternate active skill-root path.

## D009 Current benchmark dataset organization

Decision: Active benchmark datasets live directly under `benchmark_datasets/`; external/gold comparison results live under `benchmark_datasets/data/`.

Rationale: The app, eval, optimizer, tests, and docs need one visible repository-root corpus.

Implications: Current active datasets are the 9 canonical datasets split into disjoint `DEV` (`covid19_ct_cohorts`, `multi_experiment_claims`, `materials_mechanical_alloys`, `genome_editing_tools`, `massively_parallel_reporter_assays`) and `HOLDOUT` (`road_ecology_crossings`, `electrochemical_energy_storage`, `spatial_transcriptomics`, `single_cell_transcriptomics`) suites; `bench_smoke` is fixture-only.

## D010 Historical specs live in Git history

Decision: The former `specs/archive/` directory (pre-consolidation compatibility references, verbatim pre-monorepo specs, and old task ledgers) was retired; Git history is the sole historical record.

Rationale: Keeping thousands of lines of non-normative archived specs in the working tree polluted searches and risked confusing contributors and coding agents about current authority.

Implications: Active current behavior must be fully specified by the canonical spec set in `specs/`. Do not recreate `specs/archive/`.

## D011 Canonical artifact tags

Decision: Current main-app run bundles use `main_run_bundle` and evidence records use `main_evidence` as canonical artifact schema tags.

Rationale: The previous `.v2` suffix implied a compatibility ladder the repo does not intend to maintain for the canonical local app.

Implications: Active producers must write the canonical tags. Active consumers, eval loaders, and contract verification must reject missing, legacy `.v2`, and unknown tags clearly.

## D012 Portable agent-kit authoring boundary

Decision: External agents using `skills/papers-to-table-agent-kit/` author `RUN_DIR/extraction/review_input.json`, which references PDFs and optional source-table/schema inputs by path. The default handoff is a root filled CSV plus extraction provenance; browser review is built only after user opt-in.

Rationale: The kit's value is a rich human review handoff for agent-extracted values, not a second extraction app or a requirement that agents construct internal run artifacts correctly.

Implications: Kit scripts derive normalized proposals/evidence, validation summaries, and the unreviewed root filled CSV. The handoff checker gates ordinary evidence-backed extraction completion; explicit minimal-output requests follow the scoped exception in `contracts.md`. The agent asks the exact browser-review question only while undecided, proceeds on existing review authorization, and does not re-ask after declined or completed review. Unresolved blockers remain reportable without a success claim. Optional review scripts derive `human_review/`, decisions, audit logs, and a root reviewed CSV containing accepted values only. Main-app-compatible artifacts remain optional generated outputs, never required authored inputs.

Addendum: The v1 authoring object may set `extraction_mode` to `fill_and_verify`; otherwise it defaults to `fill_blanks`. Verification proposals preserve their existing value in the unreviewed filled CSV and require acceptance before changing the reviewed CSV. Existing values are preserved data rather than extraction evidence or semantic exemplars. Portable scaffolding now requires explicit one-to-one PDF mappings by default, allows table-only rows, exposes an opt-in verified positional fallback, reports target occupancy, and normalizes JSON-array or pipe-delimited categorical values. These safeguards, derivation metadata, and schema-driven numeric/categorical validation are additive and do not create a new contract version.

Addendum: Baseline authority is resolved before extraction rather than inferred from `table_template.csv` or directory naming. Compatible companion CSV/XLSX values trigger a fail-closed choice, explicit authoritative sources are merged into a hashed run-local baseline, and authored row values must preserve all populated source targets for review visibility. This provenance is additive to `papers_to_table.review_input.v1`.

## D013 Run discovery is independent from run output

Decision: The browser selects one persisted runs directory for discovering existing bundles, while the Create Run output directory remains an independent per-run destination.

Rationale: Large user-owned run artifacts should remain reviewable in project-specific locations without copying them into the application repository or coupling browsing context to future extraction output.

Implications: The default discovery root remains `app/runs/`; external roots are selected explicitly and validated. Directory-scoped listing and live events must not mix roots. Run-specific review and export requests use each bundle's recorded `output_dir`.

## D014 Explicit bulk review selection is guarded and portable

Decision: The main app and portable Agent Kit use the same Ctrl/Command toggle and Shift range/rectangle selection model. Accept, Reject, and Confirm no data require confirmation, affect pending proposals by default, and replace prior decisions only through an explicit reviewer control.

Rationale: Large review sets need efficient, auditable batching without silently changing hidden or already-reviewed cells.

Implications: Only proposal-backed visible cells participate. New records use `human_bulk_selection`; accepted-with-edit remains an individual action. Main-app history remains append-only, while portable writeback keeps the latest decision per proposal as before.

## D015 One canonical unversioned app; Git tags for releases

Decision: The repository maintains one canonical standalone application without internal versioned policy gates (such as `scoring_policy_version = "two-distinct-judges-v2"`) or legacy backward-compatibility shims. Release versioning is tracked via Git tags rather than versioned runtime branches.

Rationale: Internal policy version strings and compatibility ladders add friction and stale-gate failures without improving scientific reproducibility for a local-first standalone app.

Implications: Eval consensus, optimizer acceptance gates, and schema contracts evolve directly as the single canonical behavior. When 1 judge is configured it resolves decisively for fast local dev loops; when 2+ judges are configured, distinct model identities and unanimous agreement are enforced for final/holdout panels.

## D015 Local sessions and data-only portable runs

Decision: Serve installed code, authorize privileged local requests with launch-scoped bearer tokens, snapshot approved run inputs, and preserve standalone review through a network-isolated offline build. Copy external inputs only with operator approval and create numbered CSV exports by default.

Rationale: Imported artifacts must not inherit executable-code or unrestricted filesystem authority. This supersedes D012's root-output and unrestricted path conventions while retaining evidence semantics and optional human review.
