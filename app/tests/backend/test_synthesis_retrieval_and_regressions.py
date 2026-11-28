from __future__ import annotations

import pathlib
from typing import Any, Optional

import pytest

from backend.app.extraction.adjudication import apply_concise_value_guard
from backend.app.extraction.models import EvidenceRecord, FigureReviewHit
from backend.app.extraction.pipeline import _CellExtractor
from backend.app.extraction.prompts import (
    build_paper_prefix_orientation,
    build_text_extraction_prompt,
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
    EvidenceSourceType,
    ProposalStatus,
    SchemaFieldType,
)
from backend.app.style_profiles import _heuristic_profile, generate_style_profile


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


class TestUniformRetrievalAndPaperPrefix:
    def test_evidence_aware_boost_penalizes_backmatter_universally_and_keeps_abstract_demotion(self) -> None:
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
        ack_chunk = RetrievalChunk(
            chunk_id="c_ack",
            source_block_id="b5",
            chunk_type="paragraph",
            page_number=9,
            reading_order=41,
            display_text="We thank funding agencies.",
            retrieval_text="We thank funding agencies.",
            section_context="Acknowledgments",
        )

        # Abstract stays gently demoted (-0.02) because it is already in the paper prefix
        assert _evidence_aware_boost("general claim", abstract_chunk) == pytest.approx(-0.02)
        # Backmatter is universally demoted (-0.08) across all fields
        assert _evidence_aware_boost("general claim", references_chunk) == pytest.approx(-0.08)
        assert _evidence_aware_boost("general claim", ack_chunk) == pytest.approx(-0.08)

    def test_retrieval_uses_all_top_k_slots_without_slot_stealing(self, tmp_path: pathlib.Path) -> None:
        doc = _make_synthesis_doc()
        retrieval_cache: dict[tuple[str, str, bool, bool], Any] = {}

        result = run_retrieval_for_cell(
            run_id="run_uniform",
            pdf_id="pdf_synth_01",
            column_name="Author Claim",
            column_description="calorimeter calibration drift summary",
            doc_dict=doc,
            run_dir=tmp_path,
            top_k=8,
            max_neighbor_chunks=0,
            retrieval_cache=retrieval_cache,
            cache_key="pdf_synth_01",
        )

        block_ids = {c.source_block_id for c in result.chunks}
        assert len(result.chunks) == 8
        assert result.stats["pinned_anchor_count"] == 0
        assert "answer_mode" not in result.policy
        assert sum(1 for bid in block_ids if bid.startswith("b_detail_")) == 8

    def test_paper_prefix_orientation_includes_section_outline_and_abstract_in_row_block(self) -> None:
        doc = _make_synthesis_doc()
        orientation = build_paper_prefix_orientation(doc)
        assert "Section Outline:" in orientation
        assert "1. Introduction" in orientation
        assert "2. Methods and Results" in orientation
        assert "5. Conclusion" in orientation
        assert "Abstract: We introduce a modular thermal-recovery architecture" in orientation

        clear_prompt_bundle_cache()
        messages = build_text_extraction_prompt(
            column_name="Author Claim",
            column_description="Summarize the central author claim and trade-offs in 2-3 sentences.",
            row_context={"Title": "Thermal Buffering Study", "Authors": "A. Researcher", "Publication Year": "2025"},
            retrieval=None,
            style_profile=None,
            field_type=SchemaFieldType.text,
            doc_dict=doc,
        )
        system_prompt = messages[0]["content"]
        user_prompt = messages[1]["content"]

        # Universal prompt rules without answer_mode branching
        assert "answer mode" not in system_prompt.lower()
        assert "1-3 information-dense factual sentences" in system_prompt
        assert "THIS study's own findings" in system_prompt
        assert "2-3 verbatim direct_quote" in system_prompt
        # Paper orientation sits inside shared $row_block ahead of per-column Extract:
        assert "Section Outline:" in user_prompt
        assert "Abstract: We introduce a modular thermal-recovery architecture" in user_prompt
        assert user_prompt.index("Section Outline:") < user_prompt.index("Extract: Author Claim")

    @pytest.mark.asyncio
    async def test_empty_column_style_profile_returns_none(self) -> None:
        assert _heuristic_profile("Author Claim", []) is None
        assert await generate_style_profile("Author Claim", "Primary claim", []) is None
        populated = _heuristic_profile("Yield", ["12.3", "14.5"])
        assert populated is not None
        assert populated.field_type_guess == "numeric"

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
