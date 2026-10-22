from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

from paper_optimizer.plotting import generate_compare_plots
from paper_optimizer.benchmarks import load_benchmarks
from paper_optimizer.contracts import CandidateResult
from paper_optimizer.study import _rank_compare_results, run_compare_mode


def test_compare_mode_outputs(base_config: dict, tmp_path: Path) -> None:
    benches = load_benchmarks(base_config)
    out = tmp_path / "compare_exp"
    run_compare_mode(base_config, benches, out)

    assert (out / "best_candidate.json").exists()
    assert (out / "compare_summary.json").exists()
    assert (out / "summary.json").exists()
    assert (out / "results" / "results.csv").exists()
    assert (out / "results" / "results.jsonl").exists()
    assert (out / "results" / "candidate_diagnostics.csv").exists()
    assert (out / "candidate_diagnostics.json").exists()
    assert (out / "plots" / "compare_primary_by_candidate.png").exists()
    assert (out / "plots" / "compare_correctness_vs_runtime.png").exists()
    assert (out / "plots" / "compare_primary_by_text_model.png").exists()
    assert (out / "plots" / "compare_primary_by_knob_retrieval_top_k.png").exists()
    report_html = (out / "report.html").read_text(encoding="utf-8")
    assert "width: max-content" in report_html
    assert "<div class=\"cell-text \">scored</div>" not in report_html

    best_candidate = json.loads((out / "best_candidate.json").read_text(encoding="utf-8"))
    compare_summary = json.loads((out / "compare_summary.json").read_text(encoding="utf-8"))
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert best_candidate["candidate_id"]
    assert best_candidate["text_model_id"]
    assert best_candidate["prompt_bundle_id"]
    assert isinstance(best_candidate["optimizer_knobs_flat"], dict)
    assert compare_summary["winner"]["candidate_id"] == best_candidate["candidate_id"]
    assert compare_summary["candidate_count"] == 3
    assert best_candidate["progress_state"] == "completed"
    assert summary["progress_state"] == "completed"
    assert summary["eligible_winner_candidate_id"] == best_candidate["candidate_id"]
    assert summary["best_raw_candidate_id"] == best_candidate["candidate_id"]
    assert summary["provisional_winner_candidate_id"] is None
    diagnostics = json.loads((out / "candidate_diagnostics.json").read_text(encoding="utf-8"))
    assert diagnostics["rows"]
    assert "reliability_label" in diagnostics["rows"][0]
    assert "provider_retry_count" in diagnostics["rows"][0]


def test_compare_mode_marks_ineligible_when_structured_output_probe_reports_none(
    base_config: dict,
    tmp_path: Path,
    monkeypatch,
) -> None:
    benches = load_benchmarks(base_config)
    out = tmp_path / "compare_gate"
    base_config["compare"] = {
        "require_structured_output_for_extraction": True,
        "allow_degraded_candidates": False,
    }

    monkeypatch.setattr(
        "paper_optimizer.study._probe_candidate_structured_output_mode",
        lambda *args, **kwargs: {
            "probe_status": "ok",
            "structured_output_mode": "none",
            "structured_output_reason": "structured_modes_unavailable",
        },
    )
    monkeypatch.setattr("paper_optimizer.study.generate_compare_plots", lambda *args, **kwargs: None)

    run_compare_mode(base_config, benches, out)
    summary = json.loads((out / "compare_summary.json").read_text(encoding="utf-8"))
    assert summary["winner"] is None
    assert all(row["candidate_status"] == "ineligible" for row in summary["candidates"])

def test_compare_report_surfaces_retrieval_settings(base_config: dict, tmp_path: Path) -> None:
    for candidate, top_k in zip(base_config["compare_candidates"], [6, 8, 10], strict=True):
        candidate["text_model_id"] = "text-model-b"
        candidate["optimizer_knobs"]["retrieval_top_k"] = top_k

    benches = load_benchmarks(base_config)
    out = tmp_path / "compare_retrieval_exp"
    run_compare_mode(base_config, benches, out)

    report_html = (out / "report.html").read_text(encoding="utf-8")
    assert "retrieval compare" in report_html.lower()
    assert "Retrieval Signals" in report_html
    assert "Winner retrieval mode" in report_html
    assert "top_k=10" in report_html or "top_k=8" in report_html or "top_k=6" in report_html
    assert "not configured" not in report_html.split("Retrieval Signals", 1)[1].split("</article>", 1)[0]


def test_compare_plots_keep_unscored_candidates(tmp_path: Path) -> None:
    experiment_dir = tmp_path / "compare_exp"
    results_dir = experiment_dir / "results"
    results_dir.mkdir(parents=True)
    results_csv = results_dir / "results.csv"

    fieldnames = [
        "candidate_id",
        "candidate_status",
        "text_model_id",
        "prompt_bundle_id",
        "primary.correctness",
        "runtime_seconds",
        "guardrail.evidence_quality",
        "guardrail.null_count",
        "guardrail.failure_count",
    ]
    rows = [
        {
            "candidate_id": "cand_0001",
            "candidate_status": "completed",
            "text_model_id": "qwen/qwen3.5-9b",
            "prompt_bundle_id": "default",
            "primary.correctness": "",
            "runtime_seconds": "4905.39",
            "guardrail.evidence_quality": "",
            "guardrail.null_count": "9",
            "guardrail.failure_count": "9",
        },
        {
            "candidate_id": "cand_0002",
            "candidate_status": "completed",
            "text_model_id": "google/gemma-4-26b-a4b",
            "prompt_bundle_id": "default",
            "primary.correctness": "0.8333333333333334",
            "runtime_seconds": "843.5469",
            "guardrail.evidence_quality": "0.0",
            "guardrail.null_count": "9",
            "guardrail.failure_count": "9",
        },
        {
            "candidate_id": "ext_gold",
            "candidate_status": "completed",
            "text_model_id": "external_gold",
            "prompt_bundle_id": "external_result",
            "primary.correctness": "1.0",
            "runtime_seconds": "1.0",
            "guardrail.evidence_quality": "",
            "guardrail.null_count": "0",
            "guardrail.failure_count": "0",
        },
    ]

    with results_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    generate_compare_plots(experiment_dir, "correctness")

    candidate_rows = list(
        csv.DictReader((experiment_dir / "plots" / "compare_primary_by_candidate.csv").open("r", encoding="utf-8", newline=""))
    )
    assert [row["candidate_id"] for row in candidate_rows] == ["cand_0001", "cand_0002", "ext_gold"]
    assert candidate_rows[0]["candidate_label"] == "qwen/qwen3.5-9b [default]"
    assert candidate_rows[0]["primary_score_display"] == "NA"
    assert candidate_rows[0]["score_available"] == "False"
    assert candidate_rows[1]["candidate_label"] == "google/gemma-4-26b-a4b [default]"
    assert candidate_rows[2]["candidate_label"] == "external_gold [external_result]"

    model_rows = list(
        csv.DictReader((experiment_dir / "plots" / "compare_primary_by_text_model.csv").open("r", encoding="utf-8", newline=""))
    )
    assert [row["text_model_id"] for row in model_rows] == ["google/gemma-4-26b-a4b", "qwen/qwen3.5-9b"]
    assert model_rows[1]["best_primary_score"] == ""


def test_compare_ranking_penalizes_high_judge_disagreement() -> None:
    def _result(candidate_id: str, disagreement: float) -> CandidateResult:
        return CandidateResult(
            schema_version="1.0",
            experiment_id="exp",
            study_type="compare",
            benchmark_id="bench",
            candidate_id=candidate_id,
            parent_candidate_id=None,
            round_index=0,
            candidate_hash=f"hash-{candidate_id}",
            candidate_manifest_path="candidate.json",
            candidate_bundle_dir="bundle",
            prompt_bundle_id="default",
            text_model_id="model",
            vision_model_id=None,
            optimizer_knobs_flat={},
            primary_metrics={"correctness": 0.8},
            guardrail_metrics={},
            diagnostic_metrics={},
            scored=True,
            score_status="scored",
            runtime_seconds=5.0,
            runtime_metadata={
                "run_stats_counters": (
                    {
                        "text_model_call_count": 3,
                        "vision_model_call_count": 0,
                        "figure_review_triggered_count": 2,
                        "figure_review_suppressed_count": 2,
                        "figure_review_failed_count": 0,
                        "figure_derived_evidence_count": 0,
                        "candidate_selection_attempt_count": 1,
                        "recall_rescue_used_count": 0,
                        "recall_rescue_eligible_count": 2,
                        "recall_rescue_skipped_count": 2,
                        "whole_document_used_count": 0,
                        "whole_document_eligible_count": 1,
                        "whole_document_skipped_count": 1,
                    }
                    if disagreement > 0.5
                    else {
                        "text_model_call_count": 3,
                        "vision_model_call_count": 1,
                        "figure_review_triggered_count": 1,
                        "figure_review_suppressed_count": 0,
                        "figure_review_failed_count": 0,
                        "figure_derived_evidence_count": 1,
                        "candidate_selection_attempt_count": 0,
                        "recall_rescue_used_count": 1,
                        "recall_rescue_eligible_count": 1,
                        "recall_rescue_skipped_count": 0,
                        "whole_document_used_count": 0,
                        "whole_document_eligible_count": 0,
                        "whole_document_skipped_count": 0,
                    }
                )
            },
            started_at="",
            ended_at="",
            candidate_status="completed",
            promotion_decision="accepted",
            decision_reason="completed",
            structured_output_mode="json_schema",
            prompt_only_degraded_mode_used=False,
            extraction_contract_valid=True,
            extraction_contract_warnings=[],
            main_app_run_ref={},
            eval_output_ref={},
            metadata={"eval_summary": {"metrics": {"judge_disagreement_rate": disagreement}}},
        )

    ranked = _rank_compare_results(
        [_result("cand_high", 0.4), _result("cand_low", 0.05)],
        "correctness",
    )

    assert ranked[0].candidate_id == "cand_low"


def test_compare_mode_writes_no_winner_artifact_when_all_candidates_fail(
    base_config: dict,
    tmp_path: Path,
    monkeypatch,
) -> None:
    benches = load_benchmarks(base_config)
    out = tmp_path / "compare_exp"

    def _failed_result(*args, **kwargs) -> CandidateResult:
        candidate = kwargs["candidate"]
        return CandidateResult(
            schema_version="1.0",
            experiment_id=base_config["experiment_id"],
            study_type="compare",
            benchmark_id="bench_dev",
            candidate_id=candidate.candidate_id,
            parent_candidate_id=candidate.parent_candidate_id,
            round_index=candidate.round_index,
            candidate_hash=f"hash-{candidate.candidate_id}",
            candidate_manifest_path=str(out / f"{candidate.candidate_id}.json"),
            candidate_bundle_dir=str(out / candidate.candidate_id),
            prompt_bundle_id=candidate.prompt_bundle_id,
            text_model_id=candidate.text_model_id,
            vision_model_id=candidate.vision_model_id,
            optimizer_knobs_flat=dict(candidate.optimizer_knobs),
            primary_metrics={},
            guardrail_metrics={},
            diagnostic_metrics={},
            runtime_seconds=None,
            runtime_metadata={},
            started_at="",
            ended_at="",
            candidate_status="failed",
            promotion_decision="rejected",
            decision_reason="simulated_failure",
            main_app_run_ref={},
            eval_output_ref={},
            metadata={},
        )

    monkeypatch.setattr("paper_optimizer.study.evaluate_candidate_once", _failed_result)
    monkeypatch.setattr("paper_optimizer.study.generate_compare_plots", lambda *args, **kwargs: None)

    run_compare_mode(base_config, benches, out)

    assert (out / "no_winner.json").exists()
    payload = json.loads((out / "no_winner.json").read_text(encoding="utf-8"))
    assert payload["reason"] == "no_completed_candidates"
    report_html = (out / "report.html").read_text(encoding="utf-8")
    assert "No winner was materialized" in report_html
    assert "not configured" in report_html or "not recorded" in report_html


def test_compare_mode_writes_progressive_summary_states(
    base_config: dict,
    tmp_path: Path,
    monkeypatch,
) -> None:
    benches = load_benchmarks(base_config)
    out = tmp_path / "compare_exp"
    progress_states: list[str] = []

    from paper_optimizer.study import ResultsWriter

    original_write = ResultsWriter.write_experiment_summary

    def _record_progress(self, payload):
        progress_states.append(str(payload.get("progress_state")))
        return original_write(self, payload)

    monkeypatch.setattr(ResultsWriter, "write_experiment_summary", _record_progress)

    run_compare_mode(base_config, benches, out)

    assert progress_states
    assert progress_states[0] == "running"
    assert progress_states[-1] == "completed"


def test_compare_mode_resume_skips_completed_candidates(
    base_config: dict,
    tmp_path: Path,
    monkeypatch,
) -> None:
    benches = load_benchmarks(base_config)
    out = tmp_path / "compare_resume"
    resumed = CandidateResult(
        schema_version="1.0",
        experiment_id=base_config["experiment_id"],
        study_type="compare",
        benchmark_id="suite:dev_suite",
        candidate_id="cand_0001",
        parent_candidate_id=None,
        round_index=None,
        candidate_hash="hash-cand_0001",
        candidate_manifest_path=str(out / "candidates" / "cand_0001" / "candidate.json"),
        candidate_bundle_dir=str(out / "candidates" / "cand_0001"),
        prompt_bundle_id="default",
        text_model_id="text-model-a",
        vision_model_id=None,
        optimizer_knobs_flat={"retrieval_top_k": 6},
        primary_metrics={"correctness": 0.6},
        guardrail_metrics={},
        diagnostic_metrics={},
        scored=True,
        score_status="scored",
        runtime_seconds=10.0,
        runtime_metadata={},
        candidate_status="completed",
        promotion_decision="not_promoted",
        decision_reason="compare_mode_fixed_comparison",
        main_app_run_ref={},
        eval_output_ref={},
        metadata={},
        suite_id="dev_suite",
    )

    from paper_optimizer.results import ResultsWriter

    ResultsWriter(out).append_result(resumed)
    evaluated: list[str] = []

    def _fake_evaluate(*args, **kwargs) -> CandidateResult:
        candidate = kwargs["candidate"]
        evaluated.append(candidate.candidate_id)
        return CandidateResult(
            schema_version="1.0",
            experiment_id=base_config["experiment_id"],
            study_type="compare",
            benchmark_id="suite:dev_suite",
            candidate_id=candidate.candidate_id,
            parent_candidate_id=candidate.parent_candidate_id,
            round_index=candidate.round_index,
            candidate_hash=f"hash-{candidate.candidate_id}",
            candidate_manifest_path=str(out / "candidates" / candidate.candidate_id / "candidate.json"),
            candidate_bundle_dir=str(out / "candidates" / candidate.candidate_id),
            prompt_bundle_id=candidate.prompt_bundle_id,
            text_model_id=candidate.text_model_id,
            vision_model_id=candidate.vision_model_id,
            optimizer_knobs_flat=dict(candidate.optimizer_knobs),
            primary_metrics={"correctness": 0.7},
            guardrail_metrics={},
            diagnostic_metrics={},
            scored=True,
            score_status="scored",
            runtime_seconds=11.0,
            runtime_metadata={},
            candidate_status="completed",
            promotion_decision="not_promoted",
            decision_reason="compare_mode_fixed_comparison",
            main_app_run_ref={},
            eval_output_ref={},
            metadata={},
            suite_id="dev_suite",
        )

    monkeypatch.setattr(
        "paper_optimizer.study._probe_candidate_structured_output_mode",
        lambda *args, **kwargs: {"probe_status": "ok", "structured_output_mode": "json_schema"},
    )
    monkeypatch.setattr("paper_optimizer.study._evaluate_candidate_with_suite_and_replicates", _fake_evaluate)
    monkeypatch.setattr("paper_optimizer.study.generate_compare_plots", lambda *args, **kwargs: None)
    monkeypatch.setattr("paper_optimizer.study.generate_suite_plots", lambda *args, **kwargs: None)
    monkeypatch.setattr("paper_optimizer.study.generate_experiment_report", lambda *args, **kwargs: None)
    monkeypatch.setattr("paper_optimizer.study.write_proposal_tables", lambda *args, **kwargs: None)

    run_compare_mode(base_config, benches, out, resume=True)

    assert evaluated == ["cand_0002", "cand_0003"]
    rows = [json.loads(line) for line in (out / "results" / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["candidate_id"] for row in rows] == ["cand_0001", "cand_0002", "cand_0003"]
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["candidate_count"] == 3
    assert summary["completed_candidate_count"] == 3
    assert summary["progress_state"] == "completed"


def test_compare_mode_writes_no_eligible_winner_when_degraded_scores_are_disallowed(
    base_config: dict,
    tmp_path: Path,
    monkeypatch,
) -> None:
    benches = load_benchmarks(base_config)
    out = tmp_path / "compare_exp"
    base_config["acceptance"]["degraded_score_policy"] = "disallow"

    def _degraded_result(*args, **kwargs) -> CandidateResult:
        candidate = kwargs["candidate"]
        return CandidateResult(
            schema_version="1.0",
            experiment_id=base_config["experiment_id"],
            study_type="compare",
            benchmark_id="bench_dev",
            candidate_id=candidate.candidate_id,
            parent_candidate_id=candidate.parent_candidate_id,
            round_index=candidate.round_index,
            candidate_hash=f"hash-{candidate.candidate_id}",
            candidate_manifest_path=str(out / f"{candidate.candidate_id}.json"),
            candidate_bundle_dir=str(out / candidate.candidate_id),
            prompt_bundle_id=candidate.prompt_bundle_id,
            text_model_id=candidate.text_model_id,
            vision_model_id=candidate.vision_model_id,
            optimizer_knobs_flat=dict(candidate.optimizer_knobs),
            primary_metrics={"correctness": 0.75},
            guardrail_metrics={"evidence_quality": 0.9, "null_count": 0.0, "failure_count": 0.0},
            diagnostic_metrics={},
            scored=True,
            score_status="scored_degraded",
            unscored_reason=None,
            unscored_reason_detail=None,
            runtime_seconds=1.0,
            runtime_metadata={},
            started_at="",
            ended_at="",
            candidate_status="completed",
            promotion_decision="rejected",
            decision_reason="completed",
            main_app_run_ref={},
            eval_output_ref={},
            metadata={"deterministic_gate": {"passed": True, "failures": []}},
        )

    monkeypatch.setattr("paper_optimizer.study.evaluate_candidate_once", _degraded_result)
    monkeypatch.setattr("paper_optimizer.study.generate_compare_plots", lambda *args, **kwargs: None)

    run_compare_mode(base_config, benches, out)

    payload = json.loads((out / "no_winner.json").read_text(encoding="utf-8"))
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert payload["reason"] == "no_eligible_winner"
    assert payload["degraded_score_policy"] == "disallow"
    assert payload["progress_state"] == "completed"
    assert payload["best_raw_candidate_id"] == summary["best_raw_candidate_id"]
    assert summary["winner_candidate_id"] is None
    assert summary["eligible_winner_candidate_id"] is None
    assert summary["provisional_winner_candidate_id"] == summary["best_raw_candidate_id"]
    assert summary["progress_state"] == "completed"
    assert summary["scored_degraded_candidate_count"] == len(base_config["compare_candidates"])


def test_compare_report_surfaces_trust_notes_for_degraded_candidates(monkeypatch) -> None:
    base_config = {
        "schema_version": "1.0",
        "experiment_id": "exp_report_trust_notes",
        "baseline_candidate": {
            "prompt_bundle_id": "default",
            "text_model_id": "text-model-a",
            "vision_model_id": None,
            "optimizer_knobs": {"retrieval_top_k": 12},
        },
        "compare_candidates": [
            {
                "prompt_bundle_id": "default",
                "text_model_id": "text-model-a",
                "vision_model_id": None,
                "optimizer_knobs": {"retrieval_top_k": 12},
            },
            {
                "prompt_bundle_id": "default",
                "text_model_id": "text-model-b",
                "vision_model_id": None,
                "optimizer_knobs": {"retrieval_top_k": 12},
            },
        ],
        "benchmarks": {
            "dev": "bench_dev",
            "manifests": {
                "bench_dev": {
                    "table_path": "real_table.xlsx",
                    "schema_path": "schema.json",
                    "pdf_dir": "pdfs",
                    "gold_path": "gold.csv",
                    "eval_schema_path": "schema.json",
                    "main_args": [],
                    "eval_args": ["--judge-model", "judge-a", "--judge-model-b", "judge-b"],
                    "expected_items": 100,
                    "benchmark_kind": "real",
                    "require_non_fixture_inputs": True,
                    "required_judges": ["judge_a", "judge_b"],
                }
            },
        },
        "acceptance": {
            "primary_metric": "correctness",
            "degraded_score_policy": "allow",
            "guardrails": {},
        },
        "compare": {"holdout_top_k": 0},
    }
    benches = load_benchmarks(base_config)
    out = Path.cwd() / ".tmp_compare_report_trust_notes"
    shutil.rmtree(out, ignore_errors=True)

    def _mixed_result(*args, **kwargs) -> CandidateResult:
        candidate = kwargs["candidate"]
        degraded = candidate.text_model_id == "text-model-a"
        return CandidateResult(
            schema_version="1.0",
            experiment_id=base_config["experiment_id"],
            study_type="compare",
            benchmark_id="bench_dev",
            candidate_id=candidate.candidate_id,
            parent_candidate_id=candidate.parent_candidate_id,
            round_index=candidate.round_index,
            candidate_hash=f"hash-{candidate.candidate_id}",
            candidate_manifest_path=str(out / f"{candidate.candidate_id}.json"),
            candidate_bundle_dir=str(out / candidate.candidate_id),
            prompt_bundle_id=candidate.prompt_bundle_id,
            text_model_id=candidate.text_model_id,
            vision_model_id=candidate.vision_model_id,
            optimizer_knobs_flat=dict(candidate.optimizer_knobs),
            primary_metrics={"correctness": 0.75 if degraded else 0.8},
            guardrail_metrics={"evidence_quality": 0.0 if degraded else 0.9, "null_count": 0.0, "failure_count": 0.0},
            diagnostic_metrics={
                "dual_judge_completed": 1.0,
                "judge_disagreement_rate": 0.25,
                "anchor_valid_rate": 0.0 if degraded else 1.0,
                "evidence_item_count": 2.0,
                "missing_evidence_count": 1.0 if degraded else 0.0,
                "evidence_anchor_outcome_counts": {"missing_evidence": 1} if degraded else {"anchor_valid": 2},
                "judge_execution_summary": {"batched": True, "execution_order": ["judge_a", "judge_b"]},
                "figure_review_triggered_count": 2.0 if degraded else 1.0,
                "vision_model_call_count": 0.0 if degraded else 1.0,
                "figure_review_suppressed_count": 2.0 if degraded else 0.0,
                "figure_derived_evidence_count": 0.0 if degraded else 1.0,
                "figure_planner_attempt_count": 3.0 if degraded else 2.0,
                "figure_planner_success_count": 2.0 if degraded else 2.0,
                "figure_planner_skipped_count": 1.0 if degraded else 0.0,
                "figure_planner_fallback_count": 1.0 if degraded else 0.0,
                "recall_rescue_skipped_count": 2.0 if degraded else 0.0,
                "whole_document_skipped_count": 1.0 if degraded else 0.0,
            },
            scored=True,
            score_status="scored_degraded" if degraded else "scored",
            runtime_seconds=1.0,
            runtime_metadata={},
            started_at="",
            ended_at="",
            candidate_status="completed",
            promotion_decision="rejected",
            decision_reason="completed",
            structured_output_mode="none" if degraded else "json_schema",
            prompt_only_degraded_mode_used=degraded,
            extraction_contract_valid=not degraded,
            extraction_contract_warnings=["missing_proposals_jsonl"] if degraded else [],
            main_app_run_ref={},
            eval_output_ref={},
            metadata={
                "deterministic_gate": {"passed": True, "failures": []},
                "eval_summary": {
                    "metrics": {
                        "anchor_valid_rate": 0.0 if degraded else 1.0,
                        "evidence_item_count": 2,
                        "missing_evidence_count": 1 if degraded else 0,
                        "evidence_anchor_outcome_counts": {"missing_evidence": 1} if degraded else {"anchor_valid": 2},
                        "dual_judge_completed": True,
                        "judge_disagreement_rate": 0.25,
                        "judge_execution_summary": {"batched": True, "execution_order": ["judge_a", "judge_b"]},
                    }
                },
            },
        )

    monkeypatch.setattr("paper_optimizer.study.evaluate_candidate_once", _mixed_result)
    monkeypatch.setattr("paper_optimizer.study.generate_compare_plots", lambda *args, **kwargs: None)

    try:
        run_compare_mode(base_config, benches, out)

        report_html = (out / "report.html").read_text(encoding="utf-8")
        assert "prompt-only degraded" in report_html
        assert "zero grounded evidence" in report_html
        assert "missing_evidence=1" in report_html
        assert "evidence_outcomes" in report_html
        assert "judge_batches" in report_html
        assert "Capability Use and Suppression" in report_html
        assert "vision_considered=" in report_html
        assert "vision_skipped=" in report_html
        assert "Figure review was triggered" in report_html
        assert "Recall rescue was eligible but skipped" in report_html
        assert "Dual-judge comparison was not recorded" not in report_html
    finally:
        shutil.rmtree(out, ignore_errors=True)
