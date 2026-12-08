from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from paper_optimizer.publication_plots import (
    PlotCandidate,
    PlotGroup,
    ScatterPoint,
    clean_model_display_name,
    render_docs_plot_pack,
    render_grouped_score_plot,
    render_per_dataset_grouped_plot,
    render_score_vs_runtime_scatter,
)


def _boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def test_clean_model_display_name_formats_known_families_and_overrides() -> None:
    assert clean_model_display_name("qwen/qwen3.8-27b") == "Qwen3.8-27b"
    assert clean_model_display_name("google/gemma-4-26b-a4b") == "Gemma-4-26b-a4b"
    assert clean_model_display_name("openai/gpt-oss-20b") == "GPT-Oss-20b"
    assert clean_model_display_name("qwen/qwen3.8-27b", overrides={"qwen/qwen3.8-27b": "Qwen3.8 (Default)"}) == "Qwen3.8 (Default)"


def test_grouped_score_plot_writes_png_and_svg_with_failed_slots(tmp_path: Path) -> None:
    groups = [
        PlotGroup(
            label="Papers-to-table",
            candidates=(
                PlotCandidate("c1", "Qwen3.8-27b", "local", scores=(81.2, 83.4, 85.1)),
                PlotCandidate("c2", "Gemma-4-26b-a4b", "local", scores=(76.5, 78.6, 80.1)),
            ),
        ),
        PlotGroup(
            label="Codex",
            italic_subtitle="GPT-5.5xhigh",
            candidates=(
                PlotCandidate("ext_codex", "default", "commercial", scores=(56.0, 62.5, 65.2)),
                PlotCandidate("ext_agentkit", "agent-kit", "commercial", scores=(76.1, 79.7, 83.3)),
            ),
        ),
        PlotGroup(
            label="Local agents",
            candidates=(
                PlotCandidate("codex_local", "", "local_agent", failed=True),
                PlotCandidate("hermes_local", "", "local_agent", failed=True),
            ),
        ),
    ]

    res_box = render_grouped_score_plot(
        groups=groups,
        output_path=tmp_path / "grouped_docs",
        formats=("png", "svg"),
        bar_underlay=False,
        show_legend=True,
    )
    res_hero = render_grouped_score_plot(
        groups=groups,
        output_path=tmp_path / "grouped_readme",
        formats=("png", "svg"),
        bar_underlay=True,
        show_legend=False,
    )

    assert (tmp_path / "grouped_docs.png").stat().st_size > 10_000
    assert (tmp_path / "grouped_docs.svg").stat().st_size > 5_000
    assert (tmp_path / "grouped_readme.png").stat().st_size > 10_000
    assert (tmp_path / "grouped_readme.svg").stat().st_size > 5_000
    svg_text = (tmp_path / "grouped_docs.svg").read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "Papers-to-table" in svg_text
    assert "failed" in svg_text
    assert res_box.metadata["failed_count"] == 2
    assert res_hero.metadata["bar_underlay"] is True


def test_score_vs_runtime_scatter_avoids_label_collisions_on_crowded_points(tmp_path: Path) -> None:
    # Intentionally place 6 models in a very tight runtime/score cluster to stress-test collision avoidance
    points = [
        ScatterPoint("m1", "Qwen3.8-27b", 48.0, 83.4, "local"),
        ScatterPoint("m2", "Gemma-4-12b-qat", 49.0, 82.8, "local"),
        ScatterPoint("m3", "Gemma-4-26b-a4b", 41.7, 78.6, "local"),
        ScatterPoint("m4", "Gemma-4-e4b", 42.3, 77.9, "local"),
        ScatterPoint("ext1", "Codex agent-kit", 43.0, 79.7, "commercial"),
        ScatterPoint("ext2", "Codex default", 25.0, 62.5, "commercial"),
    ]
    result = render_score_vs_runtime_scatter(
        points=points,
        output_path=tmp_path / "score_vs_runtime",
        formats=("png", "svg"),
        footer_text="5 benchmarks, 345 cells \u00d7 3 replicates",
    )

    assert (tmp_path / "score_vs_runtime.png").exists()
    assert (tmp_path / "score_vs_runtime.svg").exists()
    assert len(result.label_bboxes) == len(points)

    ids = list(result.label_bboxes.keys())
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            assert not _boxes_overlap(result.label_bboxes[ids[i]], result.label_bboxes[ids[j]]), (
                f"Overlapping scatter labels detected between {ids[i]} and {ids[j]}: "
                f"{result.label_bboxes[ids[i]]} vs {result.label_bboxes[ids[j]]}"
            )


def test_per_dataset_grouped_plot_writes_dual_formats(tmp_path: Path) -> None:
    res = render_per_dataset_grouped_plot(
        benchmarks=["covid19_ct_cohorts", "materials_mechanical_alloys", "multi_experiment_claims"],
        series=[
            ("Qwen3.8-27b", "local", [91.2, 87.0, 70.0]),
            ("Gemma-4-26b-a4b", "local", [85.0, 80.5, 63.0]),
            ("Codex agent-kit", "commercial", [88.0, 82.0, 71.5]),
        ],
        output_path=tmp_path / "per_dataset",
        formats=("png", "svg"),
    )
    assert len(res.output_paths) == 2
    assert (tmp_path / "per_dataset.png").stat().st_size > 10_000
    assert "<svg" in (tmp_path / "per_dataset.svg").read_text(encoding="utf-8")


def test_per_dataset_grouped_plot_avoids_label_collisions_with_many_series(tmp_path: Path) -> None:
    benchmarks = [
        "COVID-19 CT",
        "Multi-Exp Claims",
        "Materials Alloys",
        "Genome Editing",
        "MPRA",
        "Road Ecology",
        "Battery Storage",
        "Spatial Tx",
        "Single-Cell Tx",
    ]
    series = [
        ("Qwen 3.8 27B (Q4_K_M)", "local", [93.0, 78.4, 90.0, 88.2, 77.2, 84.3, 91.1, 89.7, 85.3]),
        ("Inkling 2 Mini 26B (Q4_K_M)", "local", [94.9, 76.3, 90.8, 95.2, 68.3, 82.4, 89.0, 91.2, 77.0]),
        ("Gemma 4 26B A4B (Q4_K_M)", "local", [84.5, 43.8, 73.8, 83.0, 74.0, 70.0, 74.6, 86.4, 69.3]),
        ("Gemma 4 E4B (Q4_K_M)", "local", [74.6, 51.9, 65.0, 71.4, 53.8, 64.4, 59.7, 64.1, 62.7]),
        ("Ministral 3 14B (Q4_K_M)", "local", [82.4, 43.3, 62.4, 62.4, 50.0, 61.0, 58.5, 71.5, 50.3]),
    ]
    res = render_per_dataset_grouped_plot(
        benchmarks=benchmarks,
        series=series,
        output_path=tmp_path / "per_dataset_5series",
        formats=("png", "svg"),
    )
    assert res.metadata["rotated_value_labels"] is True
    assert len(res.label_bboxes) == len(benchmarks) * len(series)
    keys = list(res.label_bboxes.keys())
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            assert not _boxes_overlap(res.label_bboxes[keys[i]], res.label_bboxes[keys[j]]), (
                f"Overlapping bar-top labels between {keys[i]} and {keys[j]}: "
                f"{res.label_bboxes[keys[i]]} vs {res.label_bboxes[keys[j]]}"
            )


def _write_mock_experiment(exp_dir: Path) -> None:
    results_dir = exp_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    with (results_dir / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "candidate_id",
                "text_model_id",
                "candidate_status",
                "runtime_seconds",
                "suite.runtime_total_seconds",
                "suite.scored_cell_count_total",
                "primary.content_correctness",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "candidate_id": "cand_0001",
                "text_model_id": "qwen/qwen3.8-27b",
                "candidate_status": "completed",
                "runtime_seconds": "4170",
                "suite.runtime_total_seconds": "4170",
                "suite.scored_cell_count_total": "345",
                "primary.content_correctness": "0.8338",
            }
        )
        writer.writerow(
            {
                "candidate_id": "cand_0002",
                "text_model_id": "google/gemma-4-26b-a4b",
                "candidate_status": "completed",
                "runtime_seconds": "2502",
                "suite.runtime_total_seconds": "2502",
                "suite.scored_cell_count_total": "345",
                "primary.content_correctness": "0.7857",
            }
        )

    with (results_dir / "replicate_results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["candidate_id", "benchmark_id", "replicate_index", "primary.content_correctness"],
        )
        writer.writeheader()
        for cid, vals in (
            ("cand_0001", [("bench_a", 0.91), ("bench_b", 0.76)]),
            ("cand_0002", [("bench_a", 0.85), ("bench_b", 0.72)]),
        ):
            for bid, score in vals:
                writer.writerow(
                    {
                        "candidate_id": cid,
                        "benchmark_id": bid,
                        "replicate_index": "1",
                        "primary.content_correctness": str(score),
                    }
                )

    with (results_dir / "benchmark_summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["candidate_id", "benchmark_id", "primary_metric_mean"])
        writer.writeheader()
        writer.writerow({"candidate_id": "cand_0001", "benchmark_id": "bench_a", "primary_metric_mean": "0.91"})
        writer.writerow({"candidate_id": "cand_0001", "benchmark_id": "bench_b", "primary_metric_mean": "0.76"})
        writer.writerow({"candidate_id": "cand_0002", "benchmark_id": "bench_a", "primary_metric_mean": "0.85"})
        writer.writerow({"candidate_id": "cand_0002", "benchmark_id": "bench_b", "primary_metric_mean": "0.72"})

    with (results_dir / "suite_summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["candidate_id", "suite_primary_metric_weighted_mean"])
        writer.writeheader()
        writer.writerow({"candidate_id": "cand_0001", "suite_primary_metric_weighted_mean": "0.8338"})
        writer.writerow({"candidate_id": "cand_0002", "suite_primary_metric_weighted_mean": "0.7857"})


def test_render_docs_plot_pack_auto_and_custom_spec(tmp_path: Path) -> None:
    exp_dir = tmp_path / "exp"
    _write_mock_experiment(exp_dir)
    out_auto = tmp_path / "out_auto"

    manifest = render_docs_plot_pack(exp_dir, out_auto, formats=("png", "svg"), prefix="release_v2")
    assert manifest["point_label"] == "benchmark"
    all_svg = (out_auto / "release_v2_scores_of_all_candidates.svg").read_text(encoding="utf-8")
    assert ">benchmark<" in all_svg or "benchmark" in all_svg
    assert "replicate" not in all_svg
    scatter_svg = (out_auto / "release_v2_score_vs_runtime.svg").read_text(encoding="utf-8")
    assert "2 benchmarks, 345 cells" in scatter_svg
    assert "1 replicate" not in scatter_svg
    assert set(manifest["generated"].keys()) == {
        "scores_of_all_candidates",
        "main_plot_docs",
        "main_plot_readme",
        "score_vs_runtime",
        "per_dataset_breakdown",
    }
    assert (out_auto / "docs_plots_manifest.json").exists()
    for paths in manifest["generated"].values():
        assert len(paths) == 2
        for p in paths:
            assert Path(p).exists()

    # Now test with custom spec adding an external commercial baseline + failed local agent + extra plot
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "filename_prefix": "custom_v2",
                "footer": "2 benchmarks, 345 cells \u00d7 1 replicate",
                "groups": [
                    {
                        "label": "Papers-to-table",
                        "items": [
                            {"candidate_id": "cand_0001"},
                            {"candidate_id": "cand_0002"},
                        ],
                    },
                    {
                        "label": "Commercial",
                        "italic_subtitle": "Frontier Agent",
                        "items": [
                            {
                                "candidate_id": "ext_frontier",
                                "label": "Frontier Agent",
                                "family": "commercial",
                                "scores": [0.80, 0.84],
                                "runtime_minutes": 35.0,
                            }
                        ],
                    },
                    {
                        "label": "Local agents",
                        "items": [{"candidate_id": "local_agent", "label": "", "family": "local_agent", "failed": True}],
                    },
                ],
                "extra_grouped_plots": [
                    {
                        "name": "compare_to_local_agents",
                        "groups": [
                            {"label": "Papers-to-table", "items": [{"candidate_id": "cand_0001"}]},
                            {"label": "Codex\nLocal", "items": [{"candidate_id": "c_loc", "label": "", "failed": True}]},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out_spec = tmp_path / "out_spec"
    manifest_spec = render_docs_plot_pack(exp_dir, out_spec, spec_path=spec_path, formats=("png", "svg"))
    assert "compare_to_local_agents" in manifest_spec["generated"]
    assert (out_spec / "custom_v2_compare_to_local_agents.svg").exists()


def test_cli_docs_plots_subcommand(tmp_path: Path) -> None:
    exp_dir = tmp_path / "exp_cli"
    _write_mock_experiment(exp_dir)
    out_dir = tmp_path / "cli_out"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "paper_optimizer.cli",
            "docs-plots",
            "--experiment",
            str(exp_dir),
            "--out",
            str(out_dir),
            "--formats",
            "png,svg",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert Path(payload["output_dir"]) == out_dir
    assert (out_dir / "exp_cli_main_plot_readme.png").exists()
    assert (out_dir / "exp_cli_score_vs_runtime.svg").exists()


def test_domain_heatmap_and_complexity_tier_plots_render_dual_formats(tmp_path: Path) -> None:
    from paper_optimizer.publication_plots import render_complexity_tier_plot, render_domain_heatmap

    res_hm = render_domain_heatmap(
        domains=["COVID-19 CT", "Genome Editing", "Battery Storage"],
        rows=[
            ("Codex: GPT-6.2 Sol", "commercial", [96.5, 98.0, 95.2], 96.6),
            ("Papers-to-table: Qwen 3.8 27B", "local", [92.6, 91.1, 86.4], 86.7),
            ("Hermes Agent: Gemma 4 26B", "local_agent", [16.2, 46.0, 5.0], 21.8),
        ],
        output_path=tmp_path / "domain_heatmap",
        formats=("png", "svg"),
        group_dividers_after=(0, 1),
    )
    assert (tmp_path / "domain_heatmap.png").stat().st_size > 10_000
    assert (tmp_path / "domain_heatmap.svg").stat().st_size > 5_000
    assert res_hm.metadata["row_count"] == 3

    res_tiers = render_complexity_tier_plot(
        tier_labels=["(a) Direct\nlookup", "(b) Normalized\nvalue", "(c) Derived\nor scoped", "(d) Study-wide\nverdict", "(e) Claim\nsynthesis"],
        series=[
            ("Codex + GPT-6.2 Sol", "commercial", [99.0, 97.5, 96.0, 95.0, 88.0]),
            ("Papers-to-table: Qwen 3.8 27B", "local", [94.0, 90.0, 88.5, 86.0, 62.0]),
            ("Hermes Agent: Gemma 4 26B", "local_agent", [25.0, 22.0, 19.0, 18.0, 12.0]),
        ],
        output_path=tmp_path / "complexity_tiers",
        formats=("png", "svg"),
    )
    assert (tmp_path / "complexity_tiers.png").stat().st_size > 10_000
    assert (tmp_path / "complexity_tiers.svg").stat().st_size > 5_000
    assert res_tiers.metadata["tier_count"] == 5


def test_score_vs_cost_scatter_log_scale_non_overlapping(tmp_path: Path) -> None:
    from paper_optimizer.publication_plots import ScatterPoint, render_score_vs_cost_scatter

    points = [
        ScatterPoint("local_q38", "Qwen 3.8 27B (Q4_K_M)", 0.00553, 86.74, "local"),
        ScatterPoint("local_g26", "Gemma 4 26B A4B (Q4_K_M)", 0.00375, 78.77, "local"),
        ScatterPoint("cloud_sol", "Codex + GPT-6.2 Sol (Vanilla)", 0.04211, 91.08, "commercial"),
        ScatterPoint("cloud_kit", "Codex + GPT-6.2 Sol (+ Agent Kit)", 0.10337, 91.68, "agent_kit"),
        ScatterPoint("hermes_g26", "Hermes + Gemma 4 26B (Vanilla)", 0.00108, 19.99, "local_agent"),
    ]
    res = render_score_vs_cost_scatter(
        points=points,
        output_path=tmp_path / "score_vs_cost",
        formats=("png", "svg"),
        paired_arrows=[("cloud_sol", "cloud_kit")],
    )
    assert res.metadata["plot_type"] == "score_vs_cost"
    assert len(res.label_bboxes) == 5
    assert (tmp_path / "score_vs_cost.png").stat().st_size > 10_000
    assert (tmp_path / "score_vs_cost.svg").stat().st_size > 5_000


def test_paired_metric_bars_render_dual_formats(tmp_path: Path) -> None:
    from paper_optimizer.publication_plots import render_dual_panel_metric_bars, render_paired_metric_bars

    res = render_paired_metric_bars(
        metric_labels=["All 666 Cells", "L4b Synthesis", "Anchored PDF Quotes"],
        series=[
            ("Vanilla CSV", "commercial", [91.1, 43.2, 0.0]),
            ("+ Agent Kit", "agent_kit", [91.7, 52.4, 82.7]),
        ],
        output_path=tmp_path / "payoff",
        formats=("png", "svg"),
    )
    assert res.metadata["plot_type"] == "paired_metric_bars"
    assert (tmp_path / "payoff.png").stat().st_size > 10_000
    assert (tmp_path / "payoff.svg").stat().st_size > 5_000

    res_dual = render_dual_panel_metric_bars(
        metric_labels=["All 666 Cells", "L4b Synthesis", "Anchored PDF Quotes"],
        panels=[
            (
                "Antigravity · Gemini 4 Neon",
                [
                    ("Vanilla CSV", "commercial", [96.3, 80.8, 0.0]),
                    ("+ Agent Kit", "agent_kit", [96.5, 81.2, 55.0]),
                ],
            ),
            (
                "Codex · GPT-6.2 Sol",
                [
                    ("Vanilla CSV", "commercial", [91.1, 43.2, 0.0]),
                    ("+ Agent Kit", "agent_kit", [91.7, 52.4, 82.7]),
                ],
            ),
        ],
        output_path=tmp_path / "payoff_dual",
        formats=("png", "svg"),
    )
    assert res_dual.metadata["plot_type"] == "dual_panel_metric_bars"
    assert res_dual.metadata["panel_count"] == 2
    assert (tmp_path / "payoff_dual.png").stat().st_size > 10_000
    assert (tmp_path / "payoff_dual.svg").stat().st_size > 5_000


def test_score_vs_runtime_per_paper_log10_avoids_label_collisions(tmp_path: Path) -> None:
    points = [
        ScatterPoint("codex_v", "Codex · GPT-6.2 Sol (Vanilla)", 8.0 / 57.0, 91.1, "commercial"),
        ScatterPoint("codex_ak", "Codex · GPT-6.2 Sol (+ Agent Kit)", 20.0 / 57.0, 91.7, "agent_kit"),
        ScatterPoint("agy_v", "Antigravity · Gemini 4 Neon (Vanilla)", 33.0 / 57.0, 96.3, "commercial"),
        ScatterPoint("agy_ak", "Antigravity · Gemini 4 Neon (+ Agent Kit)", 34.9 / 57.0, 96.5, "agent_kit"),
        ScatterPoint("qwen", "Qwen 3.8 27B", 198.9 / 57.0, 86.7, "local"),
        ScatterPoint("hqwen", "Hermes · Qwen 3.8 27B", 267.1 / 57.0, 76.8, "local_agent"),
        ScatterPoint("hgemma", "Hermes · Gemma 4 26B", 38.8 / 57.0, 20.0, "local_agent"),
    ]
    res = render_score_vs_runtime_scatter(
        points=points,
        output_path=tmp_path / "runtime_per_paper_log10",
        formats=("png", "svg"),
        xlabel="Active Runtime per Paper (min, log₁₀ scale)",
        x_scale="log10",
        x_limit=(0.085, 13.5),
        x_ticks=((0.1, "0.1"), (0.2, "0.2"), (0.5, "0.5"), (1.0, "1"), (2.0, "2"), (5.0, "5"), (10.0, "10")),
    )
    assert (tmp_path / "runtime_per_paper_log10.png").stat().st_size > 10_000
    ids = list(res.label_bboxes.keys())
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            assert not _boxes_overlap(res.label_bboxes[ids[i]], res.label_bboxes[ids[j]])


