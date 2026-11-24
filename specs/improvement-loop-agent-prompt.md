You are working in the GitHub repo `jjfroehlich/papers-to-table`.

Goal:
Run an experimental implementation loop over selected ideas from `specs/improvement-ideas.md`. For each tested idea, create an isolated branch/worktree from current `main`, implement the smallest useful testable change, and run the appropriate checks/eval/dev-checks. Do not merge experiment code into `main` during the loop. After all selected experiment branches finish, switch back to `main`, summarize the results in `specs/experiment-results.md` and `specs/improvement-ideas.md`, then give the chat summary. The final output should let me inspect branches and read the main-branch specs to decide which ideas are worth deeper analysis, rejection, combination, or a later explicit merge/port task.

Important:
This is an experiment loop, not a production implementation sprint. Prefer small, interpretable experiments over large bundled changes. Use the experiment bundles and ablation ladders in `specs/improvement-ideas.md` to choose the right unit of testing.

Repository context to inspect first:

* `README.md`
* `AGENTS.md`
* `specs/improvement-ideas.md`
* `specs/experiment-results.md`
* `specs/spec.md`
* `specs/eval-and-optimizer.md`
* `docs/main-app/architecture.md`
* `app/config.example.json`
* `tools/optimizer/`
* `tools/eval/`
* relevant backend packages under `app/backend/src/backend/app/`

High-level workflow:

1. Start from latest `main`.
2. Confirm the working tree is clean. If not clean, stop and report.
3. Read `specs/improvement-ideas.md` and `specs/experiment-results.md` to identify candidate experiments.
4. Use `main` as the aggregation point for documentation and experiment tracking:
   * Keep implementation code isolated to experiment branches while tests/dev-checks run.
   * After all selected experiment checks finish, switch back to `main` and record consolidated summaries in `specs/experiment-results.md`.
   * Update `specs/improvement-ideas.md` on `main` to remove, reprioritize, or add retest boundaries for decided ideas.
   * Do not merge experiment implementation branches back into `main` unless the user explicitly starts a separate merge/port task.
5. For each selected experiment, create a separate branch from the same base commit:
   * `exp/<YYYYMMDD>-<bundle-or-idea-slug>`
   * Use a separate git worktree for each branch if practical. Put worktrees under an ignored `.tmp/` path or an external sibling directory, not under a visible top-level `w/` folder.
6. A subagent may work on each branch, but the primary agent remains responsible for:
   * selecting experiments
   * ensuring isolation
   * checking results are comparable
   * collecting result summaries
   * updating `specs/experiment-results.md` on `main`
   * final synthesis

Experiment selection:
Do not blindly implement every idea. First create a short experiment plan from `specs/improvement-ideas.md`.

Prioritize experiments that are:

* low or moderate scope
* testable by dev-check or existing optimizer/eval infrastructure
* interpretable as a single ablation step
* aligned with `Current Priorities` and `Priority 0` -> `Priority 1` in `specs/improvement-ideas.md`
* not dependent on unimplemented prerequisite layers unless explicitly testing that prerequisite

Suggested loop:

Before selecting branches, read `specs/improvement-ideas.md` (`Current Priorities`, `Experiment Bundles And Dependencies`, and `Priority 1` -> `Priority 2`) together with the `Measurement-Regime Caveat (Pre-November 2026)`, decision tables, and retest boundaries in `specs/experiment-results.md`.

* Use the deterministic 3-stage evaluation funnel (`temperature: 0.0`, `reasoning_effort: "none"`, `replicates: 1` for local models):
  1. **Stage 0 (CPU, <10s):** targeted unit tests + offline gold recall@12 audit across `DEV` PDFs (for retrieval/parser/table ideas).
  2. **Stage 1 (`dev_fast_suite` — `115` high-headroom deterministic cells, `0` judge calls, ~20 min on `qwen/qwen3.8-27b` or ~13 min on `google/gemma-4-26b-a4b`):** run `python scripts/papers_to_table.py optimizer dev-check --suite dev_fast_suite` to screen candidate ideas quickly.
  3. **Stage 2 (`dev_check_suite` — `345` deterministic cells across all 5 `DEV` domains, `0` judge calls, ~65–70 min on `qwen/qwen3.8-27b`):** promote Stage-1 winners here before recommending merge or default changes, and judge every comparison with `python scripts/papers_to_table.py optimizer diff --baseline <base_dir> --candidate <cand_dir>` (requiring net positive cell flips `wins > losses` with zero guardrail violations on `evidence_grounding_precision`, `not_found_f1`, `false_answer_rate_on_not_found`, `join_failure_count`, and `0` trace errors).
* Keep `holdout_suite` (`273` cells across `road_ecology_crossings`, `electrochemical_energy_storage`, `spatial_transcriptomics`, and `single_cell_transcriptomics`) strictly untouched during iterative experiment loops; never pass `--allow-holdout` in an optimization loop.
* Respect the `Measurement-Regime Caveat (Pre-November 2026)` in `specs/experiment-results.md`: structural rejections (`A3` line-splitting, `B1` blind prompt injection, authoritative batching) stay closed unchanged, whereas pre-Batch-1 confounded `e4b` rejections (`D3`, `E2`, selector guardrails, score-shape gating) may be re-evaluated cleanly under `qwen/qwen3.8-27b` + `dev_check_suite` when residual `DEV` errors justify them.
* Do not bundle large retrieval + recovery + selector changes into one branch, introduce publisher- or domain-specific regex shortcuts, add heavy vector-DB dependencies, or run broad model shopping unless explicitly requested.

Model/config default:
Use the checked-in primary default `qwen/qwen3.8-27b` (`temperature: 0.0`, `reasoning_effort: "none"`, `load_context_length: 16384`), or `google/gemma-4-26b-a4b` as an explicit fast Stage-1 proxy (always confirming promotion on `qwen/qwen3.8-27b`). Hold the model fixed within every baseline-vs-candidate comparison. If LM Studio/model availability prevents running a model-dependent experiment, record the branch as blocked and explain exactly what was missing.

Parallelism:

* You may use subagents or worktrees for implementation in parallel.
* Do not run multiple LM Studio/model-heavy benchmark/eval jobs concurrently unless the repo explicitly supports it safely. Prefer sequential execution for model calls so results are not confounded by resource contention.
* Lightweight code inspection, implementation, linting, and non-model tests can be parallelized.

For each experiment branch:

1. Read the relevant idea entry and bundle row in `specs/improvement-ideas.md`.
2. Define a single hypothesis in one sentence.
3. Define the smallest implementation that can test it.
4. Implement only that change.
5. Add branch-local config flags only when needed to isolate an experiment; do not merge flags into main unless they are a deliberate durable operator control. Prefer merging proven improvements as canonical behavior when the decision is clear.
6. Preserve default app behavior unless the branch is explicitly testing a changed default.
7. Add or update tests where practical.
8. Run the relevant checks.

Minimum checks:

* Run the repo's standard dev-checks from the docs.
* At minimum try:
  * `python scripts/papers_to_table.py optimizer dev-check` (runs `dev_fast_suite` by default; pass `--suite dev_check_suite` for full 345-cell promotion checks)
  * `python scripts/papers_to_table.py optimizer diff --baseline <baseline_exp_dir> --candidate <candidate_exp_dir>`
* Also run any faster targeted unit tests or backend/frontend checks that the repo documents.
* If a benchmark/eval preset exists for this class of change, run the smallest useful matched comparison.
* If a full `dev_check_suite` run is too expensive for an initial probe, run `dev_fast_suite` (`115` cells) or `smoke_suite` (`50` cells) and clearly label the result as Stage-1 screening pending full `dev_check_suite` promotion.

Baseline/comparison rules:

* Use the same base commit, model, config, dataset, and scoring settings wherever possible.
* For worktree dev-checks that modify backend, eval, or optimizer code, make sure the branch source paths are actually used by subprocesses. For backend-code branches, run with `PYTHONPATH=<branch>/app/backend/src;<branch>/tools/eval;<branch>/tools/optimizer` or an equivalent wrapper fix. A backend experiment run without branch `app/backend/src` on the main-app subprocess import path is invalid for backend-code decisions.
* If a baseline run from the same base/config already exists in `specs/experiment-results.md`, reuse it only if it is clearly comparable.
* Otherwise run or identify a matched baseline.
* Do not claim an idea improved the app unless it beats a comparable baseline on relevant metrics.
* Dev-check passing alone means "implementation is viable enough for further testing," not "idea improves extraction."

Metrics to capture when available:

* branch name, commit SHA, exact commands run, config/preset names, model/provider, dataset/benchmark
* run bundle path(s) and eval output path(s)
* aggregate score, selective precision, abstention calibration, evidence grounding precision, hard-column accuracy
* score-per-minute or runtime and token usage
* structured-output errors/retries/repairs
* prepared retrieval index source counts (`built`, `disk`, `memory`) and build/load overhead
* retrieval/evidence diagnostics, recall-rescue counts, vision funnel counts, candidate hit/verified-use/rejection rates
* tests passed/failed, blockers, and interpretation

Result recording:
During branch work, collect enough result facts to avoid losing run ids, commits, metrics, and caveats. After the selected experiment batch completes, switch back to `main` and record consolidated entries in `specs/experiment-results.md`.

Use the canonical Decision Entry table format from `specs/experiment-results.md` (`Status`, `Tested idea`, `What was tested`, `Why tested`, `Evidence`, `Scope and models`, `Result`, `Decision`, `Retest boundary`) plus a one-line row in the `Dev-Check Runs` table.

Keep results honest (`Kept`, `Partially kept`, `Rejected`, or `Superseded`, and mark noisy/blocked dev-checks explicitly rather than overclaiming). Rejected exact implementations must get an explicit retest boundary in `specs/experiment-results.md` so future loops do not rerun the same idea blindly.

Branch and commit behavior:

* Each experiment branch should contain its implementation and any branch-local result note if useful.
* Record aggregated experiment results in `specs/experiment-results.md` on `main`.
* Do not merge experiment branches.
* Do not delete branches.
* Do not open PRs unless explicitly useful; if you do, make them draft PRs and clearly label them as experiments.
* Do not change production defaults on `main` during an experiment loop. Accepted improvements are merged or ported to `main` only in a later explicit merge task.
* Do not introduce large new dependencies unless the idea explicitly requires it and the experiment plan justifies it.

Failure handling:

* If an experiment gets too large, stop that branch and record it as blocked or split-needed.
* If a branch fails dev-check, try to fix normal implementation mistakes.
* Do not spend unlimited time rescuing a bad idea.
* If the implementation requires unrelated refactors, stop and record why.
* If results are noisy or judge disagreement is high, mark the conclusion as inconclusive rather than overclaiming.

Final synthesis:
After the loop, produce a final summary on `main` and in your response:

1. Experiments attempted and branches created.
2. Checks/evals run and results by outcome category.
3. Best candidate branches for deeper review vs. branches to abandon.
4. Updates made to `specs/experiment-results.md` and `specs/improvement-ideas.md`.

Important interpretation rules:

* Current prepared-index behavior is baseline infrastructure. New infrastructure experiments still do not need immediate score improvement, but they must preserve retrieval-output equivalence, stable runtime, clean diagnostics, and enabling value for later quality tests.
* Quality experiments need score, hard-column, evidence-support, or score-per-minute improvement without broad regressions.
* Recovery and vision experiments must be judged by net score gain per added runtime/call and by recovered-correct versus recovered-wrong changes.
* Candidate-memory experiments must keep per-cell extraction authoritative and track candidate hit rate, verified-use rate, rejection rate, score, tokens, and runtime.
* Broad bundled improvements are not allowed in the first pass unless they follow the ablation order in `specs/improvement-ideas.md`.

Start by reading the repository docs and then propose a short loop plan before creating branches. After the plan, proceed with the loop unless something is truly blocked.
