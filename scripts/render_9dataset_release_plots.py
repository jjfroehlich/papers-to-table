#!/usr/bin/env python3
"""Reproducibly render the 9-dataset release figures across local app models, external agents, and controls."""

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
    render_complexity_tier_plot,
    render_domain_heatmap,
    render_dual_panel_metric_bars,
    render_grouped_score_plot,
    render_paired_metric_bars,
    render_per_dataset_grouped_plot,
    render_score_vs_cost_scatter,
    render_score_vs_runtime_scatter,
)

BENCHMARK_PAPER_COUNT = 57
LOCAL_WORKSTATION_POWER_KW = 0.38
LOCAL_ELECTRICITY_USD_PER_KWH = 0.25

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

TIERS: tuple[str, ...] = ("L1", "L2", "L3", "L4a", "L4b")

MODEL_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "qwen38_27b",
        "tick_label": "Qwen 3.8 27B\n(Q4_K_M)",
        "inline_label": "Qwen 3.8 27B",
        "heatmap_label": "Papers-to-table: Qwen 3.8 27B",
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
        "inline_label": "Inkling 2 Mini 26B",
        "heatmap_label": "Papers-to-table: Inkling 2 Mini 26B",
        "runs": ("tools/optimizer/runs/f_ink",),
        "default_quantization": "Q4_K_M",
    },
    {
        "key": "gemma4_26b",
        "tick_label": "Gemma 4 26B A4B\n(Q4_K_M)",
        "inline_label": "Gemma 4 26B A4B",
        "heatmap_label": "Papers-to-table: Gemma 4 26B A4B",
        "runs": ("tools/optimizer/runs/f_g26",),
        "default_quantization": "Q4_K_M",
    },
    {
        "key": "gemma4_e4b",
        "tick_label": "Gemma 4 E4B\n(Q4_K_M)",
        "inline_label": "Gemma 4 E4B",
        "heatmap_label": "Papers-to-table: Gemma 4 E4B",
        "runs": ("tools/optimizer/runs/f_ge4",),
        "default_quantization": "Q4_K_M",
    },
    {
        "key": "ministral3_14b",
        "tick_label": "Ministral 3 14B\n(Q4_K_M)",
        "inline_label": "Ministral 3 14B",
        "heatmap_label": "Papers-to-table: Ministral 3 14B",
        "runs": ("tools/optimizer/runs/f_m14",),
        "default_quantization": "Q4_K_M",
    },
)

EXTERNAL_AGENT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "agy_neon_vanilla",
        "folder": "20261203_ext_agy_neon_vanilla",
        "tick_label": "Gemini 4 Neon\n(Antigravity Vanilla)",
        "inline_label": "Antigravity · Gemini 4 Neon (Vanilla)",
        "heatmap_label": "Antigravity: Gemini 4 Neon (Vanilla)",
        "family": "commercial",
        "group": "cloud",
    },
    {
        "key": "agy_neon_agentkit",
        "folder": "20261204_ext_agy_neon_agentkit",
        "tick_label": "Gemini 4 Neon\n(Antigravity + Agent Kit)",
        "inline_label": "Antigravity · Gemini 4 Neon (+ Agent Kit)",
        "heatmap_label": "Antigravity: Gemini 4 Neon (+ Agent Kit)",
        "family": "agent_kit",
        "group": "cloud",
    },
    {
        "key": "codex_sol_vanilla",
        "folder": "20261203_ext_codex_sol_vanilla",
        "tick_label": "GPT-6.2 Sol\n(Codex Vanilla)",
        "inline_label": "Codex · GPT-6.2 Sol (Vanilla)",
        "heatmap_label": "Codex: GPT-6.2 Sol (Vanilla)",
        "family": "commercial",
        "group": "cloud",
    },
    {
        "key": "codex_sol_agentkit",
        "folder": "20261203_ext_codex_sol_agentkit",
        "tick_label": "GPT-6.2 Sol\n(Codex + Agent Kit)",
        "inline_label": "Codex · GPT-6.2 Sol (+ Agent Kit)",
        "heatmap_label": "Codex: GPT-6.2 Sol (+ Agent Kit)",
        "family": "agent_kit",
        "group": "cloud",
    },
    {
        "key": "hermes_qwen38_vanilla",
        "folder": "20261205_ext_hermes_qwen38_vanilla",
        "tick_label": "Qwen 3.8 27B\n(Hermes Vanilla)",
        "inline_label": "Hermes · Qwen 3.8 27B",
        "heatmap_label": "Hermes Agent: Qwen 3.8 27B",
        "family": "local_agent",
        "group": "local_agent",
    },
    {
        "key": "hermes_gemma26b_vanilla",
        "folder": "20261203_ext_hermes_gemma26b_vanilla",
        "tick_label": "Gemma 4 26B\n(Hermes Vanilla)",
        "inline_label": "Hermes · Gemma 4 26B",
        "heatmap_label": "Hermes Agent: Gemma 4 26B A4B",
        "family": "local_agent",
        "group": "local_agent",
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


def _load_schema_tiers(bid: str) -> dict[str, str]:
    schema_path = REPO_ROOT / "benchmark_datasets" / bid / "eval_schema.json"
    raw = json.loads(schema_path.read_text(encoding="utf-8"))
    return {
        col: str(cfg.get("complexity_tier") or "").strip()
        for col, cfg in (raw.get("columns") or {}).items()
        if isinstance(cfg, dict) and cfg.get("complexity_tier")
    }


def _compute_tier_scores_from_eval_dirs(eval_dirs_by_bid: dict[str, Path]) -> dict[str, dict[str, float]]:
    totals: dict[str, list[float]] = {t: [0.0, 0.0] for t in TIERS}
    for bid, _short, _split in BENCHMARKS:
        eval_dir = eval_dirs_by_bid.get(bid)
        if eval_dir is None:
            continue
        cells_path = eval_dir / "scored_cells.jsonl"
        if not cells_path.is_file():
            continue
        col_tiers = _load_schema_tiers(bid)
        for line in cells_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            c = json.loads(line)
            if c.get("record_kind") != "gold_cell" or not c.get("is_gold_present"):
                continue
            tier = c.get("complexity_tier") or col_tiers.get(str(c.get("column_name") or ""))
            if tier in totals:
                score = float(c.get("cell_score") or 0.0) if c.get("was_scored") else 0.0
                totals[tier][0] += score
                totals[tier][1] += 1.0
    return {
        t: {
            "score_pct": round((num / den) * 100.0, 2) if den else 0.0,
            "cells": int(den),
        }
        for t, (num, den) in totals.items()
    }


def _load_model_metrics(spec: dict[str, Any]) -> dict[str, Any]:
    per_dataset: dict[str, dict[str, float]] = {}
    eval_dirs_by_bid: dict[str, Path] = {}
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

        rep_csv = results_dir / "replicate_results.csv"
        if rep_csv.is_file():
            with rep_csv.open("r", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    bid = (row.get("benchmark_id") or "").strip()
                    esp = (row.get("eval_summary_path") or "").strip()
                    if bid and esp:
                        cand_path = Path(esp)
                        if not cand_path.is_file():
                            parts = Path(esp).parts
                            if "tools" in parts:
                                cand_path = REPO_ROOT / Path(*parts[parts.index("tools") :])
                        if cand_path.is_file():
                            eval_dirs_by_bid[bid] = cand_path.parent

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
    tier_accuracy = _compute_tier_scores_from_eval_dirs(eval_dirs_by_bid)

    runtime_minutes = round(total_runtime_seconds / 60.0, 1)
    total_elec_usd = LOCAL_WORKSTATION_POWER_KW * (total_runtime_seconds / 3600.0) * LOCAL_ELECTRICITY_USD_PER_KWH
    cost_estimate = {
        "pricing_basis": "local_workstation_electricity_zero_api_cost",
        "paper_count": BENCHMARK_PAPER_COUNT,
        "api_cost_usd": 0.0,
        "assumed_power_kw": LOCAL_WORKSTATION_POWER_KW,
        "assumed_electricity_usd_per_kwh": LOCAL_ELECTRICITY_USD_PER_KWH,
        "total_cost_usd": round(total_elec_usd, 4),
        "cost_per_paper_usd": round(total_elec_usd / BENCHMARK_PAPER_COUNT, 5),
    }

    return {
        "key": spec["key"],
        "tick_label": spec["tick_label"],
        "inline_label": spec["inline_label"],
        "heatmap_label": spec["heatmap_label"],
        "source_runs": list(spec["runs"]),
        "quantization": quantization or spec["default_quantization"],
        "model_file": model_file,
        "model_params": model_params,
        "weighted_mean_pct": round(weighted_mean, 2),
        "unweighted_mean_pct": round(unweighted_mean, 2),
        "dev_weighted_pct": round(dev_num / dev_den, 2) if dev_den else 0.0,
        "holdout_weighted_pct": round(hold_num / hold_den, 2) if hold_den else 0.0,
        "runtime_minutes": runtime_minutes,
        "cost_estimate": cost_estimate,
        "scored_cells": int(round(total_cells)),
        "ordered_scores_pct": ordered_scores,
        "per_dataset_pct": per_dataset_pct,
        "tier_accuracy": tier_accuracy,
    }


def _load_external_agent_metrics(spec: dict[str, Any]) -> dict[str, Any] | None:
    summary_path = REPO_ROOT / "benchmark_datasets" / "data" / spec["folder"] / "eval" / "summary_by_dataset.json"
    if not summary_path.is_file():
        return None
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    ordered_scores: list[float] = []
    dev_num = dev_den = hold_num = hold_den = 0.0
    per_dataset_pct: dict[str, float] = {}
    for bid, _short, split in BENCHMARKS:
        entry = data["per_dataset"][bid]
        score = float(entry["score_pct"])
        cells = float(entry["cells"])
        ordered_scores.append(score)
        per_dataset_pct[bid] = round(score, 2)
        if split == "dev":
            dev_num += score * cells
            dev_den += cells
        else:
            hold_num += score * cells
            hold_den += cells
    return {
        "key": spec["key"],
        "folder": spec["folder"],
        "tick_label": spec["tick_label"],
        "inline_label": spec["inline_label"],
        "heatmap_label": spec["heatmap_label"],
        "family": spec["family"],
        "group": spec["group"],
        "weighted_mean_pct": float(data["weighted_mean_pct"]),
        "unweighted_mean_pct": float(data["unweighted_mean_pct"]),
        "dev_weighted_pct": round(dev_num / dev_den, 2) if dev_den else 0.0,
        "holdout_weighted_pct": round(hold_num / hold_den, 2) if hold_den else 0.0,
        "runtime_minutes": float(data["runtime_minutes"]),
        "cost_estimate": data.get("cost_estimate") or {},
        "scored_cells": int(data["scored_cells"]),
        "evidence_grounding_precision_pct": float(data.get("evidence_grounding_precision_pct") or 0.0),
        "structural_tables_passed": int(data.get("structural_tables_passed") or 0),
        "ordered_scores_pct": ordered_scores,
        "per_dataset_pct": per_dataset_pct,
        "tier_accuracy": data.get("tier_accuracy") or {},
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
    models_by_key = {m["key"]: m for m in models}
    ext_loaded = [m for spec in EXTERNAL_AGENT_SPECS if (m := _load_external_agent_metrics(spec)) is not None]
    ext_by_key = {m["key"]: m for m in ext_loaded}
    controls = _load_calibration_controls()

    model_candidates = tuple(
        PlotCandidate(
            candidate_id=m["key"],
            label=m["tick_label"],
            family="local",
            scores=tuple(m["ordered_scores_pct"]),
            runtime_minutes=m["runtime_minutes"],
        )
        for m in models
    )
    cloud_candidates = tuple(
        PlotCandidate(
            candidate_id=m["key"],
            label=m["tick_label"],
            family=m["family"],
            scores=tuple(m["ordered_scores_pct"]),
            runtime_minutes=m["runtime_minutes"],
        )
        for m in ext_loaded
        if m["group"] == "cloud"
    )
    local_agent_candidates_list = [
        PlotCandidate(
            candidate_id=m["key"],
            label=m["tick_label"],
            family="local_agent",
            scores=tuple(m["ordered_scores_pct"]),
            runtime_minutes=m["runtime_minutes"],
        )
        for m in ext_loaded
        if m["group"] == "local_agent"
    ]
    if local_agent_candidates_list:
        local_agent_candidates_list.append(
            PlotCandidate(
                candidate_id="hermes_gemma26b_agentkit_stalled",
                label="Gemma 4 26B\n(Hermes + Agent Kit)",
                family="local_agent",
                failed=True,
                failure_text="stalled\n(2/9)",
            )
        )
    local_agent_candidates = tuple(local_agent_candidates_list)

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
            label="Claim perturb.\n(e)",
            family="control",
            scores=tuple(controls["claim_perturbation_l4b"]),
        ),
    )

    core_groups: list[PlotGroup] = []
    if cloud_candidates:
        core_groups.append(PlotGroup(label="Cloud Coding Agents", candidates=cloud_candidates))
    core_groups.append(PlotGroup(label="Papers-to-table (Local Q4_K_M)", candidates=model_candidates))
    if local_agent_candidates:
        core_groups.append(PlotGroup(label="Local Coding Agent", candidates=local_agent_candidates))

    res_all = render_grouped_score_plot(
        groups=[*core_groups, PlotGroup(label="Controls", candidates=control_candidates)],
        output_path=output_dir / "9dataset_scores_all_candidates",
        formats=("png", "svg"),
        bar_underlay=False,
        show_legend=True,
        point_label="domain",
        rotate_labels=34,
        figsize=(14.4, 6.3) if cloud_candidates else (12.0, 6.2),
    )

    res_readme = render_grouped_score_plot(
        groups=core_groups,
        output_path=output_dir / "9dataset_main_plot_readme",
        formats=("png", "svg"),
        bar_underlay=False,
        show_legend=True,
        point_label="domain",
        rotate_labels=32,
        figsize=(12.2, 6.1) if cloud_candidates else (9.8, 5.9),
    )

    summary_groups: list[PlotGroup] = []
    if cloud_candidates:
        summary_groups.append(PlotGroup(label="Cloud Coding Agents", candidates=cloud_candidates))
    summary_groups.append(PlotGroup(label="Papers-to-table (Local Q4_K_M)", candidates=model_candidates))

    res_summary = render_grouped_score_plot(
        groups=summary_groups,
        output_path=output_dir / "9dataset_main_plot_summary",
        formats=("png", "svg"),
        bar_underlay=False,
        show_legend=True,
        point_label="domain",
        rotate_labels=32,
        figsize=(10.2, 5.9) if cloud_candidates else (9.0, 5.8),
    )

    scatter_points = [
        *[
            ScatterPoint(
                candidate_id=m["key"],
                label=m["inline_label"],
                runtime_minutes=m["runtime_minutes"] / BENCHMARK_PAPER_COUNT,
                score_pct=m["weighted_mean_pct"],
                family="local",
            )
            for m in models
        ],
        *[
            ScatterPoint(
                candidate_id=m["key"],
                label=m["inline_label"],
                runtime_minutes=m["runtime_minutes"] / BENCHMARK_PAPER_COUNT,
                score_pct=m["weighted_mean_pct"],
                family=m["family"],
            )
            for m in ext_loaded
        ],
    ]
    paired_variant_arrows = [
        ("codex_sol_vanilla", "codex_sol_agentkit"),
        ("agy_neon_vanilla", "agy_neon_agentkit"),
    ]
    res_scatter = render_score_vs_runtime_scatter(
        points=scatter_points,
        output_path=output_dir / "9dataset_score_vs_runtime",
        formats=("png", "svg"),
        xlabel="Active Runtime per Paper (min, log\u2081\u2080 scale)",
        ylabel="Cell-Weighted Score (%)",
        figsize=(10.2, 6.0),
        y_limit=(15.0, 104.0) if ext_loaded else (55.0, 95.0),
        x_scale="log10",
        x_limit=(0.085, 13.5),
        x_ticks=(
            (0.1, "0.1"),
            (0.2, "0.2"),
            (0.5, "0.5"),
            (1.0, "1"),
            (2.0, "2"),
            (5.0, "5"),
            (10.0, "10"),
        ),
        show_legend=True,
        show_pareto_frontier=True,
        paired_arrows=paired_variant_arrows,
    )

    cost_points = [
        *[
            ScatterPoint(
                candidate_id=m["key"],
                label=m["inline_label"],
                runtime_minutes=float(m["cost_estimate"]["cost_per_paper_usd"]),
                score_pct=m["weighted_mean_pct"],
                family="local",
            )
            for m in models
            if m.get("cost_estimate", {}).get("cost_per_paper_usd")
        ],
        *[
            ScatterPoint(
                candidate_id=m["key"],
                label=m["inline_label"],
                runtime_minutes=float(m["cost_estimate"]["cost_per_paper_usd"]),
                score_pct=m["weighted_mean_pct"],
                family=m["family"],
            )
            for m in ext_loaded
            if m.get("cost_estimate", {}).get("cost_per_paper_usd")
        ],
    ]
    res_cost = render_score_vs_cost_scatter(
        points=cost_points,
        output_path=output_dir / "9dataset_score_vs_cost",
        formats=("png", "svg"),
        ylabel="Cell-Weighted Score (%)",
        figsize=(10.2, 6.0),
        y_limit=(15.0, 104.0) if ext_loaded else (55.0, 95.0),
        show_legend=True,
        show_pareto_frontier=True,
        paired_arrows=paired_variant_arrows,
    )

    res_breakdown = render_per_dataset_grouped_plot(
        benchmarks=[short for _bid, short, _split in BENCHMARKS],
        series=[(m["inline_label"], "local", m["ordered_scores_pct"]) for m in models],
        output_path=output_dir / "9dataset_per_dataset_breakdown",
        formats=("png", "svg"),
        ylabel="Score (%)",
    )

    generated: dict[str, list[str]] = {
        "scores_all_candidates": [_rel_posix(p) for p in res_all.output_paths],
        "main_plot_readme": [_rel_posix(p) for p in res_readme.output_paths],
        "main_plot_summary": [_rel_posix(p) for p in res_summary.output_paths],
        "score_vs_runtime": [_rel_posix(p) for p in res_scatter.output_paths],
        "score_vs_cost": [_rel_posix(p) for p in res_cost.output_paths],
        "per_dataset_breakdown": [_rel_posix(p) for p in res_breakdown.output_paths],
    }

    if ext_loaded:
        # 5. Domain x System Heatmap across Cloud Agents, Local App Models, and Local Coding Agent
        cloud_rows = [
            (m["heatmap_label"], m["family"], m["ordered_scores_pct"], m["weighted_mean_pct"])
            for m in ext_loaded
            if m["group"] == "cloud"
        ]
        local_app_rows = [
            (m["heatmap_label"], "local", m["ordered_scores_pct"], m["weighted_mean_pct"])
            for m in models
        ]
        local_agent_rows = [
            (m["heatmap_label"], m["family"], m["ordered_scores_pct"], m["weighted_mean_pct"])
            for m in ext_loaded
            if m["group"] == "local_agent"
        ]
        dividers: list[int] = []
        if cloud_rows:
            dividers.append(len(cloud_rows) - 1)
        if local_agent_rows:
            dividers.append(len(cloud_rows) + len(local_app_rows) - 1)

        res_heatmap = render_domain_heatmap(
            domains=[short for _bid, short, _split in BENCHMARKS],
            rows=[*cloud_rows, *local_app_rows, *local_agent_rows],
            output_path=output_dir / "9dataset_domain_heatmap",
            formats=("png", "svg"),
            summary_col_label="All 666\nCells",
            group_dividers_after=dividers,
        )
        generated["domain_heatmap"] = [_rel_posix(p) for p in res_heatmap.output_paths]

        # 6. Agent Kit focused comparison plot
        if "codex_sol_vanilla" in ext_by_key and "codex_sol_agentkit" in ext_by_key:
            ak_groups = []
            if "agy_neon_vanilla" in ext_by_key and "agy_neon_agentkit" in ext_by_key:
                ak_groups.append(
                    PlotGroup(
                        label="Antigravity (Cloud)",
                        candidates=(
                            PlotCandidate(
                                candidate_id="ak_agy_vanilla",
                                label="Gemini 4 Neon\n(Vanilla CSV)",
                                family="commercial",
                                scores=tuple(ext_by_key["agy_neon_vanilla"]["ordered_scores_pct"]),
                            ),
                            PlotCandidate(
                                candidate_id="ak_agy_kit",
                                label="Gemini 4 Neon\n(+ Agent Kit)",
                                family="agent_kit",
                                scores=tuple(ext_by_key["agy_neon_agentkit"]["ordered_scores_pct"]),
                            ),
                        ),
                    )
                )
            ak_groups.extend(
                [
                    PlotGroup(
                        label="Codex (Cloud)",
                        candidates=(
                            PlotCandidate(
                                candidate_id="ak_codex_vanilla",
                                label="GPT-6.2 Sol\n(Vanilla CSV)",
                                family="commercial",
                                scores=tuple(ext_by_key["codex_sol_vanilla"]["ordered_scores_pct"]),
                            ),
                            PlotCandidate(
                                candidate_id="ak_codex_kit",
                                label="GPT-6.2 Sol\n(+ Agent Kit)",
                                family="agent_kit",
                                scores=tuple(ext_by_key["codex_sol_agentkit"]["ordered_scores_pct"]),
                            ),
                        ),
                    ),
                    PlotGroup(
                        label="Local Agent (Hermes)",
                        candidates=local_agent_candidates,
                    ),
                    PlotGroup(
                        label="Local App (Papers-to-table)",
                        candidates=(
                            PlotCandidate(
                                candidate_id="ak_app_g26",
                                label="Gemma 4 26B\n(Local App)",
                                family="local",
                                scores=tuple(models_by_key["gemma4_26b"]["ordered_scores_pct"]),
                            ),
                            PlotCandidate(
                                candidate_id="ak_app_q38",
                                label="Qwen 3.8 27B\n(Local App)",
                                family="local",
                                scores=tuple(models_by_key["qwen38_27b"]["ordered_scores_pct"]),
                            ),
                        ),
                    ),
                ]
            )
            res_ak = render_grouped_score_plot(
                groups=ak_groups,
                output_path=output_dir / "9dataset_agent_kit_comparison",
                formats=("png", "svg"),
                bar_underlay=False,
                show_legend=True,
                point_label="domain",
                rotate_labels=30,
                figsize=(11.2, 6.0),
            )
            generated["agent_kit_comparison"] = [_rel_posix(p) for p in res_ak.output_paths]

        # 7. Complexity Tier breakdown ((a) Direct lookup .. (e) Claim synthesis)
        q38_tiers = models_by_key["qwen38_27b"]["tier_accuracy"]
        tier_x_labels = [
            "(a) Direct\nlookup",
            "(b) Normalized\nvalue",
            "(c) Derived\nor scoped",
            "(d) Study-wide\nverdict",
            "(e) Claim\nsynthesis",
        ]
        tier_series: list[tuple[str, str, list[float]]] = []
        if "agy_neon_vanilla" in ext_by_key:
            t_map = ext_by_key["agy_neon_vanilla"]["tier_accuracy"]
            tier_series.append(("Antigravity · Gemini 4 Neon (Vanilla)", "commercial", [float(t_map[t]["score_pct"]) for t in TIERS]))
        if "agy_neon_agentkit" in ext_by_key:
            t_map = ext_by_key["agy_neon_agentkit"]["tier_accuracy"]
            tier_series.append(("Antigravity · Gemini 4 Neon (+ Agent Kit)", "agent_kit", [float(t_map[t]["score_pct"]) for t in TIERS]))
        tier_series.append(
            ("Papers-to-table · Qwen 3.8 27B", "local", [float(q38_tiers[t]["score_pct"]) for t in TIERS])
        )
        g26_tiers = models_by_key["gemma4_26b"]["tier_accuracy"]
        tier_series.append(
            ("Papers-to-table · Gemma 4 26B", "local", [float(g26_tiers[t]["score_pct"]) for t in TIERS])
        )
        if "hermes_gemma26b_vanilla" in ext_by_key:
            t_map = ext_by_key["hermes_gemma26b_vanilla"]["tier_accuracy"]
            tier_series.append(("Hermes · Gemma 4 26B", "local_agent", [float(t_map[t]["score_pct"]) for t in TIERS]))

        res_tiers = render_complexity_tier_plot(
            tier_labels=tier_x_labels,
            series=tier_series,
            output_path=output_dir / "9dataset_complexity_tiers",
            formats=("png", "svg"),
        )
        generated["complexity_tiers"] = [_rel_posix(p) for p in res_tiers.output_paths]

        # 8. Agent Kit Payoff across BOTH cloud agents (Antigravity + Codex: Vanilla CSV vs. + Agent Kit)
        payoff_panels: list[tuple[str, list[tuple[str, str, list[float]]]]] = []
        if "agy_neon_vanilla" in ext_by_key and "agy_neon_agentkit" in ext_by_key:
            av = ext_by_key["agy_neon_vanilla"]
            ak = ext_by_key["agy_neon_agentkit"]
            payoff_panels.append(
                (
                    "Antigravity · Gemini 4 Neon",
                    [
                        ("Vanilla CSV", "commercial", [av["weighted_mean_pct"], float(av["tier_accuracy"]["L4b"]["score_pct"]), float(av.get("evidence_grounding_precision_pct") or 0.0)]),
                        ("+ Agent Kit", "agent_kit", [ak["weighted_mean_pct"], float(ak["tier_accuracy"]["L4b"]["score_pct"]), float(ak.get("evidence_grounding_precision_pct") or 0.0)]),
                    ],
                )
            )
        if "codex_sol_vanilla" in ext_by_key and "codex_sol_agentkit" in ext_by_key:
            cv = ext_by_key["codex_sol_vanilla"]
            ck = ext_by_key["codex_sol_agentkit"]
            payoff_panels.append(
                (
                    "Codex · GPT-6.2 Sol",
                    [
                        ("Vanilla CSV", "commercial", [cv["weighted_mean_pct"], float(cv["tier_accuracy"]["L4b"]["score_pct"]), float(cv.get("evidence_grounding_precision_pct") or 0.0)]),
                        ("+ Agent Kit", "agent_kit", [ck["weighted_mean_pct"], float(ck["tier_accuracy"]["L4b"]["score_pct"]), float(ck.get("evidence_grounding_precision_pct") or 0.0)]),
                    ],
                )
            )
        if payoff_panels:
            res_payoff = render_dual_panel_metric_bars(
                metric_labels=[
                    "All 666 Cells",
                    "Claim Synthesis (e)",
                    "Anchored PDF Quotes",
                ],
                panels=payoff_panels,
                output_path=output_dir / "9dataset_agent_kit_payoff",
                formats=("png", "svg"),
                figsize=(10.6, 4.6) if len(payoff_panels) > 1 else (6.2, 4.6),
            )
            generated["agent_kit_payoff"] = [_rel_posix(p) for p in res_payoff.output_paths]

        # 9. Same Local Weights, Different Harness (Hermes vs. Papers-to-table on RTX 3090 24 GB)
        if "hermes_gemma26b_vanilla" in ext_by_key:
            hg = ext_by_key["hermes_gemma26b_vanilla"]
            pg = models_by_key["gemma4_26b"]
            pq = models_by_key["qwen38_27b"]

            def _det_l1_l4a_pct(tier_map: dict[str, dict[str, float]]) -> float:
                num = sum(float(tier_map[t]["score_pct"]) * float(tier_map[t]["cells"]) for t in ("L1", "L2", "L3", "L4a"))
                den = sum(float(tier_map[t]["cells"]) for t in ("L1", "L2", "L3", "L4a"))
                return round(num / den, 2) if den else 0.0

            hg_det = _det_l1_l4a_pct(hg["tier_accuracy"])
            pg_det = _det_l1_l4a_pct(pg["tier_accuracy"])
            pq_det = _det_l1_l4a_pct(pq["tier_accuracy"])
            if "hermes_qwen38_vanilla" in ext_by_key:
                hq = ext_by_key["hermes_qwen38_vanilla"]
                hq_det = _det_l1_l4a_pct(hq["tier_accuracy"])
                res_harness = render_dual_panel_metric_bars(
                    metric_labels=[
                        "All 666 Cells",
                        "Structured (a–d)",
                        "Claim Synthesis (e)",
                    ],
                    panels=[
                        (
                            "Qwen 3.8 27B (Q4_K_M)",
                            [
                                ("Hermes (Vanilla CSV)", "local_agent", [hq["weighted_mean_pct"], hq_det, float(hq["tier_accuracy"]["L4b"]["score_pct"])]),
                                ("Papers-to-table", "local", [pq["weighted_mean_pct"], pq_det, float(pq["tier_accuracy"]["L4b"]["score_pct"])]),
                            ],
                        ),
                        (
                            "Gemma 4 26B A4B (Q4_K_M)",
                            [
                                ("Hermes (Vanilla CSV)", "local_agent", [hg["weighted_mean_pct"], hg_det, float(hg["tier_accuracy"]["L4b"]["score_pct"])]),
                                ("Papers-to-table", "local", [pg["weighted_mean_pct"], pg_det, float(pg["tier_accuracy"]["L4b"]["score_pct"])]),
                            ],
                        ),
                    ],
                    output_path=output_dir / "9dataset_local_harness_gap",
                    formats=("png", "svg"),
                    ylabel="Cell-Weighted Score (%)",
                    figsize=(10.6, 4.6),
                )
            else:
                res_harness = render_paired_metric_bars(
                    metric_labels=[
                        "All 666 Cells",
                        "Structured Fields (a–d)",
                        "Claim Synthesis (e)",
                    ],
                    series=[
                        ("Hermes · Gemma 4 26B", "local_agent", [hg["weighted_mean_pct"], hg_det, float(hg["tier_accuracy"]["L4b"]["score_pct"])]),
                        ("Papers-to-table · Gemma 4 26B", "local_secondary", [pg["weighted_mean_pct"], pg_det, float(pg["tier_accuracy"]["L4b"]["score_pct"])]),
                        ("Papers-to-table · Qwen 3.8 27B", "local", [pq["weighted_mean_pct"], pq_det, float(pq["tier_accuracy"]["L4b"]["score_pct"])]),
                    ],
                    output_path=output_dir / "9dataset_local_harness_gap",
                    formats=("png", "svg"),
                    ylabel="Cell-Weighted Score (%)",
                    figsize=(9.2, 4.8),
                )
            generated["local_harness_gap"] = [_rel_posix(p) for p in res_harness.output_paths]

    manifest = {
        "output_dir": _rel_posix(output_dir),
        "model_count": len(models),
        "external_agent_count": len(ext_loaded),
        "generated": generated,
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
                "cost_estimate": m["cost_estimate"],
                "scored_cells": m["scored_cells"],
                "per_dataset_pct": m["per_dataset_pct"],
                "tier_accuracy": m["tier_accuracy"],
            }
            for m in models
        },
        "external_agents": {
            m["key"]: {
                "folder": m["folder"],
                "weighted_mean_pct": m["weighted_mean_pct"],
                "unweighted_mean_pct": m["unweighted_mean_pct"],
                "dev_weighted_pct": m["dev_weighted_pct"],
                "holdout_weighted_pct": m["holdout_weighted_pct"],
                "runtime_minutes": m["runtime_minutes"],
                "cost_estimate": m["cost_estimate"],
                "scored_cells": m["scored_cells"],
                "evidence_grounding_precision_pct": m["evidence_grounding_precision_pct"],
                "structural_tables_passed": m["structural_tables_passed"],
                "per_dataset_pct": m["per_dataset_pct"],
                "tier_accuracy": m["tier_accuracy"],
            }
            for m in ext_loaded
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
    print(f"Rendered {len(manifest['generated'])} figure sets into {manifest['output_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
