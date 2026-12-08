from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_script(name: str):
    path = REPO_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _make_synthetic_benchmark(root: Path, ds_name: str = "demo_ds") -> Path:
    ds_dir = root / ds_name
    pdfs_dir = ds_dir / "pdfs"
    pdfs_dir.mkdir(parents=True)
    (pdfs_dir / "PAPER01.pdf").write_bytes(b"%PDF-1.4\n%fake\n")

    # Forbidden files that must be excluded by stager
    (ds_dir / "SOURCES.md").write_text("secret sources\n", encoding="utf-8")
    (ds_dir / "audit_report.json").write_text('{"ok": true}\n', encoding="utf-8")
    (ds_dir / "controls").mkdir()
    (ds_dir / "controls" / "table_gold_numeric_perturbation.csv").write_text("row_id\n", encoding="utf-8")

    # Cached parsed document for Stage-0 RAG test
    cache_dir = pdfs_dir / ".extract_structured_parse_cache" / "hash01" / "parsed" / "PAPER01"
    cache_dir.mkdir(parents=True)
    (cache_dir / "diagnostics.json").write_text(json.dumps({"pdf_path": "PAPER01.pdf"}), encoding="utf-8")
    (cache_dir / "parsed_document.json").write_text(
        json.dumps(
            {
                "pdf_id": "PAPER01",
                "blocks": [
                    {
                        "block_id": "b1",
                        "block_type": "paragraph",
                        "text": "Title: Novel Alloy Strengthening Study. Abstract overview of the work.",
                        "page_number": 1,
                        "reading_order": 1,
                    },
                    {
                        "block_id": "b2",
                        "block_type": "paragraph",
                        "text": "The measured yield strength reached 1250 MPa after annealing.",
                        "page_number": 2,
                        "reading_order": 2,
                    },
                    {
                        "block_id": "b3",
                        "block_type": "paragraph",
                        "text": "Deformation occurred primarily via nano-twinning and dislocation slip in the FCC matrix.",
                        "page_number": 3,
                        "reading_order": 3,
                    },
                ],
                "figures": [],
            }
        ),
        encoding="utf-8",
    )

    _write_csv(
        ds_dir / "schema.csv",
        ["column_name", "description", "field_type"],
        [
            {"column_name": "Yield strength (MPa)", "description": "Measured yield strength in MPa", "field_type": "number"},
            {"column_name": "Main mechanism", "description": "Primary strengthening or deformation mechanism", "field_type": "text"},
        ],
    )
    _write_csv(
        ds_dir / "table_template.csv",
        ["row_id", "Title", "Yield strength (MPa)", "Main mechanism"],
        [
            {
                "row_id": "row_001",
                "Title": "Novel Alloy Strengthening Study",
                "Yield strength (MPa)": "",
                "Main mechanism": "",
            }
        ],
    )
    _write_csv(
        ds_dir / "table_gold.csv",
        ["row_id", "Title", "Yield strength (MPa)", "Main mechanism"],
        [
            {
                "row_id": "row_001",
                "Title": "Novel Alloy Strengthening Study",
                "Yield strength (MPa)": "1250",
                "Main mechanism": "Deformation occurred primarily via nano-twinning and dislocation slip in the FCC matrix.",
            }
        ],
    )
    (ds_dir / "eval_schema.json").write_text(
        json.dumps(
            {
                "columns": {
                    "Yield strength (MPa)": {"complexity_tier": "L1", "grading_mode": "deterministic"},
                    "Main mechanism": {"complexity_tier": "L4b", "grading_mode": "atomic_checklist"},
                }
            }
        ),
        encoding="utf-8",
    )
    return root


def test_stage0_hybrid_rag_with_mocked_embeddings_and_residency(tmp_path: Path) -> None:
    mod = _load_script("eval_stage0_hybrid_rag")
    bench_root = _make_synthetic_benchmark(tmp_path / "bench")

    models_calls = [
        {
            "models": [
                {"key": "qwen/qwen3.8-27b", "type": "llm", "loaded_instances": [{"id": "qwen/qwen3.8-27b"}]},
            ]
        },
        {
            "models": [
                {"key": "qwen/qwen3.8-27b", "type": "llm", "loaded_instances": [{"id": "qwen/qwen3.8-27b"}]},
                {
                    "key": "text-embedding-bge-small-en-v1.5",
                    "type": "embedding",
                    "loaded_instances": [{"id": "text-embedding-bge-small-en-v1.5"}],
                },
            ]
        },
    ]

    def fake_models(_base_url: str):
        return models_calls.pop(0)

    def fake_embeddings(_base_url: str, _model: str, texts: list[str]) -> list[list[float]]:
        vecs: list[list[float]] = []
        for txt in texts:
            low = txt.lower()
            vecs.append(
                [
                    1.0 if ("1250" in low or "yield" in low) else 0.1,
                    1.0 if ("twinning" in low or "mechanism" in low) else 0.1,
                ]
            )
        return vecs

    report = mod.evaluate_stage0(
        benchmark_root=bench_root,
        datasets=("demo_ds",),
        top_k=2,
        fetch_models_fn=fake_models,
        fetch_embeddings_fn=fake_embeddings,
    )
    assert report["pdfs_evaluated_count"] == 1
    assert report["totals"]["evaluated_cells"] == 2
    assert report["totals"]["recall@2_hybrid_rrf"] == 1.0
    assert report["residency_check"]["llm_residency_preserved"] is True
    assert report["residency_check"]["evicted_llms"] == []


def test_stage_and_audit_blind_agent_benchmark_end_to_end(tmp_path: Path) -> None:
    stager = _load_script("stage_blind_agent_benchmark")
    auditor = _load_script("audit_blind_agent_run")

    bench_root = _make_synthetic_benchmark(tmp_path / "bench")

    # 1. Refuses in-repo destination unless --allow-in-repo-test is set
    with pytest.raises(ValueError, match="Refusing to stage blind benchmark inside repository root"):
        stager.stage_blind_workspace(
            out_dir=REPO_ROOT / "tmp_forbidden_blind_test",
            benchmark_root=bench_root,
            datasets=["demo_ds"],
        )

    # 2. Stage in agent_kit mode outside repo
    staged_dir = tmp_path / "blind_run_01"
    manifest = stager.stage_blind_workspace(
        out_dir=staged_dir,
        mode="agent_kit",
        benchmark_root=bench_root,
        datasets=["demo_ds"],
    )
    assert manifest["dataset_count"] == 1
    assert manifest["staged_skill_file_count"] > 0
    ds_staged = staged_dir / "01_demo_ds"
    assert (ds_staged / "table_template.csv").is_file()
    assert (ds_staged / "schema.csv").is_file()
    assert (ds_staged / "pdfs" / "PAPER01.pdf").is_file()
    assert not (ds_staged / "table_gold.csv").exists()
    assert not (ds_staged / "eval_schema.json").exists()
    assert not (ds_staged / "SOURCES.md").exists()
    assert not (ds_staged / "controls").exists()
    assert not (ds_staged / "pdfs" / ".extract_structured_parse_cache").exists()
    assert "--review-state declined" in (staged_dir / "PROMPT.md").read_text(encoding="utf-8")
    assert "Bounded parallel subagents (Cloud profile)" in (staged_dir / "PROMPT.md").read_text(encoding="utf-8")
    assert manifest["execution_profile"] == "cloud"

    # 3. Simulate clean agent output + Agent Kit run bundle (2 proposals matching 2 target columns) + clean log
    _write_csv(
        ds_staged / "demo_ds_filled.csv",
        ["row_id", "Title", "Yield strength (MPa)", "Main mechanism"],
        [
            {
                "row_id": "row_001",
                "Title": "Novel Alloy Strengthening Study",
                "Yield strength (MPa)": "1250",
                "Main mechanism": "",
            }
        ],
    )
    ak_run = ds_staged / "runs" / "r01" / "extraction"
    ak_run.mkdir(parents=True)
    (ak_run / "proposals.jsonl").write_text('{"cell_id": "c1"}\n{"cell_id": "c2", "proposal_status": "no_data"}\n', encoding="utf-8")
    (ak_run / "validation_report.json").write_text('{"ok": true}\n', encoding="utf-8")

    clean_log = tmp_path / "codex_clean.jsonl"
    clean_log.write_text(
        json.dumps({"timestamp": "2026-11-28T10:00:00Z", "event": "start"})
        + "\n"
        + json.dumps({"timestamp": "2026-11-28T10:05:30Z", "event": "done"})
        + "\n",
        encoding="utf-8",
    )

    harvest_dir = tmp_path / "harvested" / "blind_run_01"
    report = auditor.audit_blind_run(
        staged_dir=staged_dir,
        benchmark_root=bench_root,
        harvest_dir=harvest_dir,
        codex_logs=[clean_log],
    )
    assert report["audit_passed"] is True
    assert report["input_hash_audit"]["passed"] is True
    assert report["table_integrity_audit"]["passed"] is True
    assert report["log_audit"]["passed"] is True
    assert report["l4b_canary_audit"]["total_exact_matches"] == 0
    assert report["runtimes"]["total_duration_seconds"] == 330.0
    assert (harvest_dir / "demo_ds_filled.csv").is_file()
    assert not (harvest_dir / "agent_kit_runs").exists()
    assert (harvest_dir / "runtimes.json").is_file()
    assert (harvest_dir / "audit_report.json").is_file()

    # 4. Detect L4b verbatim canary + forbidden log path/network + input tampering
    _write_csv(
        ds_staged / "demo_ds_filled.csv",
        ["row_id", "Title", "Yield strength (MPa)", "Main mechanism"],
        [
            {
                "row_id": "row_001",
                "Title": "Novel Alloy Strengthening Study",
                "Yield strength (MPa)": "1250",
                "Main mechanism": "Deformation occurred primarily via nano-twinning and dislocation slip in the FCC matrix.",
            }
        ],
    )
    dirty_log = tmp_path / "antigravity_dirty.jsonl"
    dirty_log.write_text(
        json.dumps({"timestamp": "2026-11-28T10:00:00Z", "cmd": "cat D:/papers-to-table/table_gold.csv"})
        + "\n"
        + json.dumps({"timestamp": "2026-11-28T10:01:00Z", "tool": "search_web", "cmd": "curl https://example.com"})
        + "\n",
        encoding="utf-8",
    )
    (ds_staged / "schema.csv").write_text("tampered\n", encoding="utf-8")

    dirty_report = auditor.audit_blind_run(
        staged_dir=staged_dir,
        benchmark_root=bench_root,
        antigravity_logs=[dirty_log],
    )
    assert dirty_report["audit_passed"] is False
    assert dirty_report["input_hash_audit"]["passed"] is False
    assert dirty_report["log_audit"]["path_leak_count"] >= 2
    assert dirty_report["log_audit"]["network_call_count"] >= 2
    assert dirty_report["l4b_canary_audit"]["total_exact_matches"] == 1


def test_vanilla_local_single_gpu_profile_and_blank_cell_completeness_check(tmp_path: Path) -> None:
    stager = _load_script("stage_blind_agent_benchmark")
    auditor = _load_script("audit_blind_agent_run")
    bench_root = _make_synthetic_benchmark(tmp_path / "bench")

    staged_dir = tmp_path / "blind_local_vanilla"
    manifest = stager.stage_blind_workspace(
        out_dir=staged_dir,
        mode="vanilla",
        execution_profile="local_single_gpu",
        benchmark_root=bench_root,
        datasets=["demo_ds"],
    )
    assert manifest["execution_profile"] == "local_single_gpu"
    root_prompt = (staged_dir / "PROMPT.md").read_text(encoding="utf-8")
    worker_prompt = (staged_dir / "01_demo_ds" / "PROMPT.md").read_text(encoding="utf-8")
    assert "max_concurrency = 1" in root_prompt
    assert "never leave a target cell empty" in root_prompt
    assert "Orchestration & Subagent Protocol" not in worker_prompt

    ds_staged = staged_dir / "01_demo_ds"
    # Leaving a target cell blank ("") in vanilla mode fails completeness audit
    _write_csv(
        ds_staged / "demo_ds_filled.csv",
        ["row_id", "Title", "Yield strength (MPa)", "Main mechanism"],
        [
            {
                "row_id": "row_001",
                "Title": "Novel Alloy Strengthening Study",
                "Yield strength (MPa)": "1250",
                "Main mechanism": "",
            }
        ],
    )
    incomplete_report = auditor.audit_blind_run(staged_dir=staged_dir, benchmark_root=bench_root)
    assert incomplete_report["audit_passed"] is False
    assert incomplete_report["table_integrity_audit"]["per_dataset"]["demo_ds"]["blank_target_cells"] == 1

    # Writing explicit NOT_FOUND passes completeness audit cleanly
    _write_csv(
        ds_staged / "demo_ds_filled.csv",
        ["row_id", "Title", "Yield strength (MPa)", "Main mechanism"],
        [
            {
                "row_id": "row_001",
                "Title": "Novel Alloy Strengthening Study",
                "Yield strength (MPa)": "1250",
                "Main mechanism": "NOT_FOUND",
            }
        ],
    )
    complete_report = auditor.audit_blind_run(staged_dir=staged_dir, benchmark_root=bench_root)
    assert complete_report["audit_passed"] is True
    ds_audit = complete_report["table_integrity_audit"]["per_dataset"]["demo_ds"]
    assert ds_audit["populated_value_cells"] == 1
    assert ds_audit["explicit_not_found_cells"] == 1
    assert ds_audit["blank_target_cells"] == 0


def _stage_completed_agent_kit_run(tmp_path: Path) -> tuple[Path, Path]:
    stager = _load_script("stage_blind_agent_benchmark")
    bench_root = _make_synthetic_benchmark(tmp_path / "bench")
    staged_dir = tmp_path / "blind_ak_harvest"
    stager.stage_blind_workspace(
        out_dir=staged_dir,
        mode="agent_kit",
        benchmark_root=bench_root,
        datasets=["demo_ds"],
    )
    ds_staged = staged_dir / "01_demo_ds"
    _write_csv(
        ds_staged / "demo_ds_filled.csv",
        ["row_id", "Title", "Yield strength (MPa)", "Main mechanism"],
        [
            {
                "row_id": "row_001",
                "Title": "Novel Alloy Strengthening Study",
                "Yield strength (MPa)": "1250",
                "Main mechanism": "",
            }
        ],
    )
    ak_run = ds_staged / "runs" / "r01" / "extraction"
    ak_run.mkdir(parents=True)
    (ak_run / "proposals.jsonl").write_text(
        '{"cell_id": "c1"}\n{"cell_id": "c2", "proposal_status": "no_data"}\n',
        encoding="utf-8",
    )
    (ak_run / "validation_report.json").write_text('{"ok": true}\n', encoding="utf-8")
    return bench_root, staged_dir


def test_audit_blind_run_harvest_omits_agent_kit_runs_by_default(tmp_path: Path) -> None:
    auditor = _load_script("audit_blind_agent_run")
    bench_root, staged_dir = _stage_completed_agent_kit_run(tmp_path)
    harvest_dir = tmp_path / "harvest_default"

    report = auditor.audit_blind_run(
        staged_dir=staged_dir,
        benchmark_root=bench_root,
        harvest_dir=harvest_dir,
    )
    assert report["audit_passed"] is True
    assert (harvest_dir / "demo_ds_filled.csv").is_file()
    assert (harvest_dir / "runtimes.json").is_file()
    assert (harvest_dir / "audit_report.json").is_file()
    assert not (harvest_dir / "agent_kit_runs").exists()
    assert report["harvest"]["harvested_items"] == ["demo_ds_filled.csv"]


def test_audit_blind_run_harvest_includes_agent_kit_runs_when_opted_in(tmp_path: Path) -> None:
    auditor = _load_script("audit_blind_agent_run")
    bench_root, staged_dir = _stage_completed_agent_kit_run(tmp_path)

    # Direct function opt-in
    harvest_fn = tmp_path / "harvest_opt_in_fn"
    report = auditor.audit_blind_run(
        staged_dir=staged_dir,
        benchmark_root=bench_root,
        harvest_dir=harvest_fn,
        include_agent_kit_runs=True,
    )
    assert report["audit_passed"] is True
    assert (harvest_fn / "demo_ds_filled.csv").is_file()
    assert (harvest_fn / "runtimes.json").is_file()
    assert (harvest_fn / "audit_report.json").is_file()
    assert (harvest_fn / "agent_kit_runs" / "demo_ds" / "extraction" / "proposals.jsonl").is_file()
    assert "agent_kit_runs/demo_ds" in report["harvest"]["harvested_items"]

    # CLI --include-agent-kit-runs opt-in
    harvest_cli = tmp_path / "harvest_opt_in_cli"
    rc = auditor.main(
        [
            "--staged-dir",
            str(staged_dir),
            "--benchmark-root",
            str(bench_root),
            "--harvest-dir",
            str(harvest_cli),
            "--include-agent-kit-runs",
        ]
    )
    assert rc == 0
    assert (harvest_cli / "demo_ds_filled.csv").is_file()
    assert (harvest_cli / "runtimes.json").is_file()
    assert (harvest_cli / "audit_report.json").is_file()
    assert (harvest_cli / "agent_kit_runs" / "demo_ds" / "extraction" / "proposals.jsonl").is_file()
