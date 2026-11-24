from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from paper_optimizer.diff import compare_runs, exact_two_sided_sign_test_p, format_diff_markdown


def _write_experiment(
    exp_dir: Path,
    *,
    candidate_id: str,
    benchmark_id: str,
    cells: list[dict],
    summary: dict,
    runtime_seconds: float,
) -> Path:
    eval_dir = exp_dir / "runs" / candidate_id / "eval" / "per-run" / f"run_{benchmark_id}"
    eval_dir.mkdir(parents=True, exist_ok=True)
    with (eval_dir / "scored_cells.jsonl").open("w", encoding="utf-8") as handle:
        for row in cells:
            handle.write(json.dumps(row) + "\n")
    summary_path = eval_dir / "run_summary.json"
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    results_dir = exp_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    rep_row = {
        "candidate_id": candidate_id,
        "benchmark_id": benchmark_id,
        "replicate_index": 1,
        "runtime_seconds": runtime_seconds,
        "eval_summary_path": str(summary_path),
    }
    with (results_dir / "replicate_results.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(rep_row) + "\n")
    return exp_dir


def _cell(row_id: str, col: str, gold: str, proposed: str | None, score: float, status: str = "value_proposed") -> dict:
    return {
        "record_kind": "gold_cell",
        "extraction_lane": "content",
        "was_scored": True,
        "row_id": row_id,
        "column_name": col,
        "gold_value": gold,
        "proposed_value": proposed,
        "cell_score": score,
        "is_correct": score >= 0.66,
        "selected_proposal_status": status,
    }


def test_exact_sign_test_p_value() -> None:
    assert exact_two_sided_sign_test_p(0, 0) == 1.0
    assert math.isclose(exact_two_sided_sign_test_p(6, 0), 2 * (1 / 64), rel_tol=1e-6)
    assert math.isclose(exact_two_sided_sign_test_p(3, 3), 1.0, rel_tol=1e-6)


def test_compare_runs_keep_with_det_suffix_normalization(tmp_path: Path) -> None:
    base_dir = tmp_path / "base"
    cand_dir = tmp_path / "cand"

    base_cells = [
        _cell("r1", "ColA", "10", "10", 1.0),
        _cell("r2", "ColA", "20", None, 0.0, "unresolved"),
        _cell("r3", "ColA", "30", None, 0.0, "unresolved"),
        _cell("r4", "ColA", "40", "40", 1.0),
    ]
    cand_cells = [
        _cell("r1", "ColA", "10", "10", 1.0),
        _cell("r2", "ColA", "20", "20", 1.0),
        _cell("r3", "ColA", "30", "30", 1.0),
        _cell("r4", "ColA", "40", "40", 1.0),
    ]
    base_summary = {
        "scored_cell_count": 4,
        "evidence_grounding_precision": 0.92,
        "selective_precision": 1.0,
        "not_found_f1": 0.80,
        "not_found_cell_count": 1,
        "false_answer_rate_on_not_found": 0.0,
        "join_failure_count": 0,
        "missing_proposal_count": 0,
    }
    cand_summary = dict(base_summary, evidence_grounding_precision=0.95)

    # Notice: baseline uses full name while candidate uses _det suffix; diff must align them cleanly.
    _write_experiment(
        base_dir,
        candidate_id="cand_base",
        benchmark_id="massively_parallel_reporter_assays",
        cells=base_cells,
        summary=base_summary,
        runtime_seconds=600.0,
    )
    _write_experiment(
        cand_dir,
        candidate_id="cand_new",
        benchmark_id="massively_parallel_reporter_assays_det",
        cells=cand_cells,
        summary=cand_summary,
        runtime_seconds=540.0,
    )

    report = compare_runs(base_dir, cand_dir, min_net_wins=1)
    assert report["decision"] == "keep"
    assert report["paired_cell_count"] == 4
    assert report["wins"] == 2
    assert report["losses"] == 0
    assert report["net_wins"] == 2
    assert report["score_delta"] == 0.5
    assert report["guardrail_violations"] == []
    assert report["guardrails"]["deltas"]["runtime_pct_change"] == -10.0

    md = format_diff_markdown(report)
    assert "Paired Diff: `KEEP`" in md
    assert "`+2` wins, `-0` losses" in md
    assert "massively_parallel_reporter_assays" in md


def test_compare_runs_rejects_on_guardrail_violation(tmp_path: Path) -> None:
    base_dir = tmp_path / "base"
    cand_dir = tmp_path / "cand"

    base_cells = [_cell("r1", "ColA", "10", None, 0.0, "unresolved")]
    cand_cells = [_cell("r1", "ColA", "10", "10", 1.0)]

    _write_experiment(
        base_dir,
        candidate_id="c0",
        benchmark_id="multi_experiment_claims",
        cells=base_cells,
        summary={
            "scored_cell_count": 1,
            "evidence_grounding_precision": 0.95,
            "not_found_f1": 0.85,
            "false_answer_rate_on_not_found": 0.0,
            "join_failure_count": 0,
            "missing_proposal_count": 0,
        },
        runtime_seconds=100.0,
    )
    _write_experiment(
        cand_dir,
        candidate_id="c1",
        benchmark_id="multi_experiment_claims",
        cells=cand_cells,
        summary={
            "scored_cell_count": 1,
            "evidence_grounding_precision": 0.70,
            "not_found_f1": 0.70,
            "false_answer_rate_on_not_found": 0.15,
            "join_failure_count": 0,
            "missing_proposal_count": 0,
        },
        runtime_seconds=105.0,
    )

    report = compare_runs(base_dir, cand_dir)
    assert report["decision"] == "reject"
    assert report["decision_reason"] == "guardrail_violation"
    assert len(report["guardrail_violations"]) >= 3


def test_compare_runs_rejects_when_no_overlap(tmp_path: Path) -> None:
    base_dir = tmp_path / "base"
    cand_dir = tmp_path / "cand"
    _write_experiment(
        base_dir,
        candidate_id="c0",
        benchmark_id="covid19_ct_cohorts",
        cells=[_cell("r1", "ColA", "10", "10", 1.0)],
        summary={"scored_cell_count": 1},
        runtime_seconds=50.0,
    )
    _write_experiment(
        cand_dir,
        candidate_id="c1",
        benchmark_id="multi_experiment_claims",
        cells=[_cell("r9", "ColZ", "1", "1", 1.0)],
        summary={"scored_cell_count": 1},
        runtime_seconds=50.0,
    )
    with pytest.raises(ValueError, match="No overlapping scored target cells"):
        compare_runs(base_dir, cand_dir)


def test_compare_runs_supports_nested_eval_output_ref_jsonl(tmp_path: Path) -> None:
    base_dir = tmp_path / "base_nested"
    cand_dir = tmp_path / "cand_nested"

    for exp_dir, cand_id, score in ((base_dir, "c0", 0.0), (cand_dir, "c1", 1.0)):
        eval_dir = exp_dir / "runs" / cand_id / "eval" / "per-run" / "run_1"
        eval_dir.mkdir(parents=True, exist_ok=True)
        (eval_dir / "scored_cells.jsonl").write_text(
            json.dumps(_cell("r1", "ColA", "42", "42" if score else None, score)) + "\n",
            encoding="utf-8",
        )
        summary_path = eval_dir / "run_summary.json"
        summary_path.write_text(
            json.dumps(
                {
                    "run_id": "run_1",
                    "metrics": {
                        "scored_cell_count": 1,
                        "evidence_grounding_precision": 0.95,
                        "not_found_f1": 0.80,
                        "false_answer_rate_on_not_found": 0.0,
                        "join_failure_count": 0,
                        "missing_proposal_count": 0,
                    },
                }
            ),
            encoding="utf-8",
        )
        results_dir = exp_dir / "results"
        results_dir.mkdir(parents=True, exist_ok=True)
        rep_row = {
            "candidate_id": cand_id,
            "benchmark_id": "covid19_ct_cohorts",
            "replicate_index": 1,
            "runtime_seconds": 120.0,
            "eval_output_ref": {"summary_path": str(summary_path)},
        }
        (results_dir / "replicate_results.jsonl").write_text(json.dumps(rep_row) + "\n", encoding="utf-8")

    report = compare_runs(base_dir, cand_dir)
    assert report["decision"] == "keep"
    assert report["wins"] == 1
    assert report["losses"] == 0
    assert report["guardrails"]["candidate"]["evidence_grounding_precision"] == 0.95
    assert report["guardrails"]["candidate"]["not_found_f1"] == 0.80
