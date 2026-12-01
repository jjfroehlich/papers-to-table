#!/usr/bin/env python3
"""Reproducibly render the 9-dataset Q4_K_M release figures from on-disk optimizer runs."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
OPTIMIZER_ROOT = REPO_ROOT / "tools" / "optimizer"
if str(OPTIMIZER_ROOT) not in sys.path:
    sys.path.insert(0, str(OPTIMIZER_ROOT))

from paper_optimizer.publication_plots import (  # noqa: E402
    PlotCandidate,
    PlotGroup,
    ScatterPoint,
    render_grouped_score_plot,
    render_per_dataset_grouped_plot,
    render_score_vs_runtime_scatter,
)

BENCHMARKS: tuple[tuple[str, str, str], ...] = (
    ("covid19_ct_cohorts", "COVID-19 CT", "dev"),
    ("multi_experiment_claims", "Multi-Exp Claims", "dev"),
    ("materials_mechanical_alloys", "Materials Alloys", "dev"),
    ("genome_editing_tools", "Genome Editing", "dev"),
    ("massively_parallel_reporter_assays", "MPRA", "dev"),
    ("road_ecology_crossings", "Road Ecology", "holdout"),
    ("electrochemical_energy_storage", "Battery Storage", "holdout"),
    ("spatial_transcriptomics", "Spatial Tx", "holdout"),
    ("single_cell_transcriptomics", "Single-Cell Tx", "holdout"),
)

MODEL_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "qwen38_27b",
        "tick_label": "Qwen 3.8 27B\n(Q4_K_M)",
        "inline_label": "Qwen 3.8 27B (Q4_K_M)",
        "runs": (
            "tools/optimizer/runs/q38d2",
            "tools/optimizer/runs/q38c1",
            "tools/optimizer/runs/q38h4",
        ),
        "default_quantization": "Q4_K_M",
    },
    {
        "key": "inkling2_mini",
        "tick_label": "Inkling 2 Mini 26B\n(Q4_K_M)",
        "inline_label": "Inkling 2 Mini 26B (Q4_K_M)",
        "runs": ("tools/optimizer/runs/f_ink",),
        "default_quantization": "Q4_K_M",
    },
    {
        "key": "gemma4_26b",
        "tick_label": "Gemma 4 26B A4B\n(Q4_K_M)",
        "inline_label": "Gemma 4 26B A4B (Q4_K_M)",
        "runs": ("tools/optimizer/runs/f_g26",),
        "default_quantization": "Q4_K_M",
    },
    {
        "key": "gemma4_e4b",
        "tick_label": "Gemma 4 E4B\n(Q4_K_M)",
        "inline_label": "Gemma 4 E4B (Q4_K_M)",
        "runs": ("tools/optimizer/runs/f_ge4",),
        "default_quantization": "Q4_K_M",
    },
    {
        "key": "ministral3_14b",
        "tick_label": "Ministral 3 14B\n(Q4_K_M)",
        "inline_label": "Ministral 3 14B (Q4_K_M)",
        "runs": ("tools/optimizer/runs/f_m14",),
        "default_quantization": "Q4_K_M",
    },
)


def _find_experiment_results_dir(run_rel: str) -> Path:
    run_dir = REPO_ROOT / run_rel
    direct = run_dir / "dev_check" / "experiment" / "results"
    if direct.is_dir():
        return direct
    matches = sorted(run_dir.rglob("benchmark_summary.csv"))
    if not matches:
        raise FileNotFoundError(f"Could not find benchmark_summary.csv under {run_rel}")
    return matches[0].parent


def _load_model_metrics(spec: dict[str, Any]) -> dict[str, Any]:
    per_dataset: dict[str, dict[str, float]] = {}
    quantization: str | None = None
    model_file: str | None = None
    model_params: str | None = None

    for run_rel in spec["runs"]:
        results_dir = _find_experiment_results_dir(run_rel)
        with (results_dir / "benchmark_summary.csv").open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                bid = row["benchmark_id"].strip()
                score_pct = float(row["primary_metric_mean"]) * 100.0
                cells = float(row["scored_cell_count_total"])
                runtime_s = float(row["runtime_total_seconds"])
                per_dataset[bid] = {
                    "score_pct": score_pct,
                    "cells": cells,
                    "runtime_seconds": runtime_s,
                }

        results_csv = results_dir / "results.csv"
        if results_csv.is_file():
            with results_csv.open("r", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    quantization = quantization or (row.get("text_model_quantization") or "").strip() or None
                    model_file = model_file or (row.get("text_model_file") or "").strip() or None
                    model_params = model_params or (row.get("text_model_params") or "").strip() or None

    total_runtime_seconds = sum(v["runtime_seconds"] for v in per_dataset.values())

    ordered_scores: list[float] = []
    dev_num = dev_den = hold_num = hold_den = 0.0
    per_dataset_pct: dict[str, float] = {}
    for bid, _short, split in BENCHMARKS:
        entry = per_dataset[bid]
        score = entry["score_pct"]
        cells = entry["cells"]
        ordered_scores.append(score)
        per_dataset_pct[bid] = round(score, 2)
        if split == "dev":
            dev_num += score * cells
            dev_den += cells
        else:
            hold_num += score * cells
            hold_den += cells

    total_cells = dev_den + hold_den
    weighted_mean = (dev_num + hold_num) / total_cells if total_cells else 0.0
    unweighted_mean = sum(ordered_scores) / len(ordered_scores)
    return {
        "key": spec["key"],
        "tick_label": spec["tick_label"],
        "inline_label": spec["inline_label"],
        "source_runs": list(spec["runs"]),
        "quantization": quantization or spec["default_quantization"],
        "model_file": model_file,
        "model_params": model_params,
        "weighted_mean_pct": round(weighted_mean, 2),
        "unweighted_mean_pct": round(unweighted_mean, 2),
        "dev_weighted_pct": round(dev_num / dev_den, 2) if dev_den else 0.0,
        "holdout_weighted_pct": round(hold_num / hold_den, 2) if hold_den else 0.0,
        "runtime_minutes": round(total_runtime_seconds / 60.0, 1),
        "scored_cells": int(round(total_cells)),
        "ordered_scores_pct": ordered_scores,
        "per_dataset_pct": per_dataset_pct,
    }


def _load_calibration_controls() -> dict[str, list[float]]:
    gold_scores: list[float] = []
    distractor_scores: list[float] = []
    for bid, _short, _split in BENCHMARKS:
        audit_path = REPO_ROOT / "benchmark_datasets" / bid / "audit_report.json"
        data = json.loads(audit_path.read_text(encoding="utf-8"))
        gold_scores.append(float(data["positive_gold_control"]["content_correctness"]) * 100.0)
        distractor_scores.append(
            float(data["negative_control_within_paper_distractor"]["content_correctness"]) * 100.0
        )

    claim_perturb_scores: list[float] = []
    for bid, _short, split in BENCHMARKS:
        if split != "dev":
            continue
        csv_path = REPO_ROOT / "tools" / "optimizer" / "runs" / "ft_j2_ctrl" / bid / "compare" / "runs_comparison.csv"
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            raise ValueError(f"Empty runs_comparison.csv at {csv_path}")
        claim_perturb_scores.append(float(rows[0]["checklist_score_mean"]) * 100.0)

    return {
        "gold_control": gold_scores,
        "within_paper_distractor": distractor_scores,
        "claim_perturbation_l4b": claim_perturb_scores,
    }


def _rel_posix(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()


def render_release_pack(output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    models = [_load_model_metrics(spec) for spec in MODEL_SPECS]
    controls = _load_calibration_controls()

    model_candidates = tuple(
        PlotCandidate(
            candidate_id=m["key"],
            label=m["tick_label"],
            family="local",
            scores=tuple(m["ordered_scores_pct"]),
        )
        for m in models
    )
    control_candidates = (
        PlotCandidate(
            candidate_id="ctrl_gold",
            label="Gold\ncontrol",
            family="control",
            scores=tuple(controls["gold_control"]),
        ),
        PlotCandidate(
            candidate_id="ctrl_distractor",
            label="Within-paper\ndistractor",
            family="control",
            scores=tuple(controls["within_paper_distractor"]),
        ),
        PlotCandidate(
            candidate_id="ctrl_claim_perturb",
            label="Claim perturb.\n(L4b)",
            family="control",
            scores=tuple(controls["claim_perturbation_l4b"]),
        ),
    )

    res_all = render_grouped_score_plot(
        groups=[
            PlotGroup(label="Papers-to-table (9 domains)", candidates=model_candidates),
            PlotGroup(label="Controls", candidates=control_candidates),
        ],
        output_path=output_dir / "9dataset_scores_all_candidates",
        formats=("png", "svg"),
        bar_underlay=False,
        show_legend=True,
        point_label="benchmark",
        rotate_labels=35,
        figsize=(13.2, 6.4),
    )

    res_readme = render_grouped_score_plot(
        groups=[
            PlotGroup(label="Papers-to-table (9 domains, Q4_K_M)", candidates=model_candidates),
        ],
        output_path=output_dir / "9dataset_main_plot_readme",
        formats=("png", "svg"),
        bar_underlay=False,
        show_legend=True,
        point_label="benchmark",
        rotate_labels=28,
        figsize=(10.2, 6.0),
    )

    scatter_points = [
        ScatterPoint(
            candidate_id=m["key"],
            label=m["inline_label"],
            runtime_minutes=m["runtime_minutes"],
            score_pct=m["weighted_mean_pct"],
            family="local",
        )
        for m in models
    ]
    res_scatter = render_score_vs_runtime_scatter(
        points=scatter_points,
        output_path=output_dir / "9dataset_score_vs_runtime",
        formats=("png", "svg"),
        ylabel="Cell-Weighted Score (%)",
        footer_text="9 benchmarks, 666 cells (RTX 3090 24 GB, Q4_K_M)",
        figsize=(9.2, 6.2),
        y_limit=(55.0, 95.0),
    )

    res_breakdown = render_per_dataset_grouped_plot(
        benchmarks=[short for _bid, short, _split in BENCHMARKS],
        series=[(m["inline_label"], "local", m["ordered_scores_pct"]) for m in models],
        output_path=output_dir / "9dataset_per_dataset_breakdown",
        formats=("png", "svg"),
        ylabel="Score (%)",
    )

    manifest = {
        "output_dir": _rel_posix(output_dir),
        "model_count": len(models),
        "generated": {
            "scores_all_candidates": [_rel_posix(p) for p in res_all.output_paths],
            "main_plot_readme": [_rel_posix(p) for p in res_readme.output_paths],
            "score_vs_runtime": [_rel_posix(p) for p in res_scatter.output_paths],
            "per_dataset_breakdown": [_rel_posix(p) for p in res_breakdown.output_paths],
        },
        "controls": {
            "gold_control_mean_pct": round(sum(controls["gold_control"]) / len(controls["gold_control"]), 2),
            "within_paper_distractor_mean_pct": round(
                sum(controls["within_paper_distractor"]) / len(controls["within_paper_distractor"]), 2
            ),
            "claim_perturbation_l4b_mean_pct": round(
                sum(controls["claim_perturbation_l4b"]) / len(controls["claim_perturbation_l4b"]), 2
            ),
        },
        "models": {
            m["key"]: {
                "source_runs": m["source_runs"],
                "quantization": m["quantization"],
                "model_file": m["model_file"],
                "model_params": m["model_params"],
                "weighted_mean_pct": m["weighted_mean_pct"],
                "unweighted_mean_pct": m["unweighted_mean_pct"],
                "dev_weighted_pct": m["dev_weighted_pct"],
                "holdout_weighted_pct": m["holdout_weighted_pct"],
                "runtime_minutes": m["runtime_minutes"],
                "scored_cells": m["scored_cells"],
                "per_dataset_pct": m["per_dataset_pct"],
            }
            for m in models
        },
    }
    manifest_path = output_dir / "docs_plots_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "docs" / "plots" / "20261130_9dataset_release",
        help="Destination directory for rendered PNG/SVG figures and manifest.",
    )
    args = parser.parse_args()
    manifest = render_release_pack(args.output_dir.resolve())
    print(json.dumps(manifest["controls"], indent=2))
    print(f"Rendered {len(manifest['generated'])} figures into {manifest['output_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
