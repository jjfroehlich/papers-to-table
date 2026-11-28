# Architecture

- Status: Canonical focused spec
- Owner: Architecture
- Depends on: `spec.md`, `contracts.md`
- Consumed by: contributors, coding agents, `app/`, `tools/eval/`, `tools/optimizer/`, `docs/`

## Purpose

This file owns the repository layout, runtime boundaries, and cross-tool integration flow. Product behavior belongs in `spec.md` and `ui-review-workflow.md`; file contracts belong in `contracts.md`.

## Repository Layout

- `README.md`: concise repository entry point and happy-path commands.
- `LICENSE` and `NOTICE`: Apache License 2.0 terms and project attribution for
  original software and documentation; third-party material retains its own
  terms.
- `.readthedocs.yaml`: hosted MkDocs build configuration for Read the Docs.
- `AGENTS.md`: repo-wide operating rules for coding agents.
- `app/backend/src/backend/app/`: FastAPI backend modularized across `api/`, `config/`, `provider/`, `extraction/`, `runner/`, plus parsing, matching, retrieval, review, and export services.
- `app/frontend/`: React browser UI for run setup, status, proposal review, diagnostics, and export.
- `benchmark_datasets/`: canonical 9-dataset benchmark corpus (`57` PDFs, `64` rows, `666` target cells across `7` scientific and engineering domains, split into disjoint `DEV` [`covid19_ct_cohorts`, `multi_experiment_claims`, `materials_mechanical_alloys`, `genome_editing_tools`, `massively_parallel_reporter_assays` — `393` cells] and `HOLDOUT` [`road_ecology_crossings`, `electrochemical_energy_storage`, `spatial_transcriptomics`, `single_cell_transcriptomics` — `273` cells] suites), each carrying `table_template.csv`, `table_gold.csv`, `schema.csv`, `eval_schema.json`, `SOURCES.md`, `audit_report.json`, `controls/`, and `pdfs/`; historical/external result tables live under `benchmark_datasets/data/`.
- `docs/`: MkDocs manual for operators, agents, and developers.
- `research/`: curation notes for future literature showcases and Benchmark v2 candidate datasets (`research/benchmark-candidates.md`).
- `skills/`: reusable external agent workflows. The current skill directories are `skills/papers-to-table-agent-kit/` and `skills/papers-to-table-local-app/`; there is no alternate active skill-root directory. `papers-to-table-agent-kit` is a portable extraction and optional-review handoff. Agents author `RUN_DIR/extraction/review_input.json` with path references to PDFs and optional table/schema inputs; scripts generate a filled CSV in `exports/`, extraction provenance, and, after opt-in, local review and accepted-only reviewed outputs without running the main app backend or extraction pipeline.
- `specs/`: canonical active spec set, active experiment ledgers, and machine-readable JSON schemas.
- `tools/eval/`: file-driven evaluator companion tool.
- `tools/optimizer/`: orchestration-only optimizer companion tool.
- `tools/docs/`: MkDocs configuration and pinned docs-only requirements used by
  both local and Read the Docs builds.
- `scripts/`: repository-level wrapper scripts and checks.

## Shared Security Implementation

`shared/security.py` owns filesystem identifiers, containment/link checks, local endpoint validation, literal spreadsheet serialization, resource defaults and atomic publication. Independently distributed tools carry generated `_security.py` copies. `scripts/sync_security.py --check` and packaging tests require byte identity; edit the canonical file and synchronize instead of editing copies.

The main API owns session capabilities in memory. Filesystem paths supplied by run metadata are provenance only. Root and resource approval, decision compare-and-swap and native opening are separate authorities. The agent-kit build/import/serve mutations share a per-run exclusive lock; privileged serving uses a private validated snapshot.

## Runtime Boundaries

The monorepo has three runtime surfaces:

- Main app: extraction, review, export, and run-bundle emission.
- Eval: scoring persisted run bundles or external filled tables against gold data.
- Optimizer: launching repeated main-app and eval runs, aggregating study results, and reporting recommendations.

Eval must not import main-app runtime code to score a run bundle. Optimizer must not reimplement extraction or scoring logic. Integration happens through persisted artifacts and command-line entrypoints.

## Main-App Architecture

Input checking reuses the authenticated approval/preflight routes. Preflight reports table-wide counts separately from unknown PDF-matched scope, previews ten table rows and schema definitions, and treats input/schema failures as blockers. It performs no extraction inference. Launch revalidates inputs, configuration and readiness. Upload generations prevent older asynchronous selections from replacing newer ones.

`POST /api/runs/{run_handle}/rerun` is a revision-guarded mutation accepting `proposal_ids` and optional `config_path`. `rerun.py` builds a new reviewed baseline from immutable parent resources and accepted decisions, validates pending/rejected selection and established row/PDF mappings, checks provider readiness, snapshots inputs and launches the normal executor. The pipeline intersects eligible cells with the frozen target set and uses frozen matches instead of rematching or materializing additional rows. Missing resources, unresolved identities, parse failures and readiness errors are explicit failures; there is no whole-run fallback. Eval mode is disabled for review reruns. Optional configuration overrides change processing settings, not the inherited table/schema/PDF selection.

The browser frontend is the primary operator surface. It handles setup, status, review, diagnostics, and export actions through backend APIs.

The backend owns:

1. config loading and runtime path overrides
2. preflight and readiness checks
3. run lifecycle state
4. PDF parsing and normalized document artifacts
5. PDF-to-row matching
6. retrieval, style profiles, extraction, optional figure review, and candidate selection
7. proposal/evidence persistence
8. review decisions
9. accepted-only export artifacts

The backend writes run bundles under `{output_dir}/{run_id}/`, with `app/runs/` as the default output location when config does not override it. The browser may discover and review bundles from one other existing runs root at a time without copying them into the repository. The active discovery root scopes run-list and server-sent-event reads, while run-specific APIs continue to use the `output_dir` recorded in each run bundle.

## Integration Flow

The cross-tool flow is intentionally simple:

1. The main app executes extraction and writes a run bundle.
2. Eval reads the run bundle from files alone, scores against gold data, and writes per-run and comparison artifacts.
3. Optimizer launches the main app and eval for candidate x benchmark x replicate studies, then records candidate, benchmark, suite, and study summaries.

The optimizer must wait until the main-app run has completed proposal generation and written readable final summaries before starting eval. Eval judging starts after eval has loaded the completed run bundle and prepared deterministic and judge-needed cells.

## Wrapper Command Surface

The central command surface is `python scripts/papers_to_table.py ...`.

Primary commands:

- `install`
- `update`
- `doctor`
- `exec <tool> [arguments...]`
- `review`
- `preflight`
- `headless`
- `verify-contract`
- `eval`
- `optimizer compare-models`
- `optimizer dev-check`
- `optimizer full-benchmark`
- `docs serve`
- `docs build`

Installation is owned by `scripts/managed_environment.py`, a standard-library bootstrap. It reads official HTTPS Node release metadata, selects the numerically latest stable LTS, checks platform archive availability, verifies SHA-256 against the official release checksum list, and safely extracts into a temporary directory under `.runtime/`. Only regular files/directories are extracted; safe internal tar symlinks are skipped and only known npm/npx launchers are recreated on POSIX. npm is invoked directly through its JS entrypoint by the manager. Unsupported platforms and executable incompatibility fail explicitly. Supported targets are Windows/macOS/glibc Linux x64 and ARM64 with published archives.

The selected Node version must satisfy every declared Node engine requirement in the frontend lockfile and both frontend manifests, using npm's bundled semver implementation. No older-release fallback is allowed. No exact Node release is committed. Versioned runtime directories and `.runtime/node.json` record the activated release, official source URL, and checksum. Downloads are staged; metadata activation is atomic and follows successful dependency installation. Previously installed runtime directories are retained, not automatically deleted.

Python compatibility is checked against all three Python project manifests. `.venv/` is created with the invoking interpreter or reused if valid and compatible. An incompatible/incomplete environment is preserved with recovery instructions. A lockfile-only npm audit gate runs before Python dependency installation. Python packages are installed together into this environment; frontend packages use `npm ci --engine-strict`, followed by the moderate-or-higher audit gate. Installation never runs `npm audit fix`. `.runtime/ready.json` records the successful manifest fingerprint and Node version; it is invalidated before dependency mutation. Failed package installation preserves the previous Node activation but marks setup incomplete.

`install` and `update` both refresh the latest LTS and dependencies from the current checkout; neither updates Git. Application commands validate local readiness before launching and re-execute using managed Python. Wrappers use the same environment; child PATH and optimizer Python variables select managed runtimes. `exec` runs diagnostic/development tools with managed runtimes without requiring the complete dependency readiness marker. `doctor` reports local paths, provenance and readiness without networking. Startup never downloads or queries releases. Docs-only commands remain independent of app installation for hosted documentation builds. Users stop running processes before updates; simultaneous installers are rejected. Review mode wires its selected backend URL into the frontend and allows the selected frontend origin in backend CORS; health failure prevents frontend launch. Windows shutdown terminates both child process trees, including Vite and the backend reloader.

Lower-level scripts remain useful for tests and development, but operator docs should keep the wrapper command as the first path unless a lower-level command is explicitly needed.

## Source, Tests, Docs, Skills, Configs, And Artifacts

- Backend tests live under `app/tests/backend/`.
- Frontend tests live under `app/frontend/src/**/*.test.*`.
- E2E helpers live under `app/tests/e2e/`.
- Eval tests live under `tools/eval/tests/`.
- Optimizer tests live under `tools/optimizer/tests/`.
- Main-app config examples live at `app/config.example.json`; `app/config.json` is the normal local operator config created or edited during use.
- Optimizer presets live under `tools/optimizer/configs/`.
- Manual pages live under `docs/` and are navigated by `tools/docs/mkdocs.yml`.
- Local docs builds use the wrapper command surface; hosted builds use the
  repository-root `.readthedocs.yaml` and the same MkDocs configuration and
  requirements. Read the Docs Community is the intended host once the
  repository is public; private-repository hosting is outside that free path.
- Browser screenshots referenced by docs live under `docs/screenshots/`.
- Agent skill packages live under `skills/`.
- Run bundles and optimizer study outputs are generated artifacts, not spec truth.

## Cross-Tool Truth Rule

If a statement applies to more than one runtime surface, put it in `contracts.md`, `architecture.md`, or `spec.md` rather than duplicating it in tool-specific docs. Tool docs may summarize behavior for operators, but they must not become the only source of implementation truth.

### Frontend dependency maintenance

Both browser review surfaces use PDF.js 6 with the object-form `getDocument({ url })` API and a matching bundled worker. Both use Tailwind 4 through `@tailwindcss/postcss`, CSS source discovery, and explicit base border colors; the obsolete JavaScript Tailwind configs are removed. Migration preserves previous small shadows, radii, focus outlines, and 1536px page width. The main frontend lockfile owns shared companion build dependencies. Dependency changes require both builds, both test suites, and actual PDF rendering checks; rebuild the companion checked-in assets so distributed review packages do not retain an older PDF.js worker.

### Local review security and portable artifacts

The canonical filesystem and spreadsheet policy lives in `shared/security.py`; `python scripts/sync_security.py --check` must verify the packaged copies for the main app, Eval, Optimizer and agent kit. Filesystem identifiers use `[A-Za-z0-9][A-Za-z0-9_-]{0,127}` and exclude Windows device names. Artifact paths cannot grant authority; containment and link/junction rejection apply at access time.

Browser output authority uses session-scoped `root_handle` and `run_handle` capabilities. The launcher approves initial roots. Additional folders require prepare/confirm with a 120-second, one-use challenge showing the canonical path and read/write access. Raw `output_dir` API authority is rejected. Identical run IDs in different roots are independent. Restart invalidates handles and challenges; list runs again under an approved root.

Inputs are separately approved and copied into `inputs/resources/`. Resource records bind IDs to contained paths, byte sizes and SHA-256 hashes. Imported config and parsed-document paths cannot redirect PDF, table or schema access. Native PDF opening additionally requires a one-use challenge bound to resource bytes and session; server action provenance is independent of reviewer labels.

Browser review is local-only. Trusted launchers create a fresh random session token and exact frontend origin. Main backend startup requires this configuration; all privileged routes require bearer authentication, including streams, PDFs, uploads, schema/docs endpoints, and downloads. Minimal health GET and validated CORS preflight are exceptions. Central middleware validates loopback peer and Host, rejects forwarded identity headers and foreign/null browser Origins, and permits authenticated clients without Origin. Supported launchers normalize loopback aliases to IPv4 and reject external binds. Main Uvicorn starts with proxy headers disabled. The launch URL carries the token in its fragment; browser code immediately removes it and keeps it in origin-scoped session storage. Tokens never enter query strings, generated run artifacts, or request logs. Restarting invalidates the session. Fetch streaming, PDF.js headers, and blob downloads carry authorization explicitly.

Agent-kit serving always uses installed UI assets. Generic static serving of run directories is forbidden; imported HTML, JavaScript, and SVG never execute on the privileged origin. A validated data-only private session snapshot freezes normalized proposals, evidence, package data and copied input resources. Package JSON, PDFs and generated downloads use explicit endpoints/resource IDs. Mutable decisions are serialized and persisted before successful responses. Audit files are retained in the original run. Optional rebuild controls data regeneration, not trust enforcement.

Artifact paths confer no filesystem authority. Approved inputs are copied beneath `inputs/` and referenced by relative paths with resource IDs, byte sizes and SHA-256 hashes. External sources require explicit repeatable `--input RESOURCE_ID=PATH`; IDs are `source_table_path`, `schema_path`, `baseline_manifest_path`, and `pdf:PDF_ID`. Contained inputs require no new approval. Reject traversal, drives, UNC/device names, alternate streams, symlinks and junctions. Resolve containment by components; imported hashes detect changed content but do not authorize paths. Apply these checks to all reads, logs, state files and writes. Source-table metadata is provenance, never a permission grant.

Generated CSVs default to `exports/`; an explicit operator `--output-dir` selects another output root. Legacy `output_table_path` metadata is ignored as authority. Publish complete files exclusively, numbering collisions (`name.csv`, `name_2.csv`, ...). Explicit `--replace SHA256` authorizes replacement of the default reviewed export only if its current hash matches; browser replacement similarly confirms the server-selected path and hash. New exports never silently overwrite previous results.

`migrate_run.py --run OLD --destination NEW --input RESOURCE_ID=PATH` creates a new self-contained run, preserving proposal IDs and decision provenance without rebinding legacy acceptance without modifying the original. External legacy references fail with resource-specific approval instructions. Original artifacts remain intact on failed migration; a partially created new destination is not silently reused.

Standalone HTML is a separate offline build mode sharing UI components. The trusted builder embeds code, CSS, worker and approved PDF bytes; CSP blocks network connections. Mode is explicit, never inferred from localhost hosting. Offline review stores decisions locally and downloads them; it cannot export host files or call local APIs. Decision files bind to a run-content digest covering package data and normalized artifact hashes. Import rejects mismatched digests, unknown proposals, invalid decision types, non-scalar edits, and schema-incompatible edited values. Arbitrary third-party HTML remains executable content; only regeneration from validated data establishes trust in the generated viewer.
