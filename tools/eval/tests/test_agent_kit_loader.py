from __future__ import annotations

import json
from pathlib import Path

import pytest

from paper_eval.cli import main as eval_main
from paper_eval.errors import ContractError
from paper_eval.run_loader import load_agent_kit_run


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(item) for item in records) + "\n", encoding="utf-8")


def test_load_agent_kit_run_loads_proposals_and_evidence(tmp_path: Path) -> None:
    run_dir = tmp_path / "agent_kit_run"
    _write_jsonl(
        run_dir / "extraction" / "proposals.jsonl",
        [
            {
                "run_id": "ak_demo",
                "proposal_id": "prop_1",
                "row_id": "row_1",
                "column_name": "Finding",
                "cell_id": "row_1::Finding",
                "pdf_id": "paper_a",
                "proposed_value": "42",
                "proposal_status": "value_proposed",
                "evidence_status": "direct_strong",
                "review_bucket": "ready",
                "reason_codes": ["direct"],
                "primary_evidence_id": "ev_1",
                "evidence_ids": ["ev_1"],
            }
        ],
    )
    _write_jsonl(
        run_dir / "extraction" / "evidence.jsonl",
        [
            {
                "evidence_schema_version": "main_evidence",
                "evidence_id": "ev_1",
                "pdf_id": "paper_a",
                "page_number": 2,
                "source_type": "direct_quote",
                "quote_text": "The measured count was 42.",
            }
        ],
    )
    (run_dir / "extraction" / "extraction_summary.json").write_text(
        json.dumps({"run_id": "ak_demo"}), encoding="utf-8"
    )

    loaded = load_agent_kit_run(run_dir)
    assert loaded.metadata.run_id == "ak_demo"
    assert loaded.metadata.run_mode == "agent_kit"
    assert len(loaded.proposals) == 1
    assert loaded.proposals[0].proposed_value == "42"
    assert len(loaded.proposals[0].evidence_items) == 1
    assert loaded.proposals[0].evidence_items[0].page == 2
    assert loaded.proposals[0].evidence_items[0].quote_text == "The measured count was 42."


def test_load_agent_kit_run_requires_proposals_jsonl(tmp_path: Path) -> None:
    run_dir = tmp_path / "empty_ak_run"
    run_dir.mkdir(parents=True)
    with pytest.raises(ContractError, match="extraction/proposals.jsonl"):
        load_agent_kit_run(run_dir)


def test_cli_evaluates_agent_kit_run_bundle(tmp_path: Path) -> None:
    run_dir = tmp_path / "agent_kit_run"
    _write_jsonl(
        run_dir / "extraction" / "proposals.jsonl",
        [
            {
                "run_id": "ak_cli_demo",
                "proposal_id": "prop_1",
                "row_id": "row_1",
                "column_name": "Count",
                "cell_id": "row_1::Count",
                "pdf_id": "paper_a",
                "proposed_value": 42,
                "proposal_status": "value_proposed",
                "evidence_status": "direct_strong",
                "review_bucket": "ready",
                "reason_codes": ["direct"],
                "primary_evidence_id": "ev_1",
                "evidence_ids": ["ev_1"],
            }
        ],
    )
    _write_jsonl(
        run_dir / "extraction" / "evidence.jsonl",
        [
            {
                "evidence_schema_version": "main_evidence",
                "evidence_id": "ev_1",
                "pdf_id": "paper_a",
                "page_number": 1,
                "source_type": "direct_quote",
                "quote_text": "The count was 42.",
                "page_text": "Methods. The count was 42. End.",
            }
        ],
    )
    gold_path = tmp_path / "table_gold.csv"
    gold_path.write_text("row_id,Count\nrow_1,42\n", encoding="utf-8")
    schema_path = tmp_path / "eval_schema.json"
    schema_path.write_text(
        json.dumps({"columns": [{"name": "Count", "field_type": "number", "scoring_policy": "deterministic"}]}),
        encoding="utf-8",
    )
    out_dir = tmp_path / "eval_out"

    exit_code = eval_main(
        [
            "evaluate",
            "--agent-kit-run",
            str(run_dir),
            "--gold",
            str(gold_path),
            "--schema",
            str(schema_path),
            "--out",
            str(out_dir),
        ]
    )
    assert exit_code == 0
    summary = json.loads((out_dir / "per-run" / "agent_kit_run" / "run_summary.json").read_text(encoding="utf-8"))
    assert summary["scored"] is True
    assert summary["metrics"]["content_correctness"] == 1.0
    assert summary["metrics"]["evidence_grounding_precision"] == 1.0
