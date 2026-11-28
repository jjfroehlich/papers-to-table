from __future__ import annotations

import csv
import json
from pathlib import Path

from paper_optimizer.contracts import CandidateResult
from paper_optimizer.publication_plots import format_candidate_label, render_docs_plot_pack
from paper_optimizer.results import ResultsWriter


def test_results_writer_persists_quantization_columns(tmp_path: Path) -> None:
    exp_dir = tmp_path / "exp_quant"
    writer = ResultsWriter(exp_dir)
    result = CandidateResult(
        schema_version="v1",
        experiment_id="exp_quant",
        study_type="compare",
        benchmark_id="bench_demo",
        candidate_id="cand_q38",
        parent_candidate_id=None,
        round_index=0,
        candidate_hash="abc123",
        candidate_manifest_path="",
        candidate_bundle_dir="",
        prompt_bundle_id="default",
        text_model_id="qwen/qwen3.8-27b",
        vision_model_id="qwen/qwen3.8-27b",
        text_model_quantization="Q4_K_M",
        text_model_file="Qwen3.8-27B-Q4_K_M.gguf",
        text_model_params="27B",
        text_model_size_bytes=17500000000,
        vision_model_quantization="Q4_K_M",
        optimizer_knobs_flat={},
        primary_metrics={"content_correctness": 0.85},
        guardrail_metrics={},
        diagnostic_metrics={"scored_cell_count": 50.0},
        scored=True,
        score_status="scored",
        runtime_seconds=120.0,
        candidate_status="completed",
    )
    writer.append_result(result)
    writer.write_replicate_results([result])

    with (exp_dir / "results" / "results.csv").open("r", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["text_model_quantization"] == "Q4_K_M"
    assert rows[0]["text_model_file"] == "Qwen3.8-27B-Q4_K_M.gguf"
    assert rows[0]["text_model_params"] == "27B"
    assert rows[0]["text_model_size_bytes"] == "17500000000"
    assert rows[0]["vision_model_quantization"] == "Q4_K_M"

    out_plots = tmp_path / "plots_out"
    manifest = render_docs_plot_pack(exp_dir, out_plots, formats=("svg",))
    assert manifest["candidate_provenance"]["cand_q38"] == {
        "text_model_id": "qwen/qwen3.8-27b",
        "quantization": "Q4_K_M",
        "model_file": "Qwen3.8-27B-Q4_K_M.gguf",
        "model_params": "27B",
    }
    written_manifest = json.loads((out_plots / "docs_plots_manifest.json").read_text(encoding="utf-8"))
    assert written_manifest["candidate_provenance"]["cand_q38"]["quantization"] == "Q4_K_M"


def test_format_candidate_label_optional_quantization() -> None:
    assert format_candidate_label("Qwen3.8-27b", quantization="Q4_K_M", include_quantization=False) == "Qwen3.8-27b"
    assert (
        format_candidate_label("Qwen3.8-27b", quantization="Q4_K_M", include_quantization=True)
        == "Qwen3.8-27b\n(Q4_K_M)"
    )
    # Does not duplicate if already present
    assert (
        format_candidate_label("Qwen3.8-27b (Q4_K_M)", quantization="Q4_K_M", include_quantization=True)
        == "Qwen3.8-27b (Q4_K_M)"
    )
