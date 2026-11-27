from __future__ import annotations

import pathlib
from typing import Any, Optional

import pytest

from backend.app.extraction.adjudication import apply_concise_value_guard
from backend.app.extraction.models import EvidenceRecord, FigureReviewHit
from backend.app.extraction.pipeline import _CellExtractor
from backend.app.extraction.prompts import (
    build_text_extraction_prompt,
    resolve_answer_mode,
)
from backend.app.matching import _extract_title_from_text
from backend.app.parsing import _extract_title_from_lines
from backend.app.prompts import clear_prompt_bundle_cache
from backend.app.retrieval import (
    RetrievalChunk,
    _evidence_aware_boost,
    _retrieve_with_metadata,
    run_retrieval_for_cell,
)
from backend.app.schemas import (
    AnswerMode,
    EvidenceSourceType,
    ProposalStatus,
    SchemaFieldType,
)


def _make_synthesis_doc() -> dict[str, Any]:
    """Build a domain-general synthetic paper with Abstract, Intro, Methods/Results, Conclusion, References."""
    blocks: list[dict[str, Any]] = [
        {
            "block_id": "b_abs_h",
            "block_type": "section_heading",
            "page_number": 1,
            "reading_order": 0,
            "text": "Abstract",
        },
        {
            "block_id": "b_abs",
            "block_type": "abstract",
            "page_number": 1,
            "reading_order": 1,
            "text": (
                "We introduce a modular thermal-recovery architecture that reduces standby losses "
                "across distributed microgrids while maintaining voltage stability."
            ),
        },
        {
            "block_id": "b_intro_h",
            "block_type": "section_heading",
            "page_number": 1,
            "reading_order": 2,
            "text": "1. Introduction",
        },
        {
            "block_id": "b_intro_bg",
            "block_type": "paragraph",
            "page_number": 1,
            "reading_order": 3,
            "text": "Previous studies showed that centralized grids experience high transmission overhead.",
        },
        {
            "block_id": "b_intro_end",
            "block_type": "paragraph",
            "page_number": 2,
            "reading_order": 4,
            "text": (
                "Here we demonstrate that adaptive phase-change buffers cut peak curtailment by 28% "
                "without requiring hardware retrofits."
            ),
        },
        {
            "block_id": "b_meth_h",
            "block_type": "section_heading",
            "page_number": 2,
            "reading_order": 5,
            "text": "2. Methods and Results",
        },
    ]

    # Add 10 high-overlap distractor/detail blocks matching a specific query term ("calorimeter")
    for idx in range(10):
        blocks.append(
            {
                "block_id": f"b_detail_{idx}",
                "block_type": "paragraph",
                "page_number": 3 + (idx // 3),
                "reading_order": 6 + idx,
                "text": (
                    f"Calorimeter run {idx + 1} recorded baseline calorimeter drift and calorimeter "
                    f"calibration voltage at sensor channel {idx + 1}."
                ),
            }
        )

    blocks.extend(
        [
            {
                "block_id": "b_conc_h",
                "block_type": "section_heading",
                "page_number": 7,
                "reading_order": 20,
                "text": "5. Conclusion",
            },
            {
                "block_id": "b_conc",
                "block_type": "paragraph",
                "page_number": 7,
                "reading_order": 21,
                "text": (
                    "Taken together, decentralized thermal buffering provides a scalable pathway "
                    "for intermittent feeders, though extreme sub-zero climates remain unvalidated."
                ),
            },
            {
                "block_id": "b_ref_h",
                "block_type": "section_heading",
                "page_number": 8,
                "reading_order": 22,
                "text": "References",
            },
            {
                "block_id": "b_ref",
                "block_type": "paragraph",
                "page_number": 8,
                "reading_order": 23,
                "text": "1. Smith et al. (2020) Calorimeter calibration handbook.",
            },
        ]
    )
    return {
        "pdf_id": "pdf_synth_01",
        "blocks": blocks,
        "figures": [],
        "full_text": "\n".join(b["text"] for b in blocks),
    }


class TestSynthesisAwareRetrieval:
    def test_evidence_aware_boost_inverts_for_synthesis_and_penalizes_backmatter(self) -> None:
        abstract_chunk = RetrievalChunk(
            chunk_id="c_abs",
            source_block_id="b1",
            chunk_type="abstract",
            page_number=1,
            reading_order=1,
            display_text="Summary of our study.",
            retrieval_text="Summary of our study.",
            section_context="Abstract",
        )
        conclusion_chunk = RetrievalChunk(
            chunk_id="c_conc",
            source_block_id="b2",
            chunk_type="paragraph",
            page_number=7,
            reading_order=20,
            display_text="Our findings suggest robust generalization.",
            retrieval_text="Our findings suggest robust generalization.",
            section_context="Discussion and Limitations",
        )
        intro_thesis_chunk = RetrievalChunk(
            chunk_id="c_intro",
            source_block_id="b3",
            chunk_type="paragraph",
            page_number=2,
            reading_order=4,
            display_text="Here we propose a general framework for cross-domain evaluation.",
            retrieval_text="Here we propose a general framework for cross-domain evaluation.",
            section_context="1. Introduction",
        )
        references_chunk = RetrievalChunk(
            chunk_id="c_ref",
            source_block_id="b4",
            chunk_type="paragraph",
            page_number=9,
            reading_order=40,
            display_text="Doe et al. 2019.",
            retrieval_text="Doe et al. 2019.",
            section_context="References",
        )

        # Concise mode keeps existing -0.02 penalty on abstract
        assert _evidence_aware_boost("general claim", abstract_chunk, answer_mode="concise") == pytest.approx(-0.02)
        assert _evidence_aware_boost("general claim", abstract_chunk, answer_mode=None) == pytest.approx(-0.02)

        # Synthesis and narrative modes boost abstract/conclusion (+0.10), intro thesis (+0.06), penalize references (-0.08)
        for mode in ("synthesis", "narrative"):
            assert _evidence_aware_boost("general claim", abstract_chunk, answer_mode=mode) == pytest.approx(0.10)
            assert _evidence_aware_boost("general claim", conclusion_chunk, answer_mode=mode) == pytest.approx(0.10)
            assert _evidence_aware_boost("general claim", intro_thesis_chunk, answer_mode=mode) == pytest.approx(0.06)
            assert _evidence_aware_boost("general claim", references_chunk, answer_mode=mode) == pytest.approx(-0.08)

    def test_synthesis_mode_pins_thesis_anchors_even_with_zero_query_overlap(self, tmp_path: pathlib.Path) -> None:
        doc = _make_synthesis_doc()
        retrieval_cache: dict[tuple[str, str, bool, bool], Any] = {}

        # Query only overlaps with the 10 calorimeter detail chunks (zero overlap with Abstract/Intro-end/Conclusion)
        synthesis_result = run_retrieval_for_cell(
            run_id="run_synth",
            pdf_id="pdf_synth_01",
            column_name="Author Claim",
            column_description="calorimeter calibration drift summary",
            doc_dict=doc,
            run_dir=tmp_path,
            top_k=8,
            max_neighbor_chunks=0,
            retrieval_cache=retrieval_cache,
            cache_key="pdf_synth_01",
            answer_mode="synthesis",
        )
        concise_result = run_retrieval_for_cell(
            run_id="run_synth",
            pdf_id="pdf_synth_01",
            column_name="Calorimeter Drift",
            column_description="calorimeter calibration drift",
            doc_dict=doc,
            run_dir=tmp_path,
            top_k=8,
            max_neighbor_chunks=0,
            retrieval_cache=retrieval_cache,
            cache_key="pdf_synth_01",
            answer_mode="concise",
        )

        synth_block_ids = {c.source_block_id for c in synthesis_result.chunks}
        concise_block_ids = {c.source_block_id for c in concise_result.chunks}

        # Synthesis pins Abstract, Intro closing, and Conclusion
        assert {"b_abs", "b_intro_end", "b_conc"}.issubset(synth_block_ids)
        assert len(synthesis_result.chunks) == 8
        assert len({c.chunk_id for c in synthesis_result.chunks}) == 8
        assert synthesis_result.stats["pinned_anchor_count"] == 3
        assert synthesis_result.policy["answer_mode"] == "synthesis"
        # Remaining 5 slots still come from top BM25 calorimeter chunks
        assert sum(1 for bid in synth_block_ids if bid.startswith("b_detail_")) == 5

        # Concise preserves pure BM25 ranking without pinning zero-overlap thesis sections
        assert concise_result.stats["pinned_anchor_count"] == 0
        assert concise_result.policy["answer_mode"] == "concise"
        assert "b_abs" not in concise_block_ids
        assert "b_intro_end" not in concise_block_ids
        assert "b_conc" not in concise_block_ids

    def test_synthesis_pinning_only_activates_when_top_k_at_least_8(self) -> None:
        doc = _make_synthesis_doc()
        chunks, stats = _retrieve_with_metadata(
            "calorimeter calibration drift",
            doc,
            top_k=6,
            include_neighbor_window=False,
            answer_mode="synthesis",
        )
        assert len(chunks) == 6
        assert stats.pinned_anchor_count == 0


class TestSynthesisPromptsAndGuards:
    @pytest.mark.parametrize(
        "col_name,col_desc",
        [
            ("Author Claim", "Primary claim made by the study"),
            ("Central Claim", ""),
            ("Primary Claim", ""),
            ("Clinical Implication", ""),
            ("Key Trade-off", ""),
            ("Main Contribution", ""),
            ("Method Novelty", ""),
            ("Practical Advantage", ""),
            ("Major Bottleneck", ""),
            ("Outcome Interpretation", "Provide 2-3 sentences explaining the outcome."),
            ("Study Assessment", "Provide a multi-sentence explanation."),
        ],
    )
    def test_resolve_answer_mode_broadened_synthesis_cues(self, col_name: str, col_desc: str) -> None:
        assert resolve_answer_mode(col_name, col_desc, field_type=SchemaFieldType.text) == AnswerMode.synthesis

    def test_resolve_answer_mode_explicit_and_structured_locks(self) -> None:
        # Explicit answer_mode is authoritative for text columns
        assert (
            resolve_answer_mode(
                "Author Claim",
                "Provide 2-3 sentences.",
                field_type=SchemaFieldType.text,
                explicit_answer_mode="concise",
            )
            == AnswerMode.concise
        )
        # Structured types and row_scope always stay concise
        for ftype in (SchemaFieldType.number, SchemaFieldType.categorical, SchemaFieldType.boolean):
            assert (
                resolve_answer_mode(
                    "Author Claim",
                    "Provide 2-3 sentences.",
                    field_type=ftype,
                    explicit_answer_mode="synthesis",
                )
                == AnswerMode.concise
            )
        assert (
            resolve_answer_mode(
                "Author Claim",
                "Provide 2-3 sentences.",
                field_type=SchemaFieldType.text,
                explicit_answer_mode="synthesis",
                is_row_scope=True,
            )
            == AnswerMode.concise
        )

    def test_build_text_extraction_prompt_synthesis_rules_and_no_system_contradiction(self) -> None:
        clear_prompt_bundle_cache()
        messages = build_text_extraction_prompt(
            column_name="Author Claim",
            column_description="Summarize the central author claim and trade-offs in 2-3 sentences.",
            row_context={"Title": "Thermal Buffering Study", "Authors": "A. Researcher", "Publication Year": "2025"},
            retrieval=None,
            style_profile=None,
            field_type=SchemaFieldType.text,
            answer_mode=AnswerMode.synthesis,
        )
        system_prompt = messages[0]["content"]
        user_prompt = messages[1]["content"]

        # system.md aligns with concise vs synthesis vs narrative instead of contradicting synthesis
        assert "unless the field explicitly requests a narrative summary" not in system_prompt
        assert "synthesis" in system_prompt.lower()
        assert "concise" in system_prompt.lower()
        assert "narrative" in system_prompt.lower()

        # Synthesis instructions include length/density, attribution, honesty, and multi-quote rules
        assert "1-3 information-dense factual sentences" in user_prompt
        assert "Author-claim attribution" in user_prompt
        assert "Previous studies showed" in user_prompt
        assert "Recommendation and limitation honesty" in user_prompt
        assert "Multi-quote grounding" in user_prompt
        assert "2-3 verbatim direct_quote" in user_prompt

    def test_apply_concise_value_guard_long_text_preserves_synthesis_and_normalizes_abstention(self) -> None:
        synthesis_prose = (
            "The authors demonstrate that adaptive thermal buffering reduces curtailment by 28% "
            "relative to static storage across urban feeders. However, performance under sub-zero "
            "ambient conditions remains unvalidated."
        )
        val, state, flags, downgrade = apply_concise_value_guard(
            synthesis_prose,
            "found",
            field_type=SchemaFieldType.text,
            is_long_text=True,
        )
        assert val == synthesis_prose
        assert state == "found"
        assert flags == []
        assert downgrade is False

        for abstention in ("Not reported", "None stated."):
            val, state, flags, downgrade = apply_concise_value_guard(
                abstention,
                "found",
                field_type=SchemaFieldType.text,
                is_long_text=True,
            )
            assert val is None
            assert state == "unclear"
            assert flags == ["abstention_phrase_normalized"]
            assert downgrade is False


class TestBatch1Regressions:
    @pytest.mark.asyncio
    async def test_cell_extractor_concise_guard_flags_on_empty_text_with_guarded_figure_rescue(
        self, tmp_path: pathlib.Path
    ) -> None:
        class _EmptyTextProvider:
            async def chat_complete_structured(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
                return {
                    "proposed_value": None,
                    "state": "unclear",
                    "rationale": "- Not found in text.",
                    "calculation": None,
                    "numeric_value_form": None,
                    "quotes": [],
                }

        extractor = _CellExtractor(
            run_id="run_reg_1",
            pdf_id="pdf_reg_1",
            row_id="row_1",
            cell_id="cell_1",
            column_name="Peak efficiency",
            column_description="Reported peak conversion efficiency",
            row_context={"Title": "Test Paper", "Authors": "A. Author", "Publication Year": "2025"},
            doc_dict={"pdf_id": "pdf_reg_1", "blocks": [], "figures": [], "full_text": ""},
            run_dir=tmp_path,
            provider=_EmptyTextProvider(),
            text_model_id="stub-text",
            retrieval=None,
            style_profile=None,
            field_type=SchemaFieldType.text,
            concise_value_guard_enabled=True,
        )

        # Run real text extraction pass returning empty/unclear, then inject a guarded figure rescue hit
        early = await extractor._run_text_and_rescue_passes()
        assert early is None
        await extractor._anchor_and_recover_evidence()
        extractor.figure_hits = [
            FigureReviewHit(
                proposed_value="Not reported",
                rationale="- Figure does not show efficiency.",
                evidence=EvidenceRecord(
                    evidence_id="ev_fig_1",
                    proposal_id=extractor.proposal_id,
                    run_id="run_reg_1",
                    cell_id="cell_1",
                    pdf_id="pdf_reg_1",
                    page_number=2,
                    quote_text="Figure 1 caption",
                    source_type=EvidenceSourceType.visual_interpretation_figure_evidence,
                    figure_ref="Figure 1",
                    created_at=extractor.now,
                ),
            )
        ]

        # Run figure review adjudication + finalization without needing a vision provider
        extractor.vision_model_id = None
        await extractor._run_figure_review()
        assert "abstention_phrase_normalized" in extractor.concise_guard_flags
        assert extractor.proposed_value is None

        proposal = await extractor._run_candidate_selection_and_finalize()
        assert proposal.proposed_value is None
        assert proposal.proposal_status == ProposalStatus.unresolved
        assert "abstention_phrase_normalized" in proposal.warning_flags

    def test_extract_title_skips_editor_sidebar_headings(self) -> None:
        blocks = [
            {
                "block_id": "b1",
                "block_type": "heading",
                "page_number": 1,
                "reading_order": 0,
                "text": "Editor: Jane Q. Reviewer, University of Example",
            },
            {
                "block_id": "b2",
                "block_type": "heading",
                "page_number": 1,
                "reading_order": 1,
                "text": "Academic Editor: John D. Editor, Research Institute",
            },
            {
                "block_id": "b3",
                "block_type": "heading",
                "page_number": 1,
                "reading_order": 2,
                "text": "Adaptive Thermal Buffering in Distributed Microgrids",
            },
        ]
        full_text = "\n".join(b["text"] for b in blocks)
        assert _extract_title_from_text(full_text, blocks) == "Adaptive Thermal Buffering in Distributed Microgrids"

        raw_page_text = (
            "OPEN ACCESS\n"
            "Editor: Jane Q. Reviewer, University of Example\n"
            "Academic Editor: John D. Editor, Research Institute\n"
            "Adaptive Thermal Buffering in Distributed Microgrids\n\n"
            "Abstract\n"
            "We investigate distributed microgrids."
        )
        assert _extract_title_from_lines(raw_page_text) == "Adaptive Thermal Buffering in Distributed Microgrids"

        from backend.app.metadata import extract_matching_metadata

        meta_blocks = [
            {"block_id": f"j{i}", "block_type": "heading", "page_number": 1, "reading_order": i, "text": line}
            for i, line in enumerate(
                (
                    "Editor: Jane Q. Reviewer, University of Example",
                    "Academic Editor: John D. Editor, Research Institute",
                    "Edited by: Maria Example",
                    "Reviewed by: Alex Example",
                    "Citation: Doe et al. (2025)",
                    "Data availability: All data are in the supplement.",
                    "Adaptive Thermal Buffering in Distributed Microgrids",
                )
            )
        ]
        meta = extract_matching_metadata({"blocks": meta_blocks, "full_text": "\n".join(b["text"] for b in meta_blocks)})
        assert meta.title == "Adaptive Thermal Buffering in Distributed Microgrids"

    def test_shared_security_atomic_bytes_and_output_budget_on_long_windows_path(
        self, tmp_path: pathlib.Path
    ) -> None:
        import importlib.util

        repo_root = pathlib.Path(__file__).resolve().parents[3]
        spec = importlib.util.spec_from_file_location(
            "shared_security_under_test",
            repo_root / "shared" / "security.py",
        )
        assert spec is not None and spec.loader is not None
        sec = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sec)

        # Construct a nested path strictly longer than 265 characters
        nested = tmp_path
        for idx in range(8):
            nested = nested / f"nested_directory_segment_{idx:02d}_abcdefghijklmnop"
        target = nested / "artifact_payload_output.json"
        assert len(str(target)) > 265

        limits = sec.ResourceLimits(output_bytes=1024 * 1024)
        token = sec.output_budget.set((tmp_path, limits))
        try:
            payload = b'{"status":"ok","long_path":true}\n'
            sec._atomic_bytes(target, payload)
            baseline = sec._output_budget_baseline(target)
            assert baseline is not None
            total_other_bytes, active_limits = baseline
            assert active_limits is limits
            assert total_other_bytes == 0

            # Overwrite and verify content via native_path-safe read
            payload_v2 = b'{"status":"updated","long_path":true}\n'
            sec._atomic_bytes(target, payload_v2)
            with sec.open_read(target) as fh:
                assert fh.read() == payload_v2
        finally:
            sec.output_budget.reset(token)
