from __future__ import annotations

import json
from pathlib import Path

from paper_eval.aggregate import build_run_summary, comparison_row_from_summary
from paper_eval.contracts import GoldDataset, JudgeConfig, JudgeRequest, ScoredCell
from paper_eval.judge import LMStudioTextJudge, judge_record_from_result
from paper_eval.run_loader import load_run


def test_run_loader_propagates_quantization_provenance(tmp_path: Path) -> None:
    run_dir = tmp_path / "run_quant_01"
    (run_dir / "proposals").mkdir(parents=True)
    (run_dir / "summaries").mkdir(parents=True)
    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "artifact_schema_version": "main_run_bundle",
                "run_id": "run_quant_01",
                "status": "completed",
                "run_mode": "normal",
                "provider_token": "lm_studio",
                "provider_text_model_id": "qwen/qwen3.8-27b",
                "provider_text_model_quantization": "Q4_K_M",
                "provider_text_model_file": "Qwen3.8-27B-Q4_K_M.gguf",
                "provider_text_model_params": "27B",
                "provider_text_model_size_bytes": 17500000000,
                "provider_vision_model_id": "qwen/qwen3.8-27b",
                "provider_vision_model_quantization": "Q4_K_M",
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "proposals" / "proposals.jsonl").write_text("", encoding="utf-8")

    loaded = load_run(run_dir)
    assert loaded.metadata.text_model_quantization == "Q4_K_M"
    assert loaded.metadata.text_model_file == "Qwen3.8-27B-Q4_K_M.gguf"
    assert loaded.metadata.text_model_params == "27B"
    assert loaded.metadata.text_model_size_bytes == 17500000000
    assert loaded.metadata.vision_model_quantization == "Q4_K_M"

    gold = GoldDataset(source_path=tmp_path / "gold.csv", sheet_name=None, cells=[])
    summary = build_run_summary(loaded, gold, [])
    row = comparison_row_from_summary(summary)
    assert row["text_model_quantization"] == "Q4_K_M"
    assert row["text_model_file"] == "Qwen3.8-27B-Q4_K_M.gguf"
    assert row["text_model_params"] == "27B"
    assert row["text_model_size_bytes"] == 17500000000
    assert row["vision_model_quantization"] == "Q4_K_M"


def test_lm_studio_judge_captures_quantization_from_models_endpoint(monkeypatch) -> None:
    cfg = JudgeConfig(
        label="judge_a",
        provider="lm_studio",
        model_id="google/gemma-4-26b-a4b",
        api_base="http://127.0.0.1:1234/v1",
    )
    judge = LMStudioTextJudge(cfg)

    monkeypatch.setattr(
        judge,
        "_list_rest_models",
        lambda: {
            "models": [
                {
                    "key": "google/gemma-4-26b-a4b",
                    "quantization": {"name": "Q4_0", "bits": 4},
                    "loaded_instances": [{"id": "google/gemma-4-26b-a4b"}],
                }
            ]
        },
    )
    monkeypatch.setattr(judge, "_is_model_loaded", lambda _m: True)

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return json.dumps(
                {
                    "model": "google/gemma-4-26b-a4b",
                    "choices": [{"message": {"content": '{"verdict":"correct","rationale_label":"match"}'}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                }
            ).encode("utf-8")

    monkeypatch.setattr("paper_eval.judge._urlopen_with_timeout", lambda _req, _t: _FakeResp())

    req = JudgeRequest(
        run_id="r1",
        row_id="row1",
        column_name="Finding",
        cell_id="c1",
        gold_value="alpha",
        proposed_value="alpha",
        field_description="Main finding",
        evidence_excerpt="alpha",
        normalized_gold="alpha",
        normalized_proposed="alpha",
        prompt_version="v1",
        prompt_hash="h1",
        input_hash="i1",
        was_truncated=False,
    )
    resp = judge.judge(req)
    assert resp.metadata["judge_quantization"] == "Q4_0"

    record = judge_record_from_result(judge_config=cfg, judge_request=req, judge_response=resp)
    assert record.judge_quantization == "Q4_0"

    cell = ScoredCell(
        record_kind="gold_cell",
        run_id="r1",
        row_id="row1",
        column_name="Finding",
        cell_id="c1",
        gold_value="alpha",
        proposed_value="alpha",
        field_type="text",
        scoring_policy="judge",
        is_gold_present=True,
        is_gold_empty=False,
        was_scored=True,
        is_correct=True,
        join_status="matched",
        comparison_kind="text",
        evidence_outcome="valid",
        proposal_count=1,
        anchor_valid=True,
        evidence_present_but_unvalidated=False,
        judge_results={"judge_a": {"verdict": "correct", "judge_quantization": "Q4_0", "response_mode": "json_schema"}},
    )
    from paper_eval.aggregate import _build_judge_summary

    summary = _build_judge_summary([cell])
    assert summary["judge_quantizations"] == {"judge_a": "Q4_0"}
