from __future__ import annotations

from backend.app.extraction.figures import _cell_request_looks_visual
from backend.app.extraction.prompts import resolve_answer_mode
from backend.app.matching import _extract_row_doi, _normalize_doi
from backend.app.metadata import extract_matching_metadata, resolve_metadata_field
from backend.app.parsing import _extract_title_from_lines
from backend.app.retrieval import (
    RetrievalChunk,
    _build_retrieval_query_policy,
    _evidence_aware_boost,
    _looks_identifier_query,
    _looks_numeric_query,
)
from backend.app.schemas import AnswerMode, SchemaFieldType


def test_titles_starting_with_cell_nature_or_science_are_preserved() -> None:
    for title in (
        "Cell-free synthesis of high-entropy alloy nanoparticles",
        "Nature of grain-boundary embrittlement in titanium alloys",
        "Science diplomacy and cross-border wildlife corridor governance",
    ):
        raw_text = f"Research Article\n\n{title}\n\nAlice Smith1, Bob Lee2\nAbstract\nWe investigate..."
        assert _extract_title_from_lines(raw_text) == title


def test_publisher_agnostic_mastheads_and_page_headers_rejected_as_titles() -> None:
    doc_dict = {
        "blocks": [
            {"page_number": 1, "block_type": "page_header", "text": "Journal of Solid State Electrochemistry"},
            {"page_number": 1, "block_type": "heading", "text": "Contents lists available at ExampleHost"},
            {"page_number": 1, "block_type": "heading", "text": "Journal homepage: www.example.org/locate/jmat"},
            {"page_number": 1, "block_type": "heading", "text": "ISSN 1234-5678"},
            {"page_number": 1, "block_type": "heading", "text": "https://example.org/articles/12345"},
            {
                "page_number": 1,
                "block_type": "heading",
                "text": "High-capacity silicon-carbon composite anodes for solid-state batteries",
            },
        ],
        "full_text": "High-capacity silicon-carbon composite anodes for solid-state batteries",
    }
    meta = extract_matching_metadata(doc_dict)
    assert meta.title == "High-capacity silicon-carbon composite anodes for solid-state batteries"


def test_structural_journal_candidate_detection_is_publisher_agnostic() -> None:
    resolution = resolve_metadata_field(
        "Journal",
        "Publication venue",
        {
            "blocks": [
                {
                    "page_number": 1,
                    "block_type": "paragraph",
                    "text": "Transactions on Energy Storage, Vol. 18, pp. 112-125 (ISSN 2345-6789)",
                }
            ],
            "full_text": "Transactions on Energy Storage, Vol. 18, pp. 112-125 (ISSN 2345-6789)",
        },
    )
    assert resolution is not None
    assert resolution.state == "found"
    assert "Transactions on Energy Storage" in (resolution.proposed_value or "")


def test_doi_normalization_and_url_extraction_are_publisher_agnostic() -> None:
    assert _normalize_doi("https://doi.org/10.1101/2024.01.02.123456v2") == "10.1101/2024.01.02.123456"
    assert _normalize_doi("10.48550/arXiv.2401.01234v3") == "10.48550/arxiv.2401.01234"
    assert _normalize_doi("10.21203/rs.3.rs-99999/v1") == "10.21203/rs.3.rs-99999"
    assert _normalize_doi("10.5281/zenodo.1234567.v2") == "10.5281/zenodo.1234567"
    # Crossref component suffixes (.001, .g001, .s001, .t001) strip to the article DOI
    assert _normalize_doi("10.7554/eLife.11305.001") == "10.7554/elife.11305"
    assert _normalize_doi("10.1371/journal.pone.0123456.g001") == "10.1371/journal.pone.0123456"
    # Numeric article IDs must not be stripped
    assert _normalize_doi("10.1038/s41467-025-60064-1") == "10.1038/s41467-025-60064-1"
    assert _normalize_doi("10.1016/j.actamat.2024.119999") == "10.1016/j.actamat.2024.119999"

    assert (
        _extract_row_doi({"Link": "https://publisher.example.org/doi/10.1016%2Fj.actamat.2024.119999"})
        == "10.1016/j.actamat.2024.119999"
    )
    assert _extract_row_doi({"Link": "https://publisher.example.org/articles/no-doi-here"}) is None


def test_retrieval_policy_and_boosts_are_domain_general_and_schema_aware() -> None:
    policy = _build_retrieval_query_policy(
        "Cycle life (N)",
        "Number of charge-discharge cycles before 80% capacity retention",
    )
    assert policy.heuristic_tags == ["count_like"]
    for forbidden in ("pairs", "pair", "combinations", "constructed", "plasmids", "barcodes", "episomal", "cloning"):
        assert forbidden not in policy.hint_terms

    # Schema field_type=number and parenthetical units trigger numeric query detection across domains
    assert _looks_numeric_query("Tensile yield (MPa)") is True
    assert _looks_numeric_query("Specific capacity (mAh/g)") is True
    assert _looks_numeric_query("Custom metric", field_type="number") is True
    assert _looks_numeric_query("Qualitative author comment", field_type="text") is False

    # Numeric evidence boost works for non-biology units
    materials_chunk = RetrievalChunk(
        chunk_id="c1",
        source_block_id="b1",
        chunk_type="paragraph",
        page_number=3,
        reading_order=1,
        display_text="The annealed alloy reached a yield strength of 945 MPa at 25 °C.",
        retrieval_text="The annealed alloy reached a yield strength of 945 MPa at 25 °C.",
    )
    assert _evidence_aware_boost("Yield strength (MPa)", materials_chunk, field_type="number") >= 0.12

    # Identifier detection covers general technical nouns without biology-only terms
    assert _looks_identifier_query("Cathode material or alloy") is True
    assert _looks_identifier_query("Software version") is True


def test_visual_and_synthesis_heuristics_are_domain_general() -> None:
    for col, desc in (
        ("SEM micrograph morphology", "Describe the grain structure shown in the micrograph"),
        ("XRD diffractogram phase", "Main crystalline phase in the diffractogram"),
        ("FTIR spectrum peak", "Primary absorption peak in the spectrum"),
        ("Study flowchart stages", "Stages depicted in the flowchart diagram"),
    ):
        assert _cell_request_looks_visual(col, desc) is True

    # Domain-specific protocol names do not silently force synthesis mode
    assert resolve_answer_mode("RNA library protocol", field_type=SchemaFieldType.text) == AnswerMode.concise
    assert (
        resolve_answer_mode(
            "RNA library protocol",
            field_type=SchemaFieldType.text,
            explicit_answer_mode="synthesis",
        )
        == AnswerMode.synthesis
    )
