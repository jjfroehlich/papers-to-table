from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from paper_eval.aggregate import build_run_summary
from paper_eval.cli import main as eval_cli_main
from paper_eval.consensus import consensus_verdict
from paper_eval.contracts import (
    EvidenceItem,
    GoldCell,
    GoldDataset,
    LoadedRun,
    ProposalRecord,
    RunMetadata,
)
from paper_eval.controls import (
    generate_numeric_perturbation,
    generate_within_paper_distractor,
)
from paper_eval.errors import ContractError
from paper_eval.judge import (
    ChecklistEvaluation,
    ChecklistItemVerdict,
    ChecklistRequest,
    build_checklist_prompt,
    parse_checklist_response,
)
from paper_eval.normalize import (
    CANONICAL_CLAIM_VERDICT_ALIASES,
    is_abstained_proposal,
    is_not_found_sentinel,
)
from paper_eval.run_loader import load_run
from paper_eval.schema_loader import load_schema
from paper_eval.score import score_run


class _MockChecklistJudge:
    def __init__(self, responses: dict[str, list[bool]]) -> None:
        self._responses = responses
        self.requests: list[ChecklistRequest] = []

    def evaluate_checklist(self, request: ChecklistRequest) -> ChecklistEvaluation:
        self.requests.append(request)
        flags = self._responses[request.row_id or ""]
        verdicts = [
            ChecklistItemVerdict(item=item, satisfied=flag, rationale="ok" if flag else "missing")
            for item, flag in zip(request.checklist_items, flags)
        ]
        score = sum(1 for v in verdicts if v.satisfied) / len(verdicts)
        return ChecklistEvaluation(verdicts=verdicts, score=score, model_id="mock-checklist-judge")


def _make_proposal(
    *,
    row_id: str,
    column_name: str,
    proposed_value: object,
    proposal_status: str = "value_proposed",
    field_type: str | None = None,
    quote_text: str | None = "exact supporting quote",
    page: int = 1,
) -> ProposalRecord:
    evidence_items = (
        [EvidenceItem(page=page, quote_text=quote_text, evidence_id="ev-1")]
        if quote_text is not None
        else []
    )
    return ProposalRecord(
        run_id="run-v2",
        row_id=row_id,
        column_name=column_name,
        cell_id=f"{row_id}__{column_name}",
        proposed_value=proposed_value,
        proposal_status=proposal_status,
        evidence_status="direct_strong" if evidence_items else "missing",
        review_bucket="review",
        field_type=field_type,
        evidence_items=evidence_items,
    )


def test_consensus_verdict_single_judge_and_two_distinct_judges() -> None:
    single = {"judge_a": {"resolved_model_id": "qwen-27b", "verdict": "correct"}}
    assert consensus_verdict(single) == "correct"
    assert consensus_verdict(single, truncated=True) == "unresolved"

    two_distinct_agree = {
        "judge_a": {"resolved_model_id": "qwen-27b", "verdict": "incorrect"},
        "judge_b": {"resolved_model_id": "gemma-26b", "verdict": "incorrect"},
    }
    assert consensus_verdict(two_distinct_agree) == "incorrect"

    two_distinct_disagree = {
        "judge_a": {"resolved_model_id": "qwen-27b", "verdict": "correct"},
        "judge_b": {"resolved_model_id": "gemma-26b", "verdict": "incorrect"},
    }
    assert consensus_verdict(two_distinct_disagree) == "unresolved"

    two_same_model = {
        "judge_a": {"resolved_model_id": "qwen-27b", "verdict": "correct"},
        "judge_b": {"resolved_model_id": "qwen-27b", "verdict": "correct"},
    }
    assert consensus_verdict(two_same_model) == "unresolved"


def test_schema_loader_parses_and_validates_v2_fields(tmp_path: Path) -> None:
    schema_path = tmp_path / "schema.json"
    schema_path.write_text(
        json.dumps(
            {
                "columns": {
                    "sample_size": {
                        "field_type": "numeric",
                        "complexity_tier": "L1",
                        "grading_mode": "deterministic",
                    },
                    "claim_verdict": {
                        "field_type": "categorical",
                        "complexity_tier": "L4a",
                        "grading_mode": "deterministic",
                        "aliases": CANONICAL_CLAIM_VERDICT_ALIASES,
                    },
                    "justification": {
                        "field_type": "text",
                        "complexity_tier": "L4b",
                        "grading_mode": "atomic_checklist",
                        "checklist_items": [
                            "States primary outcome direction",
                            "Cites sample size or cohort",
                            "Notes key limitation",
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    schema = load_schema(schema_path)
    assert schema.column("sample_size").complexity_tier == "L1"
    assert schema.column("sample_size").grading_mode == "deterministic"
    assert schema.column("justification").complexity_tier == "L4b"
    assert schema.column("justification").grading_mode == "atomic_checklist"
    assert len(schema.column("justification").checklist_items) == 3

    bad_tier = tmp_path / "bad_tier.json"
    bad_tier.write_text(
        json.dumps({"columns": {"col": {"complexity_tier": "L9"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ContractError, match="Unsupported complexity_tier"):
        load_schema(bad_tier)

    bad_checklist = tmp_path / "bad_checklist.json"
    bad_checklist.write_text(
        json.dumps({"columns": {"col": {"field_type": "text", "grading_mode": "atomic_checklist"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ContractError, match="checklist_items"):
        load_schema(bad_checklist)


def test_not_found_abstention_and_reviewer_metrics(tmp_path: Path) -> None:
    assert is_not_found_sentinel("NOT_FOUND")
    assert is_not_found_sentinel(" not found ")
    assert not is_not_found_sentinel("")
    assert is_abstained_proposal(None, "unresolved")
    assert is_abstained_proposal("NOT_FOUND", "value_proposed")
    assert not is_abstained_proposal("42", "value_proposed")

    schema_path = tmp_path / "schema.json"
    schema_path.write_text(
        json.dumps(
            {
                "columns": {
                    "n_patients": {
                        "field_type": "numeric",
                        "complexity_tier": "L1",
                        "grading_mode": "deterministic",
                    },
                    "subgroup_age": {
                        "field_type": "numeric",
                        "complexity_tier": "L2",
                        "grading_mode": "deterministic",
                    },
                    "justification": {
                        "field_type": "text",
                        "complexity_tier": "L4b",
                        "grading_mode": "atomic_checklist",
                        "checklist_items": [
                            "States effect direction",
                            "Cites cohort",
                            "Mentions p-value",
                            "Mentions limitation",
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    schema = load_schema(schema_path)

    loaded_run = LoadedRun(
        run_dir=tmp_path,
        metadata=RunMetadata(run_id="run-v2", run_dir=tmp_path, page_count=1, run_duration_seconds=120.0),
        proposals=[
            # L1 correct & anchored
            _make_proposal(row_id="r1", column_name="n_patients", proposed_value="100", field_type="numeric"),
            # L1 false abstention on real value
            _make_proposal(row_id="r2", column_name="n_patients", proposed_value="", proposal_status="unresolved", field_type="numeric", quote_text=None),
            # L2 gold=NOT_FOUND, model abstained -> true positive NOT_FOUND
            _make_proposal(row_id="r1", column_name="subgroup_age", proposed_value="NOT_FOUND", proposal_status="unresolved", field_type="numeric", quote_text=None),
            # L2 gold=NOT_FOUND, model hallucinated -> false answer on NOT_FOUND
            _make_proposal(row_id="r2", column_name="subgroup_age", proposed_value="55", proposal_status="value_proposed", field_type="numeric"),
            # L4b atomic checklist: 3/4 satisfied -> 0.75 -> correct
            _make_proposal(row_id="r1", column_name="justification", proposed_value="Increased survival in cohort A (p=0.01).", field_type="text"),
        ],
        page_text_by_page={1: "exact supporting quote appears here in the paper."},
    )
    gold = GoldDataset(
        source_path=tmp_path / "gold.csv",
        sheet_name=None,
        cells=[
            GoldCell(row_id="r1", column_name="n_patients", raw_value="100", is_present=True, cell_id="r1__n_patients"),
            GoldCell(row_id="r2", column_name="n_patients", raw_value="200", is_present=True, cell_id="r2__n_patients"),
            GoldCell(row_id="r1", column_name="subgroup_age", raw_value="NOT_FOUND", is_present=True, cell_id="r1__subgroup_age"),
            GoldCell(row_id="r2", column_name="subgroup_age", raw_value="NOT_FOUND", is_present=True, cell_id="r2__subgroup_age"),
            GoldCell(row_id="r1", column_name="justification", raw_value="Cohort A showed improved survival.", is_present=True, cell_id="r1__justification"),
        ],
    )
    checklist_judge = _MockChecklistJudge({"r1": [True, True, True, False]})
    result = score_run(loaded_run, gold, schema, checklist_judge=checklist_judge)
    summary = build_run_summary(loaded_run, gold, result.scored_cells)
    metrics = summary.metrics

    assert "scoring_policy_version" not in metrics
    assert metrics["not_found_cell_count"] == 2
    assert metrics["not_found_recall"] == pytest.approx(0.5)
    assert metrics["not_found_precision"] == pytest.approx(0.5)  # 1 TP, 1 FP (r2 n_patients abstained)
    assert metrics["not_found_f1"] == pytest.approx(0.5)
    assert metrics["false_answer_rate_on_not_found"] == pytest.approx(0.5)

    # Non-NOT_FOUND scored cells: r1 n_patients (answered, correct), r2 n_patients (abstained), r1 justification (answered, correct)
    assert metrics["selective_precision"] == pytest.approx(1.0)
    assert metrics["abstention_rate"] == pytest.approx(1.0 / 3.0)
    assert metrics["checklist_score_mean"] == pytest.approx(0.75)
    assert metrics["accuracy_by_complexity_tier"]["L1"]["accuracy"] == pytest.approx(0.5)
    assert metrics["accuracy_by_complexity_tier"]["L2"]["accuracy"] == pytest.approx(0.5)
    assert metrics["accuracy_by_complexity_tier"]["L4b"]["accuracy"] == pytest.approx(0.75)
    assert metrics["accuracy_by_complexity_tier"]["L4b"]["binary_accuracy"] == pytest.approx(1.0)
    # 2 correct & anchored cells (r1 n_patients + r1 justification) in 120s (2.0 min) -> 1.0 cells/min
    assert metrics["correct_grounded_cells_per_minute"] == pytest.approx(1.0)


def test_checklist_prompt_and_parser_roundtrip() -> None:
    req = ChecklistRequest(
        run_id="r",
        row_id="row-1",
        column_name="summary",
        cell_id="c1",
        field_description="Synthesis",
        gold_value="Gold text",
        proposed_value="Proposed text",
        checklist_items=("Item A", "Item B"),
    )
    messages = build_checklist_prompt(req)
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    verdicts = parse_checklist_response(
        '{"items": [{"index": 0, "verdict": "YES", "rationale": "present"}, {"index": 1, "verdict": "NO", "rationale": "absent"}]}',
        req.checklist_items,
    )
    assert [v.satisfied for v in verdicts] == [True, False]


def test_run_loader_ingests_run_duration_from_run_stats(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-dur"
    (run_dir / "proposals").mkdir(parents=True)
    (run_dir / "diagnostics").mkdir(parents=True)
    (run_dir / "run.json").write_text(
        json.dumps({"artifact_schema_version": "main_run_bundle", "run_id": "run-dur"}),
        encoding="utf-8",
    )
    (run_dir / "proposals" / "proposals.jsonl").write_text("", encoding="utf-8")
    (run_dir / "diagnostics" / "run_stats.json").write_text(
        json.dumps({"timings": {"total_ms": 90000}}),
        encoding="utf-8",
    )
    loaded = load_run(run_dir)
    assert loaded.metadata.run_duration_seconds == pytest.approx(90.0)


def test_harder_negative_controls_and_cli(tmp_path: Path) -> None:
    rows = [
        {"row_id": "r1", "Title": "Paper 1", "col_a": "45.3%", "col_b": "120 mg/dL", "col_c": "NOT_FOUND"},
        {"row_id": "r2", "Title": "Paper 2", "col_a": "10", "col_b": "20", "col_c": "30"},
    ]
    distracted = generate_within_paper_distractor(rows, ["col_a", "col_b", "col_c"], seed=7)
    assert distracted[0]["Title"] == "Paper 1"
    assert distracted[0]["col_c"] == "NOT_FOUND"
    assert distracted[0]["col_a"] == "120 mg/dL"
    assert distracted[0]["col_b"] == "45.3%"
    assert distracted[1]["col_a"] != "10"

    perturbed = generate_numeric_perturbation(rows, ["col_a", "col_b", "col_c"], seed=7)
    assert perturbed[0]["col_a"].endswith("%")
    assert perturbed[0]["col_a"] != "45.3%"
    assert perturbed[0]["col_b"].endswith(" mg/dL")
    assert perturbed[0]["col_b"] != "120 mg/dL"
    assert perturbed[0]["col_c"] == "NOT_FOUND"

    gold_csv = tmp_path / "gold.csv"
    with gold_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["row_id", "Title", "col_a", "col_b", "col_c"])
        writer.writeheader()
        writer.writerows(rows)

    out_dir = tmp_path / "controls_out"
    rc = eval_cli_main(
        [
            "generate-controls",
            "--gold",
            str(gold_csv),
            "--output-dir",
            str(out_dir),
            "--kind",
            "all",
            "--seed",
            "11",
        ]
    )
    assert rc == 0
    assert (out_dir / "within_paper_distractor.csv").exists()
    assert (out_dir / "numeric_perturbation.csv").exists()
    manifest = json.loads((out_dir / "controls_manifest.json").read_text(encoding="utf-8"))
    assert manifest["row_count"] == 2
    assert "Title" not in manifest["scored_columns"]


def test_lmstudio_checklist_judge_and_consensus(monkeypatch: pytest.MonkeyPatch) -> None:
    from paper_eval.contracts import JudgeConfig
    from paper_eval.errors import EvaluationError
    from paper_eval.judge import ConsensusChecklistJudge, LMStudioTextJudge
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
    responses_by_model = {
        "model-alpha": {
            "model": "model-alpha-resolved",
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "items": [
                                    {"index": 0, "verdict": "YES", "rationale": "alpha item 0"},
                                    {"index": 1, "verdict": "YES", "rationale": "alpha item 1"},
                                ]
                            }
                        )
                    }
                }
            ],
        },
        "model-beta": {
            "model": "model-beta-resolved",
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "items": [
                                    {"index": 0, "verdict": "YES", "rationale": "beta item 0"},
                                    {"index": 1, "verdict": "NO", "rationale": "beta item 1"},
                                ]
                            }
                        )
                    }
                }
            ],
        },
    }

    def _fake_urlopen(http_req: object, timeout: float) -> _FakeHTTPResponse:
        body = json.loads(getattr(http_req, "data").decode("utf-8"))
        assert "response_format" in body
        return _FakeHTTPResponse(responses_by_model[body["model"]])

    monkeypatch.setattr(judge_mod, "_urlopen_with_timeout", _fake_urlopen)

    req = ChecklistRequest(
        run_id="r",
        row_id="row-1",
        column_name="summary",
        cell_id="c1",
        field_description="Synthesis",
        gold_value="Gold text",
        proposed_value="Proposed text",
        checklist_items=("Item 0", "Item 1"),
    )
    cfg_a = JudgeConfig(label="judge_a", provider="lm_studio", model_id="model-alpha")
    cfg_b = JudgeConfig(label="judge_b", provider="lm_studio", model_id="model-beta")
    judge_a = LMStudioTextJudge(cfg_a)
    judge_b = LMStudioTextJudge(cfg_b)

    single = ConsensusChecklistJudge({"judge_a": judge_a}, {"judge_a": cfg_a})
    ev_single = single.evaluate_checklist(req)
    assert ev_single.score == pytest.approx(1.0)
    assert ev_single.model_id == "model-alpha-resolved"

    dual = ConsensusChecklistJudge(
        {"judge_a": judge_a, "judge_b": judge_b},
        {"judge_a": cfg_a, "judge_b": cfg_b},
    )
    ev_dual = dual.evaluate_checklist(req)
    assert [v.item_credit for v in ev_dual.verdicts] == [pytest.approx(1.0), pytest.approx(0.5)]
    assert [v.satisfied for v in ev_dual.verdicts] == [True, True]
    assert ev_dual.score == pytest.approx(0.75)
    assert ev_dual.item_disagreement_count == 1
    assert ev_dual.item_disagreement_rate == pytest.approx(0.5)
    assert "model-alpha-resolved+model-beta-resolved" == ev_dual.model_id

    cfg_dup = JudgeConfig(label="judge_b", provider="lm_studio", model_id="model-alpha")
    dup = ConsensusChecklistJudge(
        {"judge_a": judge_a, "judge_b": LMStudioTextJudge(cfg_dup)},
        {"judge_a": cfg_a, "judge_b": cfg_dup},
    )
    with pytest.raises(EvaluationError, match="distinct judge model IDs"):
        dup.evaluate_checklist(req)


def test_cli_exclude_column_and_deterministic_text_policy(tmp_path: Path) -> None:
    filled_csv = tmp_path / "filled.csv"
    filled_csv.write_text(
        "row_id,row_index,acc_id,synthesis_claim\nr1,0,GSE131094,Some synthesis text\n",
        encoding="utf-8",
    )
    gold_csv = tmp_path / "gold.csv"
    gold_csv.write_text(
        "row_id,row_index,acc_id,synthesis_claim\nr1,0,GSE131094,Gold synthesis\n",
        encoding="utf-8",
    )
    eval_schema_path = tmp_path / "eval_schema.json"
    eval_schema_path.write_text(
        json.dumps(
            {
                "excluded_columns": ["row_id", "row_index"],
                "columns": {
                    "acc_id": {"field_type": "text", "complexity_tier": "L1", "grading_mode": "deterministic"},
                    "synthesis_claim": {
                        "field_type": "text",
                        "complexity_tier": "L4b",
                        "grading_mode": "atomic_checklist",
                        "checklist_items": ["Item 1", "Item 2"],
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "eval_out"
    rc = eval_cli_main(
        [
            "evaluate",
            "--external-result",
            str(filled_csv),
            "--gold",
            str(gold_csv),
            "--schema",
            str(eval_schema_path),
            "--out",
            str(out_dir),
            "--text-scoring-policy",
            "deterministic",
            "--exclude-column",
            "synthesis_claim",
        ]
    )
    assert rc == 0
    summary_file = next(out_dir.rglob("run_summary.json"))
    summary = json.loads(summary_file.read_text(encoding="utf-8"))
    assert summary["metrics"]["content_correctness"] == pytest.approx(1.0)
    assert summary["metrics"]["scored_cell_count"] == 1


def test_stage1_ceiling_free_normalizers_multi_value_and_cell_checklists(tmp_path: Path) -> None:
    from paper_eval.compare_structured import compare_multi_value, compare_numeric
    from paper_eval.contracts import ColumnSchema, EvaluatorSchema, NumericTolerance
    from paper_eval.normalize import normalize_deterministic_text, normalize_numeric

    # 1. Deterministic text aliases & Figure prefix canonicalization
    assert normalize_deterministic_text("Figure 2A") == "fig 2a"
    assert normalize_deterministic_text("Fig. 2a") == "fig 2a"
    assert (
        normalize_deterministic_text("GEO: GSE131094", aliases={"GEO: GSE131094": "GSE131094"})
        == "gse131094"
    )

    # 2. Numeric units, percent, scale words, and point-estimate dispersion
    assert normalize_numeric("60.4%").center == pytest.approx(60.4)
    iv = normalize_numeric("1.0-1.5 mm")
    assert (iv.lower, iv.upper) == (pytest.approx(1.0), pytest.approx(1.5))
    assert normalize_numeric("11.3 million").center == pytest.approx(11_300_000.0)
    assert normalize_numeric("48.7 ± 13.9 years").center == pytest.approx(48.7)
    assert normalize_numeric("48 (IQR, 35-61)").center == pytest.approx(48.0)
    assert compare_numeric("185", "185 mAh/g", tolerance=NumericTolerance()).is_correct
    assert compare_numeric("840", "840 MPa", tolerance=NumericTolerance()).is_correct

    # 3. Order-insensitive multi_value sets (categorical, text, numeric)
    assert compare_multi_value(
        "mouse, human",
        "human and mouse",
        field_type="categorical",
        allowed_values=["human", "mouse"],
    ).is_correct
    assert compare_multi_value(
        "HepG2, GP5d, RPE1",
        "GP5d; HepG2; hTERT-RPE1",
        field_type="text",
        aliases={"hTERT-RPE1": "RPE1"},
    ).is_correct
    assert compare_multi_value(
        "10; 16",
        "16 µm, 10 µm",
        field_type="numeric",
        tolerance=NumericTolerance(),
    ).is_correct

    # 4. End-to-end score_run with text deterministic aliases, multi_value, and per-row cell_checklists
    schema_path = tmp_path / "schema_s1.json"
    schema_path.write_text(
        json.dumps(
            {
                "columns": {
                    "fig_panel": {
                        "field_type": "text",
                        "complexity_tier": "L2",
                        "grading_mode": "deterministic",
                    },
                    "cell_lines": {
                        "field_type": "text",
                        "complexity_tier": "L2",
                        "grading_mode": "deterministic",
                        "multi_value": True,
                        "aliases": {"hTERT-RPE1": "RPE1"},
                    },
                    "finding": {
                        "field_type": "text",
                        "complexity_tier": "L4b",
                        "grading_mode": "atomic_checklist",
                        "cell_checklists": {
                            "r1": ["Mentions 999 neurons", "Mentions 11 clusters"],
                        },
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    schema = load_schema(schema_path)
    loaded = LoadedRun(
        run_dir=tmp_path,
        metadata=RunMetadata(run_id="r-s1", run_dir=tmp_path, page_count=1),
        proposals=[
            _make_proposal(row_id="r1", column_name="fig_panel", proposed_value="Figure 2A"),
            _make_proposal(row_id="r1", column_name="cell_lines", proposed_value="GP5d; hTERT-RPE1 and HepG2"),
            _make_proposal(row_id="r1", column_name="finding", proposed_value="Profiled 999 neurons across 11 clusters."),
        ],
        page_text_by_page={1: "exact supporting quote"},
    )
    gold = GoldDataset(
        source_path=tmp_path / "g.csv",
        sheet_name=None,
        cells=[
            GoldCell(row_id="r1", column_name="fig_panel", raw_value="Fig. 2a", is_present=True, cell_id="r1__fig_panel"),
            GoldCell(row_id="r1", column_name="cell_lines", raw_value="HepG2, GP5d, RPE1", is_present=True, cell_id="r1__cell_lines"),
            GoldCell(row_id="r1", column_name="finding", raw_value="Gold text", is_present=True, cell_id="r1__finding"),
        ],
    )
    mock_cj = _MockChecklistJudge({"r1": [True, True]})
    res = score_run(loaded, gold, schema, checklist_judge=mock_cj)
    assert all(c.is_correct is True for c in res.scored_cells)
    assert mock_cj.requests[0].checklist_items == ("Mentions 999 neurons", "Mentions 11 clusters")

    # 5. Internal 'and' inside multi_value phrases + L4a 'not_found' categorical alias matching
    mv_hnscc = compare_multi_value(
        "human HNSCC, human lymph node",
        "human head and neck squamous cell carcinoma, human lymph node",
        field_type="text",
        aliases={"human head and neck squamous cell carcinoma": "human HNSCC"},
    )
    assert mv_hnscc.is_correct

    schema_l4a = EvaluatorSchema(
        columns={
            "verdict": ColumnSchema(
                name="verdict",
                field_type="categorical",
                allowed_values=["supported", "contradicted", "not_found"],
                aliases={"unsupported": "not_found", "no evidence": "not_found"},
                complexity_tier="L4a",
                grading_mode="deterministic",
            )
        }
    )
    loaded_l4a = LoadedRun(
        run_dir=tmp_path,
        metadata=RunMetadata(run_id="r-l4a", run_dir=tmp_path, page_count=1),
        proposals=[_make_proposal(row_id="r1", column_name="verdict", proposed_value="unsupported")],
        page_text_by_page={1: "quote"},
    )
    gold_l4a = GoldDataset(
        source_path=tmp_path / "g2.csv",
        sheet_name=None,
        cells=[GoldCell(row_id="r1", column_name="verdict", raw_value="not_found", is_present=True, cell_id="r1__verdict")],
    )
    res_l4a = score_run(loaded_l4a, gold_l4a, schema_l4a)
    assert res_l4a.scored_cells[0].is_correct is True
    assert res_l4a.scored_cells[0].is_gold_not_found is False
    assert res_l4a.scored_cells[0].comparison_kind == "categorical"

    # Abstaining on an L4a categorical verdict must score False (no free credit from null)
    loaded_l4a_abstained = LoadedRun(
        run_dir=tmp_path,
        metadata=RunMetadata(run_id="r-l4a-abs", run_dir=tmp_path, page_count=1),
        proposals=[
            _make_proposal(
                row_id="r1",
                column_name="verdict",
                proposed_value=None,
                proposal_status="unresolved",
                quote_text=None,
            )
        ],
        page_text_by_page={1: "quote"},
    )
    res_l4a_abs = score_run(loaded_l4a_abstained, gold_l4a, schema_l4a)
    assert res_l4a_abs.scored_cells[0].is_correct is False


def test_clean_modernization_symbols_ranges_external_abstention_and_fractional_checklist(tmp_path: Path) -> None:
    from paper_eval.compare_structured import compare_categorical, compare_multi_value
    from paper_eval.contracts import ColumnSchema, EvaluatorSchema
    from paper_eval.external_loader import load_external_result

    # 1. Symbol-only tokens (+, -, +/-) and Unicode Greek letters never collapse to empty string
    assert compare_categorical("+", "+", allowed_values=["+", "-", "+/-"]).is_correct is True
    assert compare_categorical("+", "-", allowed_values=["+", "-", "+/-"]).is_correct is False
    assert compare_categorical("-", "+/-", allowed_values=["+", "-", "+/-"]).is_correct is False
    assert compare_categorical("α-phase", "β-phase").is_correct is False
    assert compare_categorical("α-phase", "α phase").is_correct is True

    # 2. Contiguous numeric interval coalescing in compare_multi_value ("40-80; 81-82" == "40-82")
    mv_range = compare_multi_value("40-82", "40-80; 81-82", field_type="text")
    assert mv_range.is_correct is True
    mv_gap = compare_multi_value("40-82", "40-78; 81-82", field_type="text")
    assert mv_gap.is_correct is False

    # 3. External CSV blank & NOT_FOUND cells emit abstained ProposalRecords instead of missing_proposal
    ext_csv = tmp_path / "ext.csv"
    ext_csv.write_text(
        "row_id,verdict,kit,synthesis\n"
        "r1,not_addressed,,Partial synthesis answer\n"
        "r2,supported,NOT_FOUND,\n",
        encoding="utf-8",
    )
    schema = EvaluatorSchema(
        columns={
            "verdict": ColumnSchema(
                name="verdict",
                field_type="categorical",
                allowed_values=["supported", "contradicted", "not_addressed"],
                aliases={"not_found": "not_addressed"},
                complexity_tier="L4a",
                grading_mode="deterministic",
            ),
            "kit": ColumnSchema(
                name="kit",
                field_type="categorical",
                allowed_values=["KitA", "KitB"],
                complexity_tier="L2",
                grading_mode="deterministic",
            ),
            "synthesis": ColumnSchema(
                name="synthesis",
                field_type="text",
                complexity_tier="L4b",
                grading_mode="atomic_checklist",
                checklist_items=("Fact 1", "Fact 2", "Fact 3"),
            ),
        }
    )
    gold = GoldDataset(
        source_path=tmp_path / "gold.csv",
        sheet_name=None,
        cells=[
            GoldCell(row_id="r1", column_name="verdict", raw_value="not_addressed", is_present=True, cell_id="external::r1::verdict"),
            GoldCell(row_id="r1", column_name="kit", raw_value="NOT_FOUND", is_present=True, cell_id="external::r1::kit"),
            GoldCell(row_id="r1", column_name="synthesis", raw_value="Full gold synthesis", is_present=True, cell_id="external::r1::synthesis"),
            GoldCell(row_id="r2", column_name="verdict", raw_value="supported", is_present=True, cell_id="external::r2::verdict"),
            GoldCell(row_id="r2", column_name="kit", raw_value="KitA", is_present=True, cell_id="external::r2::kit"),
            GoldCell(row_id="r2", column_name="synthesis", raw_value="NOT_FOUND", is_present=True, cell_id="external::r2::synthesis"),
        ],
    )
    loaded_ext = load_external_result(ext_csv, run_id="ext_test", schema=schema)
    assert len(loaded_ext.proposals) == 6
    mock_cj = _MockChecklistJudge({"r1": [True, True, False]})  # 2/3 -> 0.667, is_correct=True, fractional cell_score=2/3
    scored_ext = score_run(loaded_ext, gold, schema, checklist_judge=mock_cj)
    summary_ext = build_run_summary(loaded_ext, gold, scored_ext.scored_cells)
    m = summary_ext.metrics
    assert m["missing_proposal_count"] == 0
    # NOT_FOUND gold cells: r1.kit (TP abstained), r2.synthesis (TP abstained); r2.kit is FP abstention -> TP=2, FP=1, FN=0
    assert m["not_found_cell_count"] == 2
    assert m["not_found_recall"] == pytest.approx(1.0)
    assert m["not_found_precision"] == pytest.approx(2.0 / 3.0)
    # Scores across 6 cells: r1.verdict(1) + r1.kit(1) + r1.synthesis(2/3) + r2.verdict(1) + r2.kit(0) + r2.synthesis(1) = 4.6667 / 6
    assert m["content_correctness"] == pytest.approx((4.0 + 2.0 / 3.0) / 6.0)
