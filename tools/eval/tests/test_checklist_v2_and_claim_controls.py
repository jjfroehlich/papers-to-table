from __future__ import annotations

import json
from pathlib import Path

import pytest

from paper_eval.aggregate import build_run_summary
from paper_eval.contracts import (
    ColumnSchema,
    EvaluatorSchema,
    EvidenceItem,
    GoldCell,
    GoldDataset,
    JudgeConfig,
    LoadedRun,
    ProposalRecord,
    RunMetadata,
)
from paper_eval.controls import generate_claim_perturbation
from paper_eval.errors import EvaluationError
from paper_eval.judge import (
    CHECKLIST_PROMPT_VERSION,
    ChecklistEvaluation,
    ChecklistItemVerdict,
    ChecklistRequest,
    ConsensusChecklistJudge,
    LMStudioTextJudge,
    _checklist_response_format_for,
    build_checklist_prompt,
    parse_checklist_evaluation_response,
)
from paper_eval.score import score_run


class _StaticChecklistJudge:
    def __init__(self, evaluations_by_row: dict[str, ChecklistEvaluation]) -> None:
        self._evaluations = evaluations_by_row
        self.requests: list[ChecklistRequest] = []

    def evaluate_checklist(self, request: ChecklistRequest) -> ChecklistEvaluation:
        self.requests.append(request)
        return self._evaluations[request.row_id or ""]


def _make_proposal(
    *,
    row_id: str,
    column_name: str = "synthesis",
    proposed_value: str,
    evidence_items: list[EvidenceItem] | None = None,
) -> ProposalRecord:
    items = (
        evidence_items
        if evidence_items is not None
        else [EvidenceItem(page=1, quote_text="quote one", evidence_id="ev-1")]
    )
    return ProposalRecord(
        run_id="run-b3",
        row_id=row_id,
        column_name=column_name,
        cell_id=f"{row_id}__{column_name}",
        proposed_value=proposed_value,
        proposal_status="value_proposed",
        evidence_status="direct_strong" if items else "missing",
        review_bucket="review",
        field_type="text",
        evidence_items=items,
    )


def _checklist_schema(items: tuple[str, ...] = ("Facet 1", "Facet 2", "Facet 3")) -> EvaluatorSchema:
    return EvaluatorSchema(
        columns={
            "synthesis": ColumnSchema(
                name="synthesis",
                field_type="text",
                complexity_tier="L4b",
                grading_mode="atomic_checklist",
                checklist_items=items,
            )
        }
    )


def test_checklist_v2_prompt_schema_and_parser() -> None:
    assert CHECKLIST_PROMPT_VERSION == "atomic_checklist"
    schema_fmt = _checklist_response_format_for("json_schema")
    assert schema_fmt is not None
    assert schema_fmt["json_schema"]["name"] == "paper_eval_checklist_judge"
    props = schema_fmt["json_schema"]["schema"]["properties"]
    assert "faithfulness_flag" in props
    assert "faithfulness_reason" in props
    item_props = props["items"]["items"]["properties"]
    assert {"item_index", "verdict", "reason"} == set(item_props.keys())

    req = ChecklistRequest(
        run_id="r1",
        row_id="row-1",
        column_name="synthesis",
        cell_id="c1",
        field_description="Main author claim",
        gold_value="Gold claim",
        proposed_value="Proposed paraphrase",
        checklist_items=("Facet A", "Facet B"),
        evidence_excerpt="Excerpt 1\n---\nExcerpt 2",
    )
    messages = build_checklist_prompt(req)
    assert "faithfulness_flag" in messages[0]["content"]
    assert "concise summary" in messages[0]["content"]
    user_payload = json.loads(messages[1]["content"])
    assert user_payload["prompt_version"] == "atomic_checklist"
    assert user_payload["checklist_items"][0]["item_index"] == 0

    verdicts, flag, reason = parse_checklist_evaluation_response(
        json.dumps(
            {
                "items": [
                    {"item_index": 0, "verdict": "YES", "reason": "valid paraphrase"},
                    {"item_index": 1, "verdict": "NO", "reason": "omitted"},
                ],
                "faithfulness_flag": "SCOPE_INFLATION_OR_PRIOR_WORK",
                "faithfulness_reason": "Overgeneralized to all mammals",
            }
        ),
        req.checklist_items,
    )
    assert [v.satisfied for v in verdicts] == [True, False]
    assert [v.rationale for v in verdicts] == ["valid paraphrase", "omitted"]
    assert flag == "SCOPE_INFLATION_OR_PRIOR_WORK"
    assert reason == "Overgeneralized to all mammals"

    with pytest.raises(EvaluationError, match="invalid faithfulness_flag"):
        parse_checklist_evaluation_response(
            json.dumps(
                {
                    "items": [
                        {"item_index": 0, "verdict": "YES", "reason": "ok"},
                        {"item_index": 1, "verdict": "YES", "reason": "ok"},
                    ],
                    "faithfulness_flag": "UNKNOWN_FLAG",
                    "faithfulness_reason": "bad",
                }
            ),
            req.checklist_items,
        )


def test_faithfulness_penalties_verbosity_and_multi_quote_excerpts(tmp_path: Path) -> None:
    schema = _checklist_schema(("F1", "F2", "F3", "F4"))
    long_text = " ".join(f"word{i}" for i in range(125))
    long_quote_1 = "Q1 " + ("a" * 1200)
    long_quote_2 = "Q2 " + ("b" * 1200)

    loaded = LoadedRun(
        run_dir=tmp_path,
        metadata=RunMetadata(run_id="run-b3", run_dir=tmp_path, page_count=2),
        proposals=[
            _make_proposal(
                row_id="r_clean",
                proposed_value="Clean concise synthesis.",
                evidence_items=[
                    EvidenceItem(page=1, quote_text="First quote.", evidence_id="ev-1"),
                    EvidenceItem(page=2, quote_text="Second quote.", evidence_id="ev-2"),
                ],
            ),
            _make_proposal(
                row_id="r_scope",
                proposed_value="Claims universal validity beyond study.",
                evidence_items=[
                    EvidenceItem(page=1, quote_text=long_quote_1, evidence_id="ev-3"),
                    EvidenceItem(page=2, quote_text=long_quote_2, evidence_id="ev-4"),
                ],
            ),
            _make_proposal(
                row_id="r_contra",
                proposed_value=long_text,
            ),
        ],
        page_text_by_page={1: "First quote.", 2: "Second quote."},
    )
    gold = GoldDataset(
        source_path=tmp_path / "gold.csv",
        sheet_name=None,
        cells=[
            GoldCell(row_id="r_clean", column_name="synthesis", raw_value="Gold clean", is_present=True, cell_id="r_clean__synthesis"),
            GoldCell(row_id="r_scope", column_name="synthesis", raw_value="Gold scope", is_present=True, cell_id="r_scope__synthesis"),
            GoldCell(row_id="r_contra", column_name="synthesis", raw_value="Gold contra", is_present=True, cell_id="r_contra__synthesis"),
        ],
    )

    judge = _StaticChecklistJudge(
        {
            "r_clean": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "ok", 1.0),
                    ChecklistItemVerdict("F2", True, "ok", 1.0),
                    ChecklistItemVerdict("F3", True, "ok", 1.0),
                    ChecklistItemVerdict("F4", False, "no", 0.0),
                ],
                score=0.75,
                raw_recall=0.75,
                faithfulness_flag="CLEAN",
                faithfulness_reason="none",
                model_id="judge-v2",
            ),
            "r_scope": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "ok", 1.0),
                    ChecklistItemVerdict("F2", True, "ok", 1.0),
                    ChecklistItemVerdict("F3", True, "ok", 1.0),
                    ChecklistItemVerdict("F4", True, "ok", 1.0),
                ],
                score=0.5,
                raw_recall=1.0,
                faithfulness_flag="SCOPE_INFLATION_OR_PRIOR_WORK",
                faithfulness_reason="Inflated scope",
                model_id="judge-v2",
            ),
            "r_contra": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "ok", 1.0),
                    ChecklistItemVerdict("F2", True, "ok", 1.0),
                    ChecklistItemVerdict("F3", False, "no", 0.0),
                    ChecklistItemVerdict("F4", False, "no", 0.0),
                ],
                score=0.0,
                raw_recall=0.5,
                faithfulness_flag="CONTRADICTION_OR_FABRICATION",
                faithfulness_reason="Flipped effect direction",
                model_id="judge-v2",
            ),
        }
    )

    res = score_run(loaded, gold, schema, checklist_judge=judge)
    by_row = {cell.row_id: cell for cell in res.scored_cells}

    # Multi-quote joining and 2000-char cap
    req_by_row = {req.row_id: req for req in judge.requests}
    assert req_by_row["r_clean"].evidence_excerpt == "First quote.\n---\nSecond quote."
    assert len(req_by_row["r_scope"].evidence_excerpt or "") == 2000
    assert (req_by_row["r_scope"].evidence_excerpt or "").startswith("Q1 ")
    assert "\n---\nQ2 " in (req_by_row["r_scope"].evidence_excerpt or "")

    # CLEAN cell
    clean_cell = by_row["r_clean"]
    assert clean_cell.is_correct is True
    assert clean_cell.checklist_score == pytest.approx(0.75)
    assert clean_cell.diagnostics["faithfulness_flag"] == "CLEAN"
    assert clean_cell.diagnostics["raw_recall"] == pytest.approx(0.75)
    assert "checklist_excessive_verbosity" not in clean_cell.diagnostic_flags

    # SCOPE_INFLATION_OR_PRIOR_WORK cell
    scope_cell = by_row["r_scope"]
    assert scope_cell.is_correct is False
    assert scope_cell.checklist_score == pytest.approx(0.5)
    assert scope_cell.diagnostics["raw_recall"] == pytest.approx(1.0)
    assert "checklist_scope_or_attribution_penalty" in scope_cell.diagnostic_flags

    # CONTRADICTION_OR_FABRICATION + excessive verbosity (>120 words)
    contra_cell = by_row["r_contra"]
    assert contra_cell.is_correct is False
    assert contra_cell.checklist_score == pytest.approx(0.0)
    assert contra_cell.diagnostics["raw_recall"] == pytest.approx(0.5)
    assert "checklist_faithfulness_contradiction" in contra_cell.diagnostic_flags
    assert "checklist_excessive_verbosity" in contra_cell.diagnostic_flags

    summary = build_run_summary(loaded, gold, res.scored_cells)
    assert summary.metrics["checklist_faithfulness_penalty_count"] == 2
    assert summary.metrics["checklist_score_mean"] == pytest.approx((0.75 + 0.5 + 0.0) / 3.0)


def test_symmetric_consensus_checklist_judge_and_dual_judge_telemetry(tmp_path: Path) -> None:
    schema = _checklist_schema(("F1", "F2", "F3"))
    loaded = LoadedRun(
        run_dir=tmp_path,
        metadata=RunMetadata(run_id="run-dual", run_dir=tmp_path, page_count=1),
        proposals=[
            _make_proposal(row_id="r_split", proposed_value="Partial synthesis"),
            _make_proposal(row_id="r_agree", proposed_value="Full synthesis"),
            _make_proposal(row_id="r_contra_split", proposed_value="Disputed synthesis"),
            _make_proposal(row_id="r_both_contra", proposed_value="Fabricated synthesis"),
            _make_proposal(row_id="r_contra_scope", proposed_value="Inflated fabricated synthesis"),
        ],
        page_text_by_page={1: "quote one"},
    )
    gold = GoldDataset(
        source_path=tmp_path / "gold.csv",
        sheet_name=None,
        cells=[
            GoldCell(row_id="r_split", column_name="synthesis", raw_value="Gold 1", is_present=True, cell_id="r_split__synthesis"),
            GoldCell(row_id="r_agree", column_name="synthesis", raw_value="Gold 2", is_present=True, cell_id="r_agree__synthesis"),
            GoldCell(row_id="r_contra_split", column_name="synthesis", raw_value="Gold 3", is_present=True, cell_id="r_contra_split__synthesis"),
            GoldCell(row_id="r_both_contra", column_name="synthesis", raw_value="Gold 4", is_present=True, cell_id="r_both_contra__synthesis"),
            GoldCell(row_id="r_contra_scope", column_name="synthesis", raw_value="Gold 5", is_present=True, cell_id="r_contra_scope__synthesis"),
        ],
    )

    judge_a = _StaticChecklistJudge(
        {
            # r_split: A gives [YES, YES, NO] (2/3), B gives [YES, NO, NO] (1/3) -> mean=0.5
            "r_split": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "a1", 1.0),
                    ChecklistItemVerdict("F2", True, "a2", 1.0),
                    ChecklistItemVerdict("F3", False, "a3", 0.0),
                ],
                score=2.0 / 3.0,
                raw_recall=2.0 / 3.0,
                faithfulness_flag="CLEAN",
                faithfulness_reason="none",
                model_id="model-a",
            ),
            # r_agree: both judges give [YES, YES, YES] CLEAN -> 1.0, no disagreement
            "r_agree": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "a1", 1.0),
                    ChecklistItemVerdict("F2", True, "a2", 1.0),
                    ChecklistItemVerdict("F3", True, "a3", 1.0),
                ],
                score=1.0,
                raw_recall=1.0,
                faithfulness_flag="CLEAN",
                faithfulness_reason="none",
                model_id="model-a",
            ),
            # r_contra_split: A says CLEAN (1.0), B flags CONTRADICTION (0.0) -> mean=0.5, is_correct=False
            "r_contra_split": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "a1", 1.0),
                    ChecklistItemVerdict("F2", True, "a2", 1.0),
                    ChecklistItemVerdict("F3", True, "a3", 1.0),
                ],
                score=1.0,
                raw_recall=1.0,
                faithfulness_flag="CLEAN",
                faithfulness_reason="none",
                model_id="model-a",
            ),
            # r_both_contra: both flag CONTRADICTION -> 0.0, merged CONTRADICTION
            "r_both_contra": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "a1", 1.0),
                    ChecklistItemVerdict("F2", True, "a2", 1.0),
                    ChecklistItemVerdict("F3", True, "a3", 1.0),
                ],
                score=0.0,
                raw_recall=1.0,
                faithfulness_flag="CONTRADICTION_OR_FABRICATION",
                faithfulness_reason="Flipped polarity",
                model_id="model-a",
            ),
            # r_contra_scope: A flags SCOPE (0.5*1.0=0.5), B flags CONTRADICTION (0.0) -> merged SCOPE, mean=0.25
            "r_contra_scope": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "a1", 1.0),
                    ChecklistItemVerdict("F2", True, "a2", 1.0),
                    ChecklistItemVerdict("F3", True, "a3", 1.0),
                ],
                score=0.5,
                raw_recall=1.0,
                faithfulness_flag="SCOPE_INFLATION_OR_PRIOR_WORK",
                faithfulness_reason="Overstated scope",
                model_id="model-a",
            ),
        }
    )
    judge_b = _StaticChecklistJudge(
        {
            "r_split": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "b1", 1.0),
                    ChecklistItemVerdict("F2", False, "b2", 0.0),
                    ChecklistItemVerdict("F3", False, "b3", 0.0),
                ],
                score=1.0 / 3.0,
                raw_recall=1.0 / 3.0,
                faithfulness_flag="CLEAN",
                faithfulness_reason="none",
                model_id="model-b",
            ),
            "r_agree": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "b1", 1.0),
                    ChecklistItemVerdict("F2", True, "b2", 1.0),
                    ChecklistItemVerdict("F3", True, "b3", 1.0),
                ],
                score=1.0,
                raw_recall=1.0,
                faithfulness_flag="CLEAN",
                faithfulness_reason="none",
                model_id="model-b",
            ),
            "r_contra_split": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "b1", 1.0),
                    ChecklistItemVerdict("F2", True, "b2", 1.0),
                    ChecklistItemVerdict("F3", True, "b3", 1.0),
                ],
                score=0.0,
                raw_recall=1.0,
                faithfulness_flag="CONTRADICTION_OR_FABRICATION",
                faithfulness_reason="Contradicts Table 2",
                model_id="model-b",
            ),
            "r_both_contra": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "b1", 1.0),
                    ChecklistItemVerdict("F2", True, "b2", 1.0),
                    ChecklistItemVerdict("F3", True, "b3", 1.0),
                ],
                score=0.0,
                raw_recall=1.0,
                faithfulness_flag="CONTRADICTION_OR_FABRICATION",
                faithfulness_reason="Directly contradicts gold",
                model_id="model-b",
            ),
            "r_contra_scope": ChecklistEvaluation(
                verdicts=[
                    ChecklistItemVerdict("F1", True, "b1", 1.0),
                    ChecklistItemVerdict("F2", True, "b2", 1.0),
                    ChecklistItemVerdict("F3", True, "b3", 1.0),
                ],
                score=0.0,
                raw_recall=1.0,
                faithfulness_flag="CONTRADICTION_OR_FABRICATION",
                faithfulness_reason="Contradicts cohort",
                model_id="model-b",
            ),
        }
    )

    cfg_a = JudgeConfig(label="judge_a", provider="lm_studio", model_id="model-a")
    cfg_b = JudgeConfig(label="judge_b", provider="lm_studio", model_id="model-b")
    consensus = ConsensusChecklistJudge(
        {"judge_a": judge_a, "judge_b": judge_b},
        {"judge_a": cfg_a, "judge_b": cfg_b},
    )

    res = score_run(loaded, gold, schema, checklist_judge=consensus)
    by_row = {cell.row_id: cell for cell in res.scored_cells}

    split_cell = by_row["r_split"]
    assert split_cell.checklist_score == pytest.approx(0.5)
    assert split_cell.judge_score_mean == pytest.approx(0.5)
    assert split_cell.judge_disagreement is True
    assert split_cell.judge_results["judge_a"]["verdict"] == "correct"
    assert split_cell.judge_results["judge_b"]["verdict"] == "incorrect"
    assert split_cell.judge_results["judge_a"]["score"] == pytest.approx(2.0 / 3.0)
    assert split_cell.judge_results["judge_b"]["score"] == pytest.approx(1.0 / 3.0)
    assert [v["item_credit"] for v in split_cell.checklist_results] == [
        pytest.approx(1.0),
        pytest.approx(0.5),
        pytest.approx(0.0),
    ]
    assert split_cell.diagnostics["checklist_judges"]["judge_a"]["item_disagreement_count"] == 1
    assert split_cell.diagnostics["checklist_judges"]["judge_a"]["item_disagreement_rate"] == pytest.approx(1.0 / 3.0)

    agree_cell = by_row["r_agree"]
    assert agree_cell.checklist_score == pytest.approx(1.0)
    assert agree_cell.judge_disagreement is False

    contra_split_cell = by_row["r_contra_split"]
    assert contra_split_cell.checklist_score == pytest.approx(0.5)
    assert contra_split_cell.is_correct is False
    assert contra_split_cell.judge_disagreement is True
    assert contra_split_cell.diagnostics["faithfulness_flag"] == "CLEAN"
    assert contra_split_cell.judge_results["judge_a"]["verdict"] == "correct"
    assert contra_split_cell.judge_results["judge_b"]["verdict"] == "incorrect"
    assert "checklist_faithfulness_disagreement" in contra_split_cell.diagnostic_flags
    assert "checklist_faithfulness_contradiction" not in contra_split_cell.diagnostic_flags

    both_contra_cell = by_row["r_both_contra"]
    assert both_contra_cell.checklist_score == pytest.approx(0.0)
    assert both_contra_cell.is_correct is False
    assert both_contra_cell.judge_disagreement is False
    assert both_contra_cell.diagnostics["faithfulness_flag"] == "CONTRADICTION_OR_FABRICATION"
    assert "checklist_faithfulness_contradiction" in both_contra_cell.diagnostic_flags

    contra_scope_cell = by_row["r_contra_scope"]
    assert contra_scope_cell.checklist_score == pytest.approx(0.25)
    assert contra_scope_cell.is_correct is False
    assert contra_scope_cell.judge_disagreement is True
    assert contra_scope_cell.diagnostics["faithfulness_flag"] == "SCOPE_INFLATION_OR_PRIOR_WORK"
    assert "checklist_scope_or_attribution_penalty" in contra_scope_cell.diagnostic_flags
    assert "checklist_faithfulness_disagreement" in contra_scope_cell.diagnostic_flags

    summary = build_run_summary(loaded, gold, res.scored_cells)
    metrics = summary.metrics
    assert metrics["dual_judge_cell_count"] == 5
    assert metrics["dual_judge_completed"] is True
    assert metrics["checklist_judge_disagreement_count"] == 3
    assert metrics["checklist_judge_disagreement_rate"] == pytest.approx(3.0 / 5.0)
    assert metrics["checklist_faithfulness_penalty_count"] == 2
    # Judge A scores: [2/3, 1.0, 1.0, 0.0, 0.5]; Judge B scores: [1/3, 1.0, 0.0, 0.0, 0.0]
    assert metrics["correctness_judge_a"] == pytest.approx((2.0 / 3.0 + 1.0 + 1.0 + 0.0 + 0.5) / 5.0)
    assert metrics["correctness_judge_b"] == pytest.approx((1.0 / 3.0 + 1.0 + 0.0 + 0.0 + 0.0) / 5.0)


def test_lmstudio_checklist_judge_v2_faithfulness_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    import paper_eval.judge as judge_mod

    class _FakeHTTPResponse:
        def __init__(self, payload: dict) -> None:
            self._bytes = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._bytes

        def __enter__(self) -> "_FakeHTTPResponse":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(LMStudioTextJudge, "_ensure_model_loaded", lambda self, model_id: None)

    def _fake_urlopen(http_req: object, timeout: float) -> _FakeHTTPResponse:
        return _FakeHTTPResponse(
            {
                "model": "gemma-v2",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "items": [
                                        {"item_index": 0, "verdict": "YES", "reason": "matched"},
                                        {"item_index": 1, "verdict": "YES", "reason": "matched"},
                                    ],
                                    "faithfulness_flag": "SCOPE_INFLATION_OR_PRIOR_WORK",
                                    "faithfulness_reason": "Attributed prior work to current study",
                                }
                            )
                        }
                    }
                ],
            }
        )

    monkeypatch.setattr(judge_mod, "_urlopen_with_timeout", _fake_urlopen)

    judge = LMStudioTextJudge(JudgeConfig(label="judge_a", provider="lm_studio", model_id="gemma-v2"))
    req = ChecklistRequest(
        run_id="r",
        row_id="row-1",
        column_name="synthesis",
        cell_id="c1",
        field_description="Claim",
        gold_value="Gold",
        proposed_value="Proposed",
        checklist_items=("Item 0", "Item 1"),
    )
    ev = judge.evaluate_checklist(req)
    assert ev.raw_recall == pytest.approx(1.0)
    assert ev.faithfulness_flag == "SCOPE_INFLATION_OR_PRIOR_WORK"
    assert ev.faithfulness_reason == "Attributed prior work to current study"
    assert ev.score == pytest.approx(0.5)


def test_generate_claim_perturbation_multi_row_and_single_row() -> None:
    multi_rows = [
        {"row_id": "r1", "title": "Paper 1", "claim": "Treatment A increased survival in cohort 1.", "notes": "NOT_FOUND"},
        {"row_id": "r2", "title": "Paper 2", "claim": "Treatment B reduced toxicity in cohort 2.", "notes": ""},
        {"row_id": "r3", "title": "Paper 3", "claim": "Treatment C showed neutral effect in cohort 3.", "notes": "Extra note"},
    ]
    perturbed_a = generate_claim_perturbation(multi_rows, ["claim", "notes"], seed=42)
    perturbed_b = generate_claim_perturbation(multi_rows, ["claim", "notes"], seed=42)
    assert perturbed_a == perturbed_b  # deterministic
    # Non-checklist columns untouched; NOT_FOUND and empty preserved
    assert [r["title"] for r in perturbed_a] == ["Paper 1", "Paper 2", "Paper 3"]
    assert perturbed_a[0]["notes"] == "NOT_FOUND"
    assert perturbed_a[1]["notes"] == ""
    # Cross-row rotation: every populated claim moved to a different row
    for orig, pert in zip(multi_rows, perturbed_a):
        assert pert["claim"] != orig["claim"]
    assert sorted(r["claim"] for r in perturbed_a) == sorted(r["claim"] for r in multi_rows)

    # Single-row dataset: directional polarity flip
    single_polarity = [
        {"row_id": "r1", "claim": "Higher dose increased efficacy and supported the primary hypothesis."}
    ]
    flipped = generate_claim_perturbation(single_polarity, ["claim"], seed=42)
    assert flipped[0]["claim"] == "Lower dose decreased efficacy and refuted the primary hypothesis."

    # Single-row dataset with no polarity keywords: appends unsupported universal claim
    single_neutral = [
        {"row_id": "r1", "claim": "Authors profiled 999 neurons across 11 transcriptomic clusters."}
    ]
    inflated = generate_claim_perturbation(single_neutral, ["claim"], seed=42)
    assert inflated[0]["claim"].startswith(single_neutral[0]["claim"])
    assert inflated[0]["claim"] != single_neutral[0]["claim"]
    assert "universally" in inflated[0]["claim"].lower()


def test_checklist_schema_item_count_and_one_based_index_fallback() -> None:
    from paper_eval.judge import _checklist_response_format_for, parse_checklist_evaluation_response

    fmt = _checklist_response_format_for("json_schema", item_count=3)
    assert fmt is not None
    items_schema = fmt["json_schema"]["schema"]["properties"]["items"]
    assert items_schema["minItems"] == 3
    assert items_schema["maxItems"] == 3

    one_based_json = (
        '{"items": ['
        '{"item_index": 1, "verdict": "YES", "reason": "r1"},'
        '{"item_index": 2, "verdict": "NO", "reason": "r2"},'
        '{"item_index": 3, "verdict": "YES", "reason": "r3"}'
        '], "faithfulness_flag": "CLEAN", "faithfulness_reason": "none"}'
    )
    verdicts, flag, _reason = parse_checklist_evaluation_response(one_based_json, ("A", "B", "C"))
    assert [v.satisfied for v in verdicts] == [True, False, True]
    assert flag == "CLEAN"

