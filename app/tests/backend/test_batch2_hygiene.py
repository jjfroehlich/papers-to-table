"""Unit tests for Batch 2 speed, retrieval/prompt hygiene, parser chunk typing, and JSON repair."""

from __future__ import annotations

from backend.app.config.models import (
    ExtractionConfig,
    FigureReviewConfig,
    RetrievalConfig,
    StyleProfileConfig,
)
from backend.app.extraction.prompts import (
    TEXT_EXTRACTION_SCHEMA,
    _build_context_block,
    build_text_extraction_prompt,
)
from backend.app.parsing import TextBlock, _reclassify_abstract_blocks
from backend.app.provider.json_repair import (
    _normalize_value_for_schema,
    _try_repair_json_with_metadata,
)
from backend.app.retrieval import (
    RetrievalChunk,
    RetrievalResult,
    _add_neighbor_window,
    build_chunks_from_parsed_doc,
    prepare_retrieval_index,
)


def test_batch2_config_defaults():
    assert StyleProfileConfig().generation_mode == "heuristic"
    assert RetrievalConfig().max_neighbor_chunks == 4
    assert FigureReviewConfig().skip_when_strong_text_evidence is True
    assert ExtractionConfig().rationale_mode == "all_proposals"


def test_neighbor_window_respects_rank_order_cap_and_skips_bare_section_stubs():
    chunks = [
        RetrievalChunk(
            chunk_id=f"c{i}",
            source_block_id=f"b{i}",
            chunk_type="section" if i == 1 else "paragraph",
            page_number=1 + (i // 4),
            reading_order=i,
            display_text="Methods" if i == 1 else f"Substantive paragraph number {i} with experimental data.",
            retrieval_text="Methods" if i == 1 else f"Substantive paragraph number {i} with experimental data.",
        )
        for i in range(12)
    ]
    # Select c2 (top-ranked) and c8 (second-ranked); cap neighbors at 2
    result = _add_neighbor_window(
        selected_ids={"c2", "c8"},
        all_chunks=chunks,
        selected_order=["c2", "c8"],
        max_neighbors=2,
    )
    neighbors = [c for c in result if c.is_neighbor]
    assert len(neighbors) == 2
    # c1 is a bare 'Methods' section stub, so it must be skipped in favor of c3 and c7
    neighbor_ids = {c.chunk_id for c in neighbors}
    assert "c1" not in neighbor_ids
    assert neighbor_ids == {"c3", "c7"}


def test_build_context_block_prioritizes_primary_chunks_over_early_page_neighbors():
    # 8 early-page neighbors (pages 1-2) + 8 late-page primary chunks (pages 6-8)
    chunks: list[RetrievalChunk] = []
    for i in range(8):
        chunks.append(
            RetrievalChunk(
                chunk_id=f"n{i}",
                source_block_id=f"nb{i}",
                chunk_type="paragraph",
                page_number=1,
                reading_order=i,
                display_text=f"Early neighbor filler {i}",
                retrieval_text=f"Early neighbor filler {i}",
                is_neighbor=True,
            )
        )
    for i in range(8):
        chunks.append(
            RetrievalChunk(
                chunk_id=f"p{i}",
                source_block_id=f"pb{i}",
                chunk_type="paragraph",
                page_number=7,
                reading_order=100 + i,
                display_text=f"Late primary answer {i}",
                retrieval_text=f"Late primary answer {i}",
                is_neighbor=False,
            )
        )
    retrieval = RetrievalResult(
        run_id="run_1",
        pdf_id="pdf_1",
        column_name="Efficiency",
        query="efficiency",
        top_k=8,
        chunks=chunks,
        retrieved_at="2026-11-22T00:00:00Z",
    )
    rendered = _build_context_block(retrieval, max_chunks=10)
    # All 8 late-page primary chunks must survive; only 2 early neighbors should fill remaining slots
    for i in range(8):
        assert f"Late primary answer {i}" in rendered
    assert rendered.count("Early neighbor filler") == 2


def test_reclassify_abstract_blocks_and_bare_section_stub_exclusion():
    blocks = [
        TextBlock(
            block_id="b0",
            block_type="heading",
            page_number=1,
            text="A Novel Prime Editing Study",
            normalized_text="a novel prime editing study",
            reading_order=0,
        ),
        TextBlock(
            block_id="b1",
            block_type="section_heading",
            page_number=1,
            text="Abstract",
            normalized_text="abstract",
            reading_order=1,
        ),
        TextBlock(
            block_id="b2",
            block_type="paragraph",
            page_number=1,
            text="We demonstrate improved prime editing efficiency in human cells.",
            normalized_text="we demonstrate improved prime editing efficiency in human cells.",
            reading_order=2,
        ),
        TextBlock(
            block_id="b3",
            block_type="section_heading",
            page_number=1,
            text="Methods",
            normalized_text="methods",
            reading_order=3,
        ),
        TextBlock(
            block_id="b4",
            block_type="paragraph",
            page_number=1,
            text="HEK293T cells were transfected with PEmax and epegRNA.",
            normalized_text="hek293t cells were transfected with pemax and epegrna.",
            reading_order=4,
        ),
    ]
    _reclassify_abstract_blocks(blocks)
    assert blocks[2].block_type == "abstract"
    assert blocks[4].block_type == "paragraph"

    # Also verify retrieval handles legacy un-reclassified parsed_document.json
    legacy_doc = {
        "blocks": [
            {
                "block_id": "b1",
                "block_type": "section_heading",
                "page_number": 1,
                "text": "Abstract",
                "reading_order": 1,
            },
            {
                "block_id": "b2",
                "block_type": "paragraph",
                "page_number": 1,
                "text": "We demonstrate improved prime editing efficiency in human cells.",
                "reading_order": 2,
            },
            {
                "block_id": "b3",
                "block_type": "section_heading",
                "page_number": 1,
                "text": "Methods",
                "reading_order": 3,
            },
            {
                "block_id": "b4",
                "block_type": "paragraph",
                "page_number": 1,
                "text": "HEK293T cells were transfected with PEmax and epegRNA.",
                "reading_order": 4,
            },
        ],
        "figures": [],
    }
    chunks = build_chunks_from_parsed_doc(legacy_doc)
    by_id = {c.source_block_id: c for c in chunks}
    assert by_id["b2"].chunk_type == "abstract"
    assert by_id["b4"].chunk_type == "paragraph"

    index = prepare_retrieval_index(legacy_doc)
    candidate_ids = {c.source_block_id for c in index.candidate_chunks}
    # Bare 'Abstract' and 'Methods' stubs are excluded from BM25 candidate_chunks
    assert "b1" not in candidate_ids
    assert "b3" not in candidate_ids
    assert "b2" in candidate_ids
    assert "b4" in candidate_ids


def test_shared_prefix_prompt_ordering_and_rationale_modes():
    messages = build_text_extraction_prompt(
        column_name="Cell line",
        column_description="Cell line used",
        row_context={"Title": "Prime Editing Paper", "Publication Year": "2023"},
        retrieval=None,
        style_profile=None,
        rationale_mode="weak_only",
    )
    user_text = messages[1]["content"]
    # Static instructions and paper row context precede per-column target
    assert user_text.index("Instructions:") < user_text.index("Paper row context:")
    assert user_text.index("Paper row context:") < user_text.index("Extract: Cell line")
    assert "Rationale policy:" in user_text


def test_json_repair_handles_unescaped_newlines_and_single_dict_quotes():
    raw_with_newline = '{"proposed_value": "PEmax", "state": "found", "rationale": "- Line 1\n- Line 2", "calculation": null, "numeric_value_form": null, "quotes": []}'
    parsed, meta = _try_repair_json_with_metadata(raw_with_newline)
    assert parsed is not None
    assert parsed["proposed_value"] == "PEmax"
    assert "Line 1\n- Line 2" in parsed["rationale"]
    assert meta["parsed_from"] == "cleaned"

    # Single dict in quotes field should normalize into a 1-element list
    single_quote_payload = {
        "proposed_value": "PEmax",
        "state": "found",
        "rationale": "- Directly stated",
        "calculation": None,
        "numeric_value_form": None,
        "quotes": {"text": "We used PEmax.", "page": 3, "source_type": "direct_quote"},
    }
    normalized = _normalize_value_for_schema(single_quote_payload, TEXT_EXTRACTION_SCHEMA)
    assert isinstance(normalized["quotes"], list)
    assert len(normalized["quotes"]) == 1
    assert normalized["quotes"][0]["text"] == "We used PEmax."
