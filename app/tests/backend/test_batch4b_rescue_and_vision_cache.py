from __future__ import annotations

import asyncio
import pathlib
from typing import Any

from backend.app.config import RetrievalConfig
from backend.app.extraction.figures import run_figure_review, should_run_recall_rescue


def test_c3_recall_rescue_skips_closed_world_inferred_strong() -> None:
    decision = should_run_recall_rescue(
        recall_rescue_enabled=True,
        rescue_already_used=False,
        state="inferred",
        support="inferred_from_evidence",
        quotes=[{"text": "Libraries were prepared using standard PCR amplification without barcoding.", "page": 4}],
        needs_more_evidence=False,
    )
    assert decision.eligible is False
    assert decision.skip_reason == "not_needed"


def test_c3_recall_rescue_still_triggers_on_unquoted_inferred_or_unclear() -> None:
    unquoted_inferred = should_run_recall_rescue(
        recall_rescue_enabled=True,
        rescue_already_used=False,
        state="inferred",
        support="inferred_from_evidence",
        quotes=[],
        needs_more_evidence=False,
    )
    assert unquoted_inferred.eligible is True
    assert unquoted_inferred.skip_reason is None
    assert "missing_usable_evidence" in unquoted_inferred.trigger_reasons

    unclear = should_run_recall_rescue(
        recall_rescue_enabled=True,
        rescue_already_used=False,
        state="unclear",
        support="no_evidence",
        quotes=[],
        per_paper_budget_remaining=2,
    )
    assert unclear.eligible is True
    assert unclear.skip_reason is None


def test_c3_recall_rescue_respects_per_paper_cap() -> None:
    capped = should_run_recall_rescue(
        recall_rescue_enabled=True,
        rescue_already_used=False,
        state="unclear",
        support="no_evidence",
        quotes=[],
        per_paper_budget_remaining=0,
    )
    assert capped.eligible is True
    assert capped.skip_reason == "per_paper_cap_reached"
    assert RetrievalConfig().recall_rescue_max_cells_per_paper == 2


def test_per_figure_vision_cache_reuses_structured_response(tmp_path: pathlib.Path) -> None:
    # Create a tiny valid PNG so _select_figure_image loads it cleanly
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10\x00\x00\x00\x10"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9ccddbf\xa0\x040Q\xa4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    crop_rel = "parsed/paper_1/figures/fig1.png"
    crop_abs = tmp_path / crop_rel
    crop_abs.parent.mkdir(parents=True, exist_ok=True)
    crop_abs.write_bytes(png_bytes)

    doc_dict = {
        "blocks": [],
        "figures": [
            {
                "figure_id": "Figure 1",
                "page_number": 2,
                "caption_text": "Figure 1. Stress-strain curves of annealed alloys.",
                "crop_path": crop_rel,
                "full_page_path": crop_rel,
            }
        ],
    }

    class _CountingVisionProvider:
        def __init__(self) -> None:
            self.calls = 0

        async def vision_complete_structured(self, **kwargs: Any) -> dict[str, Any]:
            self.calls += 1
            return {
                "state": "found",
                "proposed_value": "945 MPa",
                "figure_description": "Figure 1 shows a yield strength peak at 945 MPa.",
                "rationale": "Read from Figure 1 curve.",
            }

    provider = _CountingVisionProvider()
    vision_cache: dict[tuple[str, str, str, str, str], dict] = {}
    attempts_first: list[dict] = []
    attempts_second: list[dict] = []

    async def _run() -> tuple[list, list]:
        first = await run_figure_review(
            proposal_id="prop_1",
            run_id="run_1",
            pdf_id="paper_1",
            column_name="Yield strength (MPa)",
            column_description="Room-temperature yield strength",
            doc_dict=doc_dict,
            run_dir=tmp_path,
            provider=provider,  # type: ignore[arg-type]
            text_model_id="qwen/qwen3.8-27b",
            vision_model_id="qwen/qwen3.8-27b",
            planner_enabled=False,
            attempt_diagnostics=attempts_first,
            vision_cache=vision_cache,
        )
        second = await run_figure_review(
            proposal_id="prop_2",
            run_id="run_1",
            pdf_id="paper_1",
            column_name="Yield strength (MPa)",
            column_description="Room-temperature yield strength",
            doc_dict=doc_dict,
            run_dir=tmp_path,
            provider=provider,  # type: ignore[arg-type]
            text_model_id="qwen/qwen3.8-27b",
            vision_model_id="qwen/qwen3.8-27b",
            planner_enabled=False,
            attempt_diagnostics=attempts_second,
            vision_cache=vision_cache,
        )
        return first, second

    first_hits, second_hits = asyncio.run(_run())
    assert provider.calls == 1
    assert len(first_hits) == 1 and first_hits[0].proposed_value == "945 MPa"
    assert len(second_hits) == 1 and second_hits[0].proposed_value == "945 MPa"
    assert attempts_first[0]["cache_hit"] is False
    assert attempts_first[0]["attempted"] is True
    assert attempts_second[0]["cache_hit"] is True
    assert attempts_second[0]["attempted"] is False
