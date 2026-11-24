from __future__ import annotations

from backend.app.retrieval import (
    _split_table_block_into_subtables,
    _update_section_hierarchy,
    build_chunks_from_parsed_doc,
)


def test_large_markdown_table_splits_into_header_bound_subtables() -> None:
    rows = "\n".join(
        f"| Alloy-{i:02d} | {400 + i * 10} MPa | {600 + i * 12} MPa | {10 + i}% | Annealed at {500 + i * 5} C |"
        for i in range(1, 21)
    )
    table_text = (
        "Table 2. Mechanical properties of tested alloys.\n\n"
        "| Alloy | YS | UTS | Elongation | Treatment |\n"
        "|---|---|---|---|---|\n"
        f"{rows}"
    )
    subtables = _split_table_block_into_subtables(table_text, min_chars=500, rows_per_chunk=8)
    assert len(subtables) == 3
    for sub in subtables:
        assert "Table 2. Mechanical properties" in sub
        assert "| Alloy | YS | UTS | Elongation | Treatment |" in sub
        assert "|---|---|---|---|---|" in sub
    assert "Alloy-01" in subtables[0]
    assert "Alloy-09" in subtables[1]
    assert "Alloy-20" in subtables[2]


def test_small_table_is_not_split() -> None:
    small_table = "| Metric | Value |\n|---|---|\n| N | 40 |"
    assert _split_table_block_into_subtables(small_table) == [small_table]


def test_hierarchical_section_context_preserves_enumerated_parent_scope() -> None:
    parent, is_enum, sec = _update_section_hierarchy("Experiment 2", None, False)
    assert (parent, is_enum, sec) == ("Experiment 2", True, "Experiment 2")

    parent, is_enum, sec = _update_section_hierarchy("Method", parent, is_enum)
    assert (parent, is_enum, sec) == ("Experiment 2", True, "Experiment 2 > Method")

    parent, is_enum, sec = _update_section_hierarchy("Participants", parent, is_enum)
    assert (parent, is_enum, sec) == ("Experiment 2", True, "Experiment 2 > Participants")

    # Next enumerated scope replaces parent cleanly
    parent, is_enum, sec = _update_section_hierarchy("Experiment 3", parent, is_enum)
    assert (parent, is_enum, sec) == ("Experiment 3", True, "Experiment 3")

    # Top-level reset heading clears enumerated scope
    parent, is_enum, sec = _update_section_hierarchy("General Discussion", parent, is_enum)
    assert (parent, is_enum, sec) == ("General Discussion", False, "General Discussion")


def test_build_chunks_propagates_hierarchy_and_preserves_table_source_block_id() -> None:
    rows = "\n".join(
        f"| Sample-{i:02d} | {100 + i} mAh/g | {95 + (i % 5)}% | {500 + i * 10} cycles | Cathode coating variant {i} |"
        for i in range(1, 18)
    )
    doc_dict = {
        "blocks": [
            {"block_id": "b1", "block_type": "section_heading", "page_number": 2, "reading_order": 1, "text": "Experiment 1"},
            {"block_id": "b2", "block_type": "section_heading", "page_number": 2, "reading_order": 2, "text": "Participants"},
            {"block_id": "b3", "block_type": "paragraph", "page_number": 2, "reading_order": 3, "text": "Fifty-one participants were analyzed."},
            {
                "block_id": "b4",
                "block_type": "table_region",
                "page_number": 3,
                "reading_order": 4,
                "text": f"Table 1. Cycle metrics.\n\n| Sample | Capacity | Retention | Life | Notes |\n|---|---|---|---|---|\n{rows}",
            },
        ]
    }
    chunks = build_chunks_from_parsed_doc(doc_dict)
    para = next(c for c in chunks if c.source_block_id == "b3")
    assert para.section_context == "Experiment 1 > Participants"
    assert "[Section: Experiment 1 > Participants]" in para.retrieval_text

    table_chunks = [c for c in chunks if c.source_block_id == "b4"]
    assert len(table_chunks) == 3
    assert len({c.chunk_id for c in table_chunks}) == 3
    assert all(c.chunk_type == "table_region" for c in table_chunks)
    assert all("| Sample | Capacity | Retention | Life | Notes |" in c.display_text for c in table_chunks)
