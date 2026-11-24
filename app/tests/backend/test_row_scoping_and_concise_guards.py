from __future__ import annotations

import json
import pathlib
from typing import Any

import pandas as pd
import pytest

from backend.app.extraction import (
    apply_concise_value_guard,
    build_candidate_selection_prompt,
    build_figure_extraction_prompt,
    build_figure_planner_prompt,
    build_text_extraction_prompt,
    extract_cell,
    is_long_text_field,
)
from backend.app.extraction.models import CandidateAnswer
from backend.app.ingest import (
    create_masked_working_dataframe,
    extract_row_scope_context,
    get_eligible_cells,
    get_target_columns,
    infer_candidate_scope_columns,
    load_schema,
    resolve_row_scope_columns,
)
from backend.app.matching import (
    MatchOutcome,
    MatchResult,
    PaperMetadata,
    assign_match_outcome,
    detect_duplicate_row_conflicts,
    run_matching,
    score_all_rows,
)
from backend.app.retrieval import (
    build_retrieval_query,
    get_retrieval_artifact_path,
    run_retrieval_for_cell,
)
from backend.app.schemas import SchemaFieldType


class _StubProvider:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.recorded_messages: list[list[dict[str, Any]]] = []

    async def chat_complete_structured(
        self,
        *,
        messages: list[dict[str, Any]],
        response_schema: dict[str, Any],
        model_id: str,
        max_tokens: int = 2048,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self.recorded_messages.append(messages)
        return dict(self._responses.pop(0))


def _make_doc(pdf_id: str, title: str, year: int, blocks: list[dict[str, Any]]) -> dict[str, Any]:
    full_text = "\n\n".join(b["text"] for b in blocks)
    return {
        "pdf_id": pdf_id,
        "pdf_path": f"{pdf_id}.pdf",
        "parser_used": "stub",
        "title": title,
        "authors": ["Jane Doe", "John Smith"],
        "year": year,
        "doi": "10.1000/test.2025.001",
        "full_text": full_text,
        "page_count": 2,
        "blocks": blocks,
        "figures": [],
    }


# ---------------------------------------------------------------------------
# 1. Schema & Eval-Safe Row-Scope Resolution
# ---------------------------------------------------------------------------


def test_schema_is_row_scope_excluded_from_targets_and_unmasked_in_eval(tmp_path: pathlib.Path) -> None:
    schema_csv = tmp_path / "schema.csv"
    schema_csv.write_text(
        "column_name,description,field_type,is_row_scope\n"
        "Target Experiment,Experiment identifier for this row,text,true\n"
        "Effect Size,Reported Cohen's d effect size,number,false\n",
        encoding="utf-8",
    )
    table_csv = tmp_path / "table.csv"
    table_csv.write_text(
        "Title,Authors,Publication Year,Target Experiment,Effect Size\n"
        "Replication of Memory Effects,Jane Doe; John Smith,2025,Study 1,0.42\n"
        "Replication of Memory Effects,Jane Doe; John Smith,2025,Study 2,0.18\n",
        encoding="utf-8",
    )

    df = pd.read_csv(table_csv, dtype=str).fillna("")
    schema = load_schema(str(schema_csv), str(table_csv))
    assert schema[0]["is_row_scope"] is True
    assert schema[1]["is_row_scope"] is False

    scope_cols, errors = resolve_row_scope_columns(df, schema)
    assert errors == []
    assert scope_cols == ["Target Experiment"]

    target_cols = get_target_columns(df, schema, include_required_metadata=False, row_scope_columns=scope_cols)
    assert target_cols == ["Effect Size"]

    masked_df, summary = create_masked_working_dataframe(df, schema, row_scope_columns=scope_cols)
    assert summary["target_columns"] == ["Effect Size"]
    assert list(masked_df["Target Experiment"]) == ["Study 1", "Study 2"]
    assert list(masked_df["Effect Size"]) == ["", ""]

    eligible = get_eligible_cells(df, schema, eval_mode=True, row_scope_columns=scope_cols)
    assert all(cell["column_name"] == "Effect Size" for cell in eligible)
    assert len(eligible) == 2


def test_resolve_row_scope_columns_rejects_unknown_configured_column() -> None:
    df = pd.DataFrame([{"Title": "Paper A", "Authors": "Doe", "Publication Year": "2025", "Value": ""}])
    scope_cols, errors = resolve_row_scope_columns(df, [], configured_scope_columns=["Nonexistent"])
    assert scope_cols == []
    assert len(errors) == 1
    assert "Nonexistent" in errors[0]


def test_extract_row_scope_context_excludes_target_columns_and_metadata() -> None:
    row = {
        "Title": "Paper A",
        "Authors": "Doe",
        "Publication Year": "2025",
        "DOI": "10.1000/abc",
        "Cohort": "ICU patients",
        "Claim": "Drug X reduces mortality by 20%",
        "Effect Size": "0.55",
    }
    ctx = extract_row_scope_context(
        row,
        explicit_scope_columns=[],
        target_columns={"Effect Size"},
        current_column="Effect Size",
    )
    assert ctx == {
        "Cohort": "ICU patients",
        "Claim": "Drug X reduces mortality by 20%",
    }


# ---------------------------------------------------------------------------
# 2. Multi-Row-per-PDF Matching
# ---------------------------------------------------------------------------


def test_multi_row_per_pdf_scoped_matching_succeeds_for_distinct_experiments() -> None:
    df = pd.DataFrame(
        [
            {
                "Title": "Replication of Memory Effects in Young Adults",
                "Authors": "Jane Doe; John Smith",
                "Publication Year": "2025",
                "Target Experiment": "Study 1",
                "Effect Size": "",
            },
            {
                "Title": "Replication of Memory Effects in Young Adults",
                "Authors": "Jane Doe; John Smith",
                "Publication Year": "2025",
                "Target Experiment": "Study 2",
                "Effect Size": "",
            },
            {
                "Title": "Replication of Memory Effects in Young Adults",
                "Authors": "Jane Doe; John Smith",
                "Publication Year": "2025",
                "Target Experiment": "Study 3",
                "Effect Size": "",
            },
            {
                "Title": "Unrelated Astronomy Survey of Distant Galaxies",
                "Authors": "Alice Brown",
                "Publication Year": "2020",
                "Target Experiment": "Survey A",
                "Effect Size": "",
            },
        ]
    )
    paper = PaperMetadata(
        title="Replication of Memory Effects in Young Adults",
        authors=["Jane Doe", "John Smith"],
        year=2025,
    )
    scored = score_all_rows(paper, df)
    result = assign_match_outcome(
        pdf_id="pdf_mem",
        pdf_path="mem.pdf",
        paper=paper,
        scored_rows=scored,
        df=df,
        scope_columns=["Target Experiment"],
    )
    assert result.outcome == MatchOutcome.matched
    assert result.blocked is False
    assert result.matched_row_index == 0
    assert result.matched_row_indices == [0, 1, 2]
    assert "Multi-row scoped match" in result.reasoning


def test_unscoped_duplicate_rows_preserve_single_row_adjudication() -> None:
    df = pd.DataFrame(
        [
            {"Title": "Replication of Memory Effects in Young Adults", "Authors": "Jane Doe", "Publication Year": "2025"},
            {"Title": "Replication of Memory Effects in Young Adults", "Authors": "Jane Doe", "Publication Year": "2025"},
        ]
    )
    paper = PaperMetadata(title="Replication of Memory Effects in Young Adults", authors=["Jane Doe"], year=2025)
    scored = score_all_rows(paper, df)
    result = assign_match_outcome(
        pdf_id="pdf_dup",
        pdf_path="dup.pdf",
        paper=paper,
        scored_rows=scored,
        df=df,
        scope_columns=[],
    )
    assert result.outcome == MatchOutcome.matched
    assert result.matched_row_index == 0
    assert result.matched_row_indices == [0]


def test_duplicate_row_conflict_detects_overlap_across_multi_row_matches() -> None:
    r1 = MatchResult(
        pdf_id="pdf_a",
        pdf_path="a.pdf",
        outcome=MatchOutcome.matched,
        matched_row_index=0,
        matched_row_indices=[0, 1],
        matched_row_title="Paper A",
        score=0.95,
        runner_up_score=0.1,
        reasoning="matched",
        blocked=False,
        matched_at="2026-01-01T00:00:00Z",
    )
    r2 = MatchResult(
        pdf_id="pdf_b",
        pdf_path="b.pdf",
        outcome=MatchOutcome.matched,
        matched_row_index=1,
        matched_row_indices=[1, 2],
        matched_row_title="Paper A",
        score=0.95,
        runner_up_score=0.1,
        reasoning="matched",
        blocked=False,
        matched_at="2026-01-01T00:00:00Z",
    )
    updated = detect_duplicate_row_conflicts([r1, r2])
    assert all(r.outcome == MatchOutcome.duplicate_row_conflict and r.blocked for r in updated)
    assert updated[0].conflict_row_indices == [1]
    assert set(updated[0].conflict_pdf_ids) == {"pdf_a", "pdf_b"}


# ---------------------------------------------------------------------------
# 3. Row-Scoped Retrieval & Prompt Forwarding
# ---------------------------------------------------------------------------


def test_retrieval_query_and_artifact_paths_respect_row_scope(tmp_path: pathlib.Path) -> None:
    q = build_retrieval_query(
        "Effect Size",
        "Reported Cohen's d",
        row_scope_context={"Target Experiment": "Study 2", "Cohort": "Elderly"},
    )
    assert "Row scope: Target Experiment=Study 2; Cohort=Elderly" in q

    doc = _make_doc(
        "pdf_multi",
        "Multi-Study Memory Paper",
        2025,
        [
            {"block_id": "b1", "block_type": "paragraph", "page_number": 1, "reading_order": 0,
             "text": "In Study 1 (young adults), the reported effect size was d = 0.42."},
            {"block_id": "b2", "block_type": "paragraph", "page_number": 2, "reading_order": 1,
             "text": "In Study 2 (elderly cohort), the reported effect size was d = 0.18."},
        ],
    )
    res1 = run_retrieval_for_cell(
        run_id="run_test",
        pdf_id="pdf_multi",
        column_name="Effect Size",
        column_description="Reported Cohen's d",
        doc_dict=doc,
        run_dir=tmp_path,
        row_scope_context={"Target Experiment": "Study 1"},
        row_id="row_study1",
    )
    res2 = run_retrieval_for_cell(
        run_id="run_test",
        pdf_id="pdf_multi",
        column_name="Effect Size",
        column_description="Reported Cohen's d",
        doc_dict=doc,
        run_dir=tmp_path,
        row_scope_context={"Target Experiment": "Study 2"},
        row_id="row_study2",
    )
    assert "Study 1" in res1.query
    assert "Study 2" in res2.query
    assert get_retrieval_artifact_path(tmp_path, "pdf_multi", "Effect Size", row_id="row_study1").exists()
    assert get_retrieval_artifact_path(tmp_path, "pdf_multi", "Effect Size", row_id="row_study2").exists()


def test_prompt_builders_include_row_scope_after_shared_paper_prefix() -> None:
    row_ctx = {"Title": "Multi-Study Paper", "Authors": "Jane Doe", "Publication Year": "2025"}
    scope_ctx = {"Target Experiment": "Study 2", "Arm": "High-dose"}

    messages = build_text_extraction_prompt(
        column_name="Effect Size",
        column_description="Reported effect size",
        row_context=row_ctx,
        retrieval=None,
        style_profile=None,
        row_scope_context=scope_ctx,
    )
    user_text = messages[1]["content"]
    assert "Title: Multi-Study Paper" in user_text
    assert "Row scope (" in user_text
    assert "Target Experiment: Study 2" in user_text
    assert user_text.index("Title: Multi-Study Paper") < user_text.index("Row scope (")

    fig_msgs = build_figure_extraction_prompt(
        column_name="Effect Size",
        column_description="Reported effect size",
        caption_text="Figure 2.",
        nearby_text=None,
        row_scope_context=scope_ctx,
    )
    assert "Target Experiment: Study 2" in fig_msgs[1]["content"]

    sel_msgs = build_candidate_selection_prompt(
        column_name="Effect Size",
        column_description="Reported effect size",
        row_context=row_ctx,
        candidates=[CandidateAnswer(candidate_id="c1", source="text", value="0.18", state="found")],
        row_scope_context=scope_ctx,
    )
    assert "[Row scope] Target Experiment: Study 2" in sel_msgs[1]["content"]

    plan_msgs = build_figure_planner_prompt(
        column_name="Effect Size",
        column_description="Reported effect size",
        row_context=row_ctx,
        proposed_value="0.18",
        rationale=None,
        retrieval=None,
        figures=[],
        row_scope_context=scope_ctx,
    )
    assert "[Row scope] Target Experiment: Study 2" in plan_msgs[1]["content"]


# ---------------------------------------------------------------------------
# 4. Concise-Value / Target-vs-Topic Guards
# ---------------------------------------------------------------------------


def test_is_long_text_field_narrows_to_narrative_columns_only() -> None:
    from backend.app.extraction import resolve_answer_mode
    from backend.app.schemas import AnswerMode

    assert is_long_text_field("Commercial gDNA extraction kit", "Describe the kit used.") is False
    assert is_long_text_field("Assay method", "Method protocol for genotyping.") is False
    assert is_long_text_field("Sample size", "Summary of total N across cohorts.", field_type=SchemaFieldType.number) is False
    assert is_long_text_field("Summary", "Short count", field_type=SchemaFieldType.categorical) is False
    assert is_long_text_field("Summary", "Main study summary") is True
    assert is_long_text_field("Key findings", "Primary findings") is True
    assert is_long_text_field("Notes", "Reviewer notes") is True

    # L4b synthesis columns resolve to AnswerMode.synthesis; narrative columns resolve to AnswerMode.narrative
    for l4b_col in (
        "Main improvement claim",
        "Key crossing-use finding",
        "Management recommendation",
        "Key electrochemical mechanism",
        "Main analysis output",
        "Key spatial domain or cell-type finding",
        "Key biological or technical finding",
    ):
        assert resolve_answer_mode(l4b_col, field_type=SchemaFieldType.text) == AnswerMode.synthesis
        assert is_long_text_field(l4b_col, field_type=SchemaFieldType.text) is True

    # Domain-specific protocol columns opt into synthesis explicitly via schema answer_mode
    assert resolve_answer_mode("RNA library protocol", field_type=SchemaFieldType.text) == AnswerMode.concise
    assert (
        resolve_answer_mode(
            "RNA library protocol",
            field_type=SchemaFieldType.text,
            explicit_answer_mode="synthesis",
        )
        == AnswerMode.synthesis
    )

    assert resolve_answer_mode("Abstract", field_type=SchemaFieldType.text) == AnswerMode.narrative
    assert resolve_answer_mode("Target Claim", field_type=SchemaFieldType.text, is_row_scope=True) == AnswerMode.concise


def test_apply_concise_value_guard_abstention_and_prose_leakage() -> None:
    # Abstention phrase normalized to unclear
    val, state, flags, downgrade = apply_concise_value_guard("Not reported.", "found")
    assert val is None
    assert state == "unclear"
    assert flags == ["abstention_phrase_normalized"]
    assert downgrade is False

    # Allowed value exempt from abstention normalization
    val, state, flags, downgrade = apply_concise_value_guard(
        "Not reported", "found", field_type=SchemaFieldType.categorical, allowed_values=["Yes", "No", "Not reported"]
    )
    assert val == "Not reported"
    assert state == "found"
    assert flags == []

    # Prose meta-commentary on short text field -> flagged + downgraded to weak
    prose = "The method involves using DdCBEs to edit mitochondrial DNA across multiple mammalian cell lines in culture."
    val, state, flags, downgrade = apply_concise_value_guard(prose, "found", field_type=SchemaFieldType.text, is_long_text=False)
    assert val == prose
    assert state == "found"
    assert flags == ["prose_value_guard_triggered"]
    assert downgrade is True

    # Prose meta-commentary on structured field -> rejected to unclear
    val, state, flags, downgrade = apply_concise_value_guard(prose, "found", field_type=SchemaFieldType.number, is_long_text=False)
    assert val is None
    assert state == "unclear"
    assert flags == ["prose_value_guard_triggered"]

    # Long-text narrative column -> untouched
    val, state, flags, downgrade = apply_concise_value_guard(prose, "found", field_type=SchemaFieldType.text, is_long_text=True)
    assert val == prose
    assert state == "found"
    assert flags == []
    assert downgrade is False


@pytest.mark.asyncio
async def test_extract_cell_applies_concise_guard_and_forwards_row_scope(tmp_path: pathlib.Path) -> None:
    doc = _make_doc(
        "pdf_guard",
        "Guard Test Paper",
        2025,
        [
            {"block_id": "b1", "block_type": "paragraph", "page_number": 1, "reading_order": 0,
             "text": "In Study 2, genotyping was not performed in this experiment."},
        ],
    )
    provider = _StubProvider(
        [
            {
                "proposed_value": "Not reported",
                "state": "found",
                "rationale": "- Not mentioned in Study 2.",
                "calculation": None,
                "numeric_value_form": None,
                "quotes": [
                    {
                        "text": "In Study 2, genotyping was not performed in this experiment.",
                        "page": 1,
                        "source_type": "direct_quote",
                    }
                ],
            }
        ]
    )
    proposal = await extract_cell(
        run_id="run_guard",
        pdf_id="pdf_guard",
        row_id="row_1",
        cell_id="cell_1",
        column_name="Commercial gDNA extraction kit",
        column_description="Named commercial genomic DNA purification kit used",
        row_context={"Title": "Guard Test Paper", "Authors": "Jane Doe", "Publication Year": "2025"},
        doc_dict=doc,
        run_dir=tmp_path,
        provider=provider,
        text_model_id="stub-model",
        row_scope_context={"Target Experiment": "Study 2"},
        concise_value_guard_enabled=True,
    )
    assert proposal.proposed_value is None
    assert proposal.proposal_status.value == "unresolved"
    assert "abstention_phrase_normalized" in proposal.warning_flags
    user_prompt = provider.recorded_messages[0][1]["content"]
    assert "Target Experiment: Study 2" in user_prompt
    assert "longer narrative answer" not in user_prompt


@pytest.mark.asyncio
async def test_closed_world_inferred_reasoning_anchors_verbatim_protocol_quote(tmp_path: pathlib.Path) -> None:
    from backend.app.extraction import load_evidence

    doc = _make_doc(
        "pdf_umi",
        "MPRA Protocol Paper",
        2025,
        [
            {
                "block_id": "b1",
                "block_type": "paragraph",
                "page_number": 2,
                "reading_order": 0,
                "bbox": [40, 100, 500, 160],
                "text": "Total RNA was reverse transcribed with gene-specific primer GSP1 and amplified by 12 cycles of PCR.",
                "normalized_text": "total rna was reverse transcribed with gene specific primer gsp1 and amplified by 12 cycles of pcr",
            }
        ],
    )
    provider = _StubProvider(
        [
            {
                "proposed_value": "no",
                "state": "inferred",
                "rationale": "- Library preparation describes gene-specific RT and 12-cycle PCR without UMI incorporation.",
                "calculation": None,
                "numeric_value_form": None,
                "quotes": [
                    {
                        "text": "Total RNA was reverse transcribed with gene-specific primer GSP1 and amplified by 12 cycles of PCR.",
                        "page": 2,
                        "source_type": "inferred_reasoning",
                    }
                ],
            }
        ]
    )
    proposal = await extract_cell(
        run_id="run_umi",
        pdf_id="pdf_umi",
        row_id="row_1",
        cell_id="cell_umi",
        column_name="Uses UMI",
        column_description="Whether UMIs were incorporated during library preparation; return 'no' if library prep is described without UMIs.",
        row_context={"Title": "MPRA Protocol Paper", "Authors": "Jane Doe", "Publication Year": "2025"},
        doc_dict=doc,
        run_dir=tmp_path,
        provider=provider,
        text_model_id="stub-model",
        field_type=SchemaFieldType.boolean,
        recall_rescue_enabled=False,
        candidate_selection_enabled=False,
    )
    assert proposal.proposed_value == "no"
    assert proposal.proposal_status.value == "value_proposed"
    assert proposal.evidence_status.value == "inferred_strong"
    ev_list = [ev for ev in load_evidence(tmp_path) if ev.proposal_id == proposal.proposal_id]
    assert len(ev_list) == 1
    assert ev_list[0].source_type.value == "inferred_reasoning"
    assert ev_list[0].anchor_confidence > 0.8
    assert ev_list[0].exact_highlight_regions is not None


def test_eval_run_loader_reads_multi_row_matched_row_indices(tmp_path: pathlib.Path) -> None:
    from paper_eval.run_loader import _load_matched_row_indices

    match_dir = tmp_path / "matching"
    match_dir.mkdir(parents=True)
    (match_dir / "match_results.json").write_text(
        json.dumps(
            [
                {"pdf_id": "pdf_1", "outcome": "matched", "blocked": False, "matched_row_index": 0, "matched_row_indices": [0, 1, 2]},
                {"pdf_id": "pdf_2", "outcome": "matched", "blocked": False, "matched_row_index": 5},
            ]
        ),
        encoding="utf-8",
    )
    assert _load_matched_row_indices(tmp_path) == {0, 1, 2, 5}
