from __future__ import annotations
from ._security import write_spreadsheet_csv

import csv
import re
from pathlib import Path
from collections.abc import Callable, Sequence
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from .publication_plots import PUBLICATION_STYLE, apply_publication_axes_style


BOUNDED_CORRECTNESS_METRICS = {"content_correctness", "correctness"}


def _apply_report_axes_style(ax: Any | None = None) -> None:
    target = ax if ax is not None else plt.gca()
    apply_publication_axes_style(target)


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_bounded_correctness_metric(metric: str) -> bool:
    return str(metric or "").strip().casefold() in BOUNDED_CORRECTNESS_METRICS


def _annotate_boxplot_means(
    ax: Any,
    data: Sequence[Sequence[float]],
    *,
    formatter: Callable[[float], str] | None = None,
    color: str = PUBLICATION_STYLE["ink"],
    positions: Sequence[float] | None = None,
) -> None:
    """Direct-label each boxplot mean above its highest visible observation."""
    populated = [list(values) for values in data if values]
    if not populated:
        return

    format_value = formatter or (lambda value: f"{value:.2f}")
    axis_bottom, axis_top = ax.get_ylim()
    axis_span = max(axis_top - axis_bottom, 1e-9)
    label_offset = axis_span * 0.025
    label_positions: list[float] = []
    x_positions = list(positions) if positions is not None else list(range(1, len(data) + 1))
    if len(x_positions) != len(data):
        raise ValueError("Boxplot mean-label positions must match the number of data groups")

    for x_position, values in zip(x_positions, data, strict=True):
        if not values:
            continue
        mean_value = sum(values) / len(values)
        label_y = max(values) + label_offset
        label_positions.append(label_y)
        label = ax.text(
            x_position,
            label_y,
            format_value(mean_value),
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="semibold",
            color=color,
            zorder=5,
            bbox={"boxstyle": "round,pad=0.15", "facecolor": "white", "edgecolor": "none", "alpha": 0.82},
        )
        label.set_gid("boxplot-mean-label")

    if label_positions:
        required_top = max(label_positions) + axis_span * 0.06
        if required_top > axis_top:
            ax.set_ylim(top=required_top)


def _seconds_to_minutes(seconds: float) -> float:
    return seconds / 60.0


def _load_rows(results_csv: Path) -> list[dict[str, str]]:
    if not results_csv.exists():
        return []
    raw=results_csv.with_suffix(results_csv.suffix+'.raw.json')
    if raw.exists():
        import json
        from ._security import read_export_companion
        return read_export_companion(results_csv)['rows']
    with results_csv.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_plot_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return

    fieldnames = list(rows[0].keys())
    write_spreadsheet_csv(path, rows, fieldnames)

def _slugify(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", name).strip("_").lower()


def _save_plot(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(path)
    if path.suffix.casefold() == ".png":
        plt.savefig(path.with_suffix(".pdf"))


def _model_nickname(model_id: str | None) -> str:
    if not model_id:
        return ""
    text = str(model_id).strip().rstrip("/")
    text = re.sub(r"(?i)^models[-_]", "", text)
    return text or ""


def _short_plot_label(label: Any, *, max_len: int = 34) -> str:
    text = str(label or "").strip()
    if len(text) <= max_len:
        return text
    return f"{text[: max_len - 1]}..."


def _candidate_axis_label(candidate_id: str, label: str) -> str:
    candidate = str(candidate_id or "").strip()
    text = str(label or candidate or "unknown").strip()
    if candidate and candidate not in text:
        text = f"{text} ({candidate})"
    return text


def _is_external_control(row: dict[str, Any]) -> bool:
    candidate_id = str(row.get("candidate_id") or "")
    prompt_bundle_id = str(row.get("prompt_bundle_id") or "")
    text_model_id = str(row.get("text_model_id") or "")
    return (
        candidate_id.startswith("ext_")
        or candidate_id.startswith("external_")
        or prompt_bundle_id == "external_result"
        or text_model_id.startswith("external_")
    )


def _annotate_points(xs: list[float], ys: list[float], labels: list[str]) -> None:
    for index, (x_value, y_value, label) in enumerate(zip(xs, ys, labels, strict=True)):
        x_offset = 5 if index % 2 == 0 else -5
        y_offset = 5 if index % 3 != 0 else -8
        ha = "left" if x_offset > 0 else "right"
        plt.annotate(
            _short_plot_label(label),
            (x_value, y_value),
            textcoords="offset points",
            xytext=(x_offset, y_offset),
            ha=ha,
            fontsize=7,
            color="#334155",
        )


def _candidate_labels(rows: list[dict[str, str]]) -> dict[str, str]:
    prompt_count = len({row.get("prompt_bundle_id") for row in rows if row.get("prompt_bundle_id") not in (None, "")})
    base_counts: dict[str, int] = {}
    for row in rows:
        base = _model_nickname(row.get("text_model_id")) or row.get("candidate_id") or "unknown"
        if prompt_count > 1 and row.get("prompt_bundle_id"):
            base = f"{base} [{row['prompt_bundle_id']}]"
        base_counts[base] = base_counts.get(base, 0) + 1

    labels: dict[str, str] = {}
    seen_counts: dict[str, int] = {}
    for row in rows:
        candidate_id = row.get("candidate_id", "")
        base = _model_nickname(row.get("text_model_id")) or candidate_id or "unknown"
        if prompt_count > 1 and row.get("prompt_bundle_id"):
            base = f"{base} [{row['prompt_bundle_id']}]"
        if base_counts.get(base, 0) > 1 and candidate_id:
            ordinal = seen_counts.get(base, 0) + 1
            seen_counts[base] = ordinal
            base = f"{base} ({candidate_id})"
        labels[candidate_id] = base
    return labels


def _category_score_rows(rows: list[dict[str, str]], *, category_key: str, primary_key: str) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        if _is_external_control(row):
            continue
        category = row.get(category_key)
        if category in (None, ""):
            continue
        bucket = grouped.setdefault(
            str(category),
            {
                "scores": [],
                "candidate_count": 0,
            },
        )
        bucket["candidate_count"] += 1
        score = _safe_float(row.get(primary_key))
        if score is not None:
            bucket["scores"].append(score)

    return [
        {
            category_key: category,
            "candidate_count": bucket["candidate_count"],
            "scored_candidate_count": len(bucket["scores"]),
            "best_primary_score": max(bucket["scores"]) if bucket["scores"] else None,
            "avg_primary_score": (sum(bucket["scores"]) / len(bucket["scores"])) if bucket["scores"] else None,
        }
        for category, bucket in sorted(grouped.items())
    ]


def _write_category_plot(
    *,
    plots_dir: Path,
    rows: list[dict[str, Any]],
    category_key: str,
    title: str,
    filename_prefix: str,
) -> None:
    if not rows:
        return
    _write_plot_csv(plots_dir / f"{filename_prefix}.csv", rows)
    labels = [str(row[category_key]) for row in rows]
    values = [float(row["best_primary_score"]) if row["best_primary_score"] is not None else 0.0 for row in rows]
    colors = [
        PUBLICATION_STYLE["local_bar_fill"] if row["best_primary_score"] is not None else PUBLICATION_STYLE["commercial_bar_fill"]
        for row in rows
    ]
    plt.figure(figsize=(8, 4.4))
    bars = plt.bar(labels, values, color=colors, edgecolor=PUBLICATION_STYLE["ink"], linewidth=0.9)
    for bar, row in zip(bars, rows):
        if row["best_primary_score"] is None:
            plt.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.01,
                "NA",
                ha="center",
                va="bottom",
                fontsize=8,
                color=PUBLICATION_STYLE["ink"],
            )
    plt.xticks(rotation=45, ha="right")
    plt.ylabel("primary_score")
    plt.title(f"{title} (NA = unscored)")
    _apply_report_axes_style()
    plt.tight_layout()
    _save_plot(plots_dir / f"{filename_prefix}.png")
    plt.close()


def _first_present_key(row: dict[str, str], candidates: list[str]) -> str | None:
    for key in candidates:
        if key in row and row.get(key) not in (None, ""):
            return key
    return None


def _string_value(value: Any) -> str:
    return "" if value is None else str(value)


def _status_value(row: dict[str, str]) -> str:
    status = (row.get("score_status") or "").strip()
    if status:
        return status
    candidate_status = (row.get("candidate_status") or "").strip().lower()
    scored = (row.get("scored") or "").strip().lower()
    if candidate_status != "completed":
        return "failed"
    if scored in {"true", "1", "yes"}:
        return "scored"
    if row.get("unscored_reason") not in (None, ""):
        return "unscored"
    return "scored" if row.get("primary.correctness") not in (None, "") else "unscored"


def _write_bar_plot(
    *,
    path: Path,
    labels: list[str],
    values: list[float],
    title: str,
    ylabel: str,
    rotation: int = 45,
    error_values: list[float] | None = None,
) -> None:
    if not labels:
        return
    plt.figure(figsize=(max(7, len(labels) * 0.9), 4.4))
    xs = list(range(len(labels)))
    plt.bar(xs, values, color=PUBLICATION_STYLE["local_bar_fill"], edgecolor=PUBLICATION_STYLE["ink"], linewidth=0.9)
    if error_values is not None and any(value > 0 for value in error_values):
        plt.errorbar(xs, values, yerr=error_values, fmt="none", ecolor=PUBLICATION_STYLE["ink"], elinewidth=1.1, capsize=4)
    plt.xticks(xs, labels, rotation=rotation, ha="right")
    plt.ylabel(ylabel)
    plt.title(title)
    _apply_report_axes_style()
    plt.tight_layout()
    _save_plot(path)
    plt.close()


def _write_compare_status_plots(plots_dir: Path, rows: list[dict[str, str]]) -> None:
    status_counts: dict[str, int] = {"scored": 0, "unscored": 0, "failed": 0}
    reason_counts: dict[str, int] = {}
    status_rows: list[dict[str, Any]] = []
    for row in rows:
        status = _status_value(row)
        status_counts[status] = status_counts.get(status, 0) + 1
        reason = _string_value(row.get("unscored_reason") or row.get("decision_reason") or ("completed" if status == "scored" else ""))
        if status != "scored" and reason:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        status_rows.append(
            {
                "candidate_id": row.get("candidate_id", ""),
                "score_status": status,
                "unscored_reason": row.get("unscored_reason", ""),
                "decision_reason": row.get("decision_reason", ""),
            }
        )
    _write_plot_csv(plots_dir / "compare_score_status.csv", status_rows)
    _write_plot_csv(
        plots_dir / "compare_score_status_counts.csv",
        [{"score_status": key, "candidate_count": value} for key, value in status_counts.items()],
    )
    _write_bar_plot(
        path=plots_dir / "compare_score_status_counts.png",
        labels=list(status_counts.keys()),
        values=[float(value) for value in status_counts.values()],
        title="Scored vs unscored candidates",
        ylabel="candidate_count",
        rotation=0,
    )

    if reason_counts:
        reason_rows = [{"reason": key, "candidate_count": value} for key, value in sorted(reason_counts.items())]
        _write_plot_csv(plots_dir / "compare_unscored_reasons.csv", reason_rows)
        _write_bar_plot(
            path=plots_dir / "compare_unscored_reasons.png",
            labels=[row["reason"] for row in reason_rows],
            values=[float(row["candidate_count"]) for row in reason_rows],
            title="Unscored and failure reasons",
            ylabel="candidate_count",
            rotation=35,
        )


def _write_compare_retrieval_plot(plots_dir: Path, rows: list[dict[str, str]], primary_key: str) -> None:
    retrieval_rows = _category_score_rows(rows, category_key="retrieval_top_k", primary_key=primary_key)
    if not retrieval_rows:
        return
    _write_category_plot(
        plots_dir=plots_dir,
        rows=retrieval_rows,
        category_key="retrieval_top_k",
        title="Best primary score by retrieval top_k",
        filename_prefix="compare_primary_by_retrieval_top_k",
    )


def _write_compare_judge_plot(plots_dir: Path, rows: list[dict[str, str]]) -> None:
    judge_a_key = _first_present_key(rows[0], ["primary.correctness_judge_a", "guardrail.correctness_judge_a", "diagnostic.correctness_judge_a"])
    judge_b_key = _first_present_key(rows[0], ["primary.correctness_judge_b", "guardrail.correctness_judge_b", "diagnostic.correctness_judge_b"])
    if judge_a_key is None or judge_b_key is None:
        return
    scatter_rows: list[dict[str, Any]] = []
    xs: list[float] = []
    ys: list[float] = []
    for row in rows:
        judge_a = _safe_float(row.get(judge_a_key))
        judge_b = _safe_float(row.get(judge_b_key))
        if judge_a is None or judge_b is None:
            continue
        xs.append(judge_a)
        ys.append(judge_b)
        scatter_rows.append(
            {
                "candidate_id": row.get("candidate_id", ""),
                "candidate_label": row.get("text_model_id") or row.get("candidate_id", ""),
                "correctness_judge_a": judge_a,
                "correctness_judge_b": judge_b,
                "abs_delta": abs(judge_a - judge_b),
            }
        )
    if not scatter_rows:
        return
    _write_plot_csv(plots_dir / "compare_judge_a_vs_judge_b.csv", scatter_rows)
    plt.figure(figsize=(6, 6))
    plt.scatter(xs, ys)
    bounds = [min(xs + ys), max(xs + ys)]
    plt.plot(bounds, bounds, linestyle="--", color="gray")
    plt.xlabel("correctness_judge_a")
    plt.ylabel("correctness_judge_b")
    plt.title("Judge A vs Judge B")
    plt.tight_layout()
    _save_plot(plots_dir / "compare_judge_a_vs_judge_b.png")
    plt.close()


def _write_optimize_status_plots(plots_dir: Path, rows: list[dict[str, str]]) -> None:
    score_status_rows: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    reason_counts: dict[str, int] = {}
    for row in rows:
        status = _status_value(row)
        status_counts[status] = status_counts.get(status, 0) + 1
        if status != "scored":
            reason = _string_value(row.get("unscored_reason") or row.get("decision_reason") or "unknown")
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        score_status_rows.append(
            {
                "candidate_id": row.get("candidate_id", ""),
                "round_index": row.get("round_index", ""),
                "score_status": status,
                "unscored_reason": row.get("unscored_reason", ""),
            }
        )
    _write_plot_csv(plots_dir / "optimize_score_status.csv", score_status_rows)
    _write_plot_csv(
        plots_dir / "optimize_score_status_counts.csv",
        [{"score_status": key, "candidate_count": value} for key, value in sorted(status_counts.items())],
    )
    _write_bar_plot(
        path=plots_dir / "optimize_score_status_counts.png",
        labels=list(sorted(status_counts.keys())),
        values=[float(status_counts[key]) for key in sorted(status_counts.keys())],
        title="Optimize scored vs unscored candidates",
        ylabel="candidate_count",
        rotation=0,
    )
    if reason_counts:
        reason_rows = [{"reason": key, "candidate_count": value} for key, value in sorted(reason_counts.items())]
        _write_plot_csv(plots_dir / "optimize_unscored_reasons.csv", reason_rows)
        _write_bar_plot(
            path=plots_dir / "optimize_unscored_reasons.png",
            labels=[row["reason"] for row in reason_rows],
            values=[float(row["candidate_count"]) for row in reason_rows],
            title="Optimize unscored and failure reasons",
            ylabel="candidate_count",
            rotation=35,
        )


def _write_optimize_retrieval_plot(plots_dir: Path, rows: list[dict[str, str]], primary_key: str) -> None:
    retrieval_rows = _category_score_rows(rows, category_key="retrieval_top_k", primary_key=primary_key)
    if not retrieval_rows:
        return
    _write_category_plot(
        plots_dir=plots_dir,
        rows=retrieval_rows,
        category_key="retrieval_top_k",
        title="Optimize best primary score by retrieval top_k",
        filename_prefix="optimize_primary_by_retrieval_top_k",
    )


def _write_optimize_disagreement_plot(plots_dir: Path, rows: list[dict[str, str]]) -> None:
    key = _first_present_key(rows[0], ["diagnostic.judge_disagreement", "guardrail.judge_disagreement", "primary.judge_disagreement"])
    if key is None:
        return
    plot_rows: list[dict[str, Any]] = []
    xs: list[int] = []
    ys: list[float] = []
    for row in rows:
        round_index = _safe_float(row.get("round_index"))
        disagreement = _safe_float(row.get(key))
        if round_index is None or disagreement is None:
            continue
        xs.append(int(round_index))
        ys.append(disagreement)
        plot_rows.append(
            {
                "round_index": int(round_index),
                "candidate_id": row.get("candidate_id", ""),
                "judge_disagreement": disagreement,
            }
        )
    if not plot_rows:
        return
    _write_plot_csv(plots_dir / "optimize_judge_disagreement.csv", plot_rows)
    plt.figure(figsize=(7, 4))
    plt.scatter(xs, ys)
    plt.xlabel("round")
    plt.ylabel("judge_disagreement")
    plt.title("Judge disagreement by round")
    plt.tight_layout()
    _save_plot(plots_dir / "optimize_judge_disagreement.png")
    plt.close()


def generate_compare_plots(experiment_dir: Path, primary_metric: str) -> None:
    results_csv = experiment_dir / "results" / "results.csv"
    rows = _load_rows(results_csv)
    if not rows:
        return

    plots_dir = experiment_dir / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)

    primary_key = f"primary.{primary_metric}"
    runtime_key = "runtime_seconds"
    candidate_labels = _candidate_labels(rows)

    grouped: list[dict[str, Any]] = []
    x_labels: list[str] = []
    y_values: list[float] = []
    bar_colors: list[str] = []

    for row in rows:
        candidate_id = row.get("candidate_id", "")
        score = _safe_float(row.get(primary_key))
        label = candidate_labels.get(candidate_id, candidate_id or "unknown")
        x_labels.append(label)
        y_values.append(score if score is not None else 0.0)
        if score is None:
            bar_colors.append(PUBLICATION_STYLE["commercial_bar_fill"])
        elif _is_external_control(row):
            bar_colors.append(PUBLICATION_STYLE["commercial_bar_fill"])
        else:
            bar_colors.append(PUBLICATION_STYLE["local_bar_fill"])
        grouped.append(
            {
                "candidate_id": candidate_id,
                "candidate_label": label,
                "text_model_id": row.get("text_model_id", ""),
                "prompt_bundle_id": row.get("prompt_bundle_id", ""),
                "candidate_status": row.get("candidate_status", ""),
                "primary_score": score,
                "primary_score_display": "NA" if score is None else score,
                "score_available": score is not None,
            }
        )

    _write_plot_csv(plots_dir / "compare_primary_by_candidate.csv", grouped)
    if x_labels and y_values:
        plt.figure(figsize=(10, 4.5))
        bars = plt.bar(x_labels, y_values, color=bar_colors, edgecolor=PUBLICATION_STYLE["ink"], linewidth=0.9)
        for bar, row in zip(bars, grouped):
            if not row["score_available"]:
                plt.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + 0.01,
                    "NA",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=PUBLICATION_STYLE["ink"],
                )
        plt.xticks(rotation=45, ha="right")
        _apply_report_axes_style()
        plt.tight_layout()
        plt.title("Primary metric by candidate (NA = unscored)")
        plt.ylabel(primary_metric)
        _save_plot(plots_dir / "compare_primary_by_candidate.png")
        plt.close()

    _write_compare_status_plots(plots_dir, rows)

    for category_key, title, filename_prefix in [
        ("text_model_id", "Best primary score by text model", "compare_primary_by_text_model"),
        ("prompt_bundle_id", "Best primary score by prompt bundle", "compare_primary_by_prompt_bundle"),
    ]:
        category_rows = _category_score_rows(rows, category_key=category_key, primary_key=primary_key)
        _write_category_plot(
            plots_dir=plots_dir,
            rows=category_rows,
            category_key=category_key,
            title=title,
            filename_prefix=filename_prefix,
        )

    _write_compare_retrieval_plot(plots_dir, rows, primary_key)

    knob_keys = sorted(key for key in rows[0].keys() if key.startswith("knob."))
    for knob_key in knob_keys:
        knob_rows = _category_score_rows(rows, category_key=knob_key, primary_key=primary_key)
        if not knob_rows:
            continue
        _write_category_plot(
            plots_dir=plots_dir,
            rows=knob_rows,
            category_key=knob_key,
            title=f"Best primary score by {knob_key}",
            filename_prefix=f"compare_primary_by_{_slugify(knob_key)}",
        )

    scatter_rows_runtime: list[dict[str, Any]] = []
    scatter_rows_evidence: list[dict[str, Any]] = []
    trend_rows: list[dict[str, Any]] = []
    xs_runtime: list[float] = []
    ys_runtime: list[float] = []
    labels_runtime: list[str] = []
    xs_evidence: list[float] = []
    ys_evidence: list[float] = []
    labels_evidence: list[str] = []

    for row in rows:
        score = _safe_float(row.get(primary_key))
        runtime = _safe_float(row.get(runtime_key))
        evidence_key = _first_present_key(
            row,
            [
                "guardrail.evidence_quality",
                "guardrail.anchor_valid_rate",
                "guardrail.correct_and_anchored_rate",
                "primary.correct_and_anchored_rate",
            ],
        )
        null_key = _first_present_key(
            row,
            [
                "guardrail.null_rate",
                "guardrail.null_count",
                "guardrail.missing_proposal_count",
                "diagnostic.unscored_text_cell_count",
            ],
        )
        failure_key = _first_present_key(
            row,
            [
                "guardrail.failure_rate",
                "guardrail.failure_count",
                "guardrail.join_failure_count",
                "diagnostic.join_failure_count",
                "diagnostic.contract_warning_count",
            ],
        )
        evidence = _safe_float(row.get(evidence_key)) if evidence_key is not None else None
        null_rate = _safe_float(row.get(null_key)) if null_key is not None else None
        failure_rate = _safe_float(row.get(failure_key)) if failure_key is not None else None

        if score is not None and runtime is not None:
            runtime_minutes = _seconds_to_minutes(runtime)
            label = candidate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", ""))
            xs_runtime.append(runtime_minutes)
            ys_runtime.append(score)
            labels_runtime.append(label)
            scatter_rows_runtime.append({
                "candidate_label": label,
                "runtime_minutes": runtime_minutes,
                "primary_score": score,
                "candidate_id": row.get("candidate_id", ""),
                "text_model_id": row.get("text_model_id", ""),
            })
        elif runtime is not None:
            runtime_minutes = _seconds_to_minutes(runtime)
            scatter_rows_runtime.append({
                "candidate_label": candidate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", "")),
                "runtime_minutes": runtime_minutes,
                "primary_score": None,
                "candidate_id": row.get("candidate_id", ""),
                "text_model_id": row.get("text_model_id", ""),
            })

        if score is not None and evidence is not None:
            label = candidate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", ""))
            xs_evidence.append(evidence)
            ys_evidence.append(score)
            labels_evidence.append(label)
            scatter_rows_evidence.append({
                "candidate_label": label,
                "evidence_metric_value": evidence,
                "evidence_metric_name": evidence_key,
                "primary_score": score,
                "candidate_id": row.get("candidate_id", ""),
                "text_model_id": row.get("text_model_id", ""),
            })
        elif evidence is not None:
            scatter_rows_evidence.append({
                "candidate_label": candidate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", "")),
                "evidence_metric_value": evidence,
                "evidence_metric_name": evidence_key,
                "primary_score": None,
                "candidate_id": row.get("candidate_id", ""),
                "text_model_id": row.get("text_model_id", ""),
            })

        trend_rows.append(
            {
                "candidate_id": row.get("candidate_id", ""),
                "candidate_label": candidate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", "")),
                "null_metric_name": null_key,
                "null_metric_value": null_rate,
                "failure_metric_name": failure_key,
                "failure_metric_value": failure_rate,
                "candidate_status": row.get("candidate_status", ""),
            }
        )

    _write_plot_csv(plots_dir / "compare_correctness_vs_runtime.csv", scatter_rows_runtime)
    _write_plot_csv(plots_dir / "compare_correctness_vs_evidence.csv", scatter_rows_evidence)
    _write_plot_csv(plots_dir / "compare_null_failure_trends.csv", trend_rows)

    if xs_runtime and ys_runtime:
        plt.figure(figsize=(7.8, 5.0))
        plt.scatter(
            xs_runtime,
            ys_runtime,
            color=PUBLICATION_STYLE["local_scatter_fill"],
            edgecolors=PUBLICATION_STYLE["local_scatter_edge"],
            linewidths=1.0,
            s=84,
        )
        _annotate_points(xs_runtime, ys_runtime, labels_runtime)
        plt.xlabel("Runtime (minutes)")
        plt.ylabel(primary_metric)
        plt.title("Correctness vs runtime")
        _apply_report_axes_style()
        plt.margins(x=0.18, y=0.14)
        plt.tight_layout()
        _save_plot(plots_dir / "compare_correctness_vs_runtime.png")
        plt.close()

    if xs_evidence and ys_evidence:
        plt.figure(figsize=(7.8, 5.0))
        plt.scatter(
            xs_evidence,
            ys_evidence,
            color=PUBLICATION_STYLE["local_scatter_fill"],
            edgecolors=PUBLICATION_STYLE["local_scatter_edge"],
            linewidths=1.0,
            s=84,
        )
        _annotate_points(xs_evidence, ys_evidence, labels_evidence)
        evidence_label = scatter_rows_evidence[0].get("evidence_metric_name") or "evidence_metric"
        plt.xlabel(str(evidence_label))
        plt.ylabel(primary_metric)
        plt.title("Correctness vs evidence quality")
        _apply_report_axes_style()
        plt.margins(x=0.18, y=0.14)
        plt.tight_layout()
        _save_plot(plots_dir / "compare_correctness_vs_evidence.png")
        plt.close()

    if trend_rows:
        labels = [str(r["candidate_label"]) for r in trend_rows]
        null_vals = [r["null_metric_value"] if r["null_metric_value"] is not None else 0.0 for r in trend_rows]
        fail_vals = [r["failure_metric_value"] if r["failure_metric_value"] is not None else 0.0 for r in trend_rows]
        plt.figure(figsize=(10, 4))
        null_label = trend_rows[0].get("null_metric_name") or "null_metric"
        fail_label = trend_rows[0].get("failure_metric_name") or "failure_metric"
        plt.plot(labels, null_vals, marker="o", label=str(null_label))
        plt.plot(labels, fail_vals, marker="x", label=str(fail_label))
        plt.xticks(rotation=45, ha="right")
        plt.legend()
        plt.tight_layout()
        plt.title("Null/failure trends")
        _save_plot(plots_dir / "compare_null_failure_trends.png")
        plt.close()

    _write_compare_judge_plot(plots_dir, rows)


def generate_suite_plots(experiment_dir: Path, primary_metric: str) -> None:
    plots_dir = experiment_dir / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)
    aggregate_rows = _load_rows(experiment_dir / "results" / "results.csv")
    aggregate_labels = _candidate_labels(aggregate_rows) if aggregate_rows else {}

    suite_rows = _load_rows(experiment_dir / "results" / "suite_summary.csv")
    if suite_rows:
        labels = [aggregate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", "")) for row in suite_rows]
        values = [
            _safe_float(row.get("suite_primary_metric_weighted_mean")) or 0.0
            for row in suite_rows
        ]
        _write_bar_plot(
            path=plots_dir / "suite_score_by_candidate.png",
            labels=labels,
            values=values,
            title="Suite weighted mean score by candidate",
            ylabel=primary_metric,
        )
        _write_plot_csv(
            plots_dir / "suite_score_by_candidate.csv",
            [
                {
                    "candidate_id": row.get("candidate_id", ""),
                    "candidate_label": aggregate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", "")),
                    "suite_id": row.get("suite_id", ""),
                    "benchmark_ids": row.get("benchmark_ids", ""),
                    "replicate_count": row.get("replicate_count", ""),
                    "suite_primary_metric_weighted_mean": row.get("suite_primary_metric_weighted_mean", ""),
                    "benchmark_coverage": row.get("benchmark_coverage", ""),
                    "failed_replicate_count": row.get("failed_replicate_count", ""),
                    "degraded_replicate_count": row.get("degraded_replicate_count", ""),
                    "runtime_total_seconds": row.get("runtime_total_seconds", ""),
                    "runtime_mean_per_benchmark_seconds": row.get("runtime_mean_per_benchmark_seconds", ""),
                    "runtime_mean_per_scored_cell_seconds": row.get("runtime_mean_per_scored_cell_seconds", ""),
                    "trust_caveats": row.get("trust_caveats", ""),
                }
                for row in suite_rows
            ],
        )

    benchmark_rows = _load_rows(experiment_dir / "results" / "benchmark_summary.csv")
    if benchmark_rows:
        _write_plot_csv(plots_dir / "suite_benchmark_breakdown.csv", benchmark_rows)
        by_benchmark: dict[str, dict[str, Any]] = {}
        for row in benchmark_rows:
            benchmark_id = row.get("benchmark_id", "")
            if not benchmark_id:
                continue
            bucket = by_benchmark.setdefault(
                benchmark_id,
                {
                    "benchmark_id": benchmark_id,
                    "candidate_count": 0,
                    "external_control_count": 0,
                    "best_primary_score": None,
                    "scored_candidate_count": 0,
                    "failed_replicate_count": 0,
                    "unscored_replicate_count": 0,
                },
            )
            if _is_external_control(row):
                bucket["external_control_count"] += 1
                continue
            bucket["candidate_count"] += 1
            bucket["failed_replicate_count"] += int(_safe_float(row.get("n_failed")) or 0)
            bucket["unscored_replicate_count"] += int(_safe_float(row.get("n_unscored")) or 0)
            score = _safe_float(row.get("primary_metric_mean"))
            if score is not None:
                bucket["scored_candidate_count"] += 1
                current = bucket["best_primary_score"]
                bucket["best_primary_score"] = score if current is None else max(float(current), score)

        breakdown_rows = [by_benchmark[key] for key in sorted(by_benchmark)]
        _write_plot_csv(plots_dir / "suite_benchmark_breakdown_by_benchmark.csv", breakdown_rows)
        _write_bar_plot(
            path=plots_dir / "suite_benchmark_breakdown.png",
            labels=[str(row["benchmark_id"]) for row in breakdown_rows],
            values=[
                float(row["best_primary_score"]) if row["best_primary_score"] is not None else 0.0
                for row in breakdown_rows
            ],
            title="Best primary score by benchmark (0 = no scored candidates)",
            ylabel=primary_metric,
        )

    replicate_rows = _load_rows(experiment_dir / "results" / "replicate_results.csv")
    if replicate_rows:
        replicate_labels = _candidate_labels(replicate_rows)
        _write_plot_csv(
            plots_dir / "suite_replicate_visibility.csv",
            [
                {
                    "candidate_id": row.get("candidate_id", ""),
                    "candidate_label": replicate_labels.get(row.get("candidate_id", ""), row.get("candidate_id", "")),
                    "suite_id": row.get("suite_id", ""),
                    "benchmark_id": row.get("benchmark_id", ""),
                    "replicate_index": row.get("replicate_index", ""),
                    "score_status": row.get("score_status", ""),
                    "candidate_status": row.get("candidate_status", ""),
                    f"primary.{primary_metric}": row.get(f"primary.{primary_metric}", ""),
                    "runtime_seconds": row.get("runtime_seconds", ""),
                    "prompt_only_degraded_mode_used": row.get("prompt_only_degraded_mode_used", ""),
                }
                for row in replicate_rows
            ],
        )
        distribution_rows: list[dict[str, Any]] = []
        grouped_scores: dict[str, list[float]] = {}
        grouped_labels: dict[str, str] = {}
        primary_key = f"primary.{primary_metric}"
        for row in replicate_rows:
            score = _safe_float(row.get(primary_key))
            if score is None:
                continue
            candidate_id = row.get("candidate_id", "")
            label = replicate_labels.get(candidate_id, candidate_id or "unknown")
            grouped_scores.setdefault(candidate_id, []).append(score)
            grouped_labels[candidate_id] = label
            distribution_rows.append(
                {
                    "candidate_id": candidate_id,
                    "candidate_label": label,
                    "suite_id": row.get("suite_id", ""),
                    "benchmark_id": row.get("benchmark_id", ""),
                    "replicate_index": row.get("replicate_index", ""),
                    "primary_score": score,
                    "runtime_seconds": row.get("runtime_seconds", ""),
                    "score_status": row.get("score_status", ""),
                }
            )
        if distribution_rows:
            _write_plot_csv(plots_dir / "suite_replicate_score_distribution.csv", distribution_rows)
            ordered_ids = [
                row.get("candidate_id", "")
                for row in suite_rows
                if row.get("candidate_id", "") in grouped_scores
            ] or sorted(grouped_scores)
            data = [grouped_scores[candidate_id] for candidate_id in ordered_ids]
            labels = [_candidate_axis_label(candidate_id, grouped_labels.get(candidate_id, candidate_id)) for candidate_id in ordered_ids]
            labels = [_short_plot_label(label, max_len=42) for label in labels]
            _, ax = plt.subplots(figsize=(max(9, len(labels) * 1.35), 6.2))
            box = ax.boxplot(
                data,
                tick_labels=labels,
                showmeans=True,
                meanline=True,
                showfliers=False,
                patch_artist=True,
                medianprops={"color": PUBLICATION_STYLE["local_median"], "linewidth": 1.5},
                meanprops={"color": PUBLICATION_STYLE["ink"], "linestyle": "-", "linewidth": 2.2},
                whiskerprops={"color": PUBLICATION_STYLE["local_whisker"], "linewidth": 1.1},
                capprops={"color": PUBLICATION_STYLE["local_whisker"], "linewidth": 1.1},
            )
            for candidate_id, patch in zip(ordered_ids, box["boxes"], strict=True):
                is_ext = candidate_id.startswith("ext_") or candidate_id.startswith("external_")
                patch.set_facecolor(
                    PUBLICATION_STYLE["commercial_box_fill"] if is_ext else PUBLICATION_STYLE["local_box_fill"]
                )
                patch.set_edgecolor(
                    PUBLICATION_STYLE["commercial_box_edge"] if is_ext else PUBLICATION_STYLE["local_box_edge"]
                )
                patch.set_alpha(0.68)
            for x_index, values_for_candidate in enumerate(data, start=1):
                count = len(values_for_candidate)
                offsets = [0.0] if count == 1 else [(-0.18 + (0.36 * i / (count - 1))) for i in range(count)]
                ax.scatter(
                    [x_index + offset for offset in offsets],
                    values_for_candidate,
                    color=PUBLICATION_STYLE["replicate_dot"],
                    s=20,
                    alpha=0.62,
                    linewidths=0,
                    zorder=3,
                )
            ax.tick_params(axis="x", labelrotation=35)
            for tick in ax.get_xticklabels():
                tick.set_ha("right")
            distinct_benchmarks = {str(r.get("benchmark_id") or "").strip() for r in distribution_rows if r.get("benchmark_id")}
            distinct_replicates = {str(r.get("replicate_index") or "").strip() for r in distribution_rows if r.get("replicate_index")}
            if len(distinct_benchmarks) > 1 and len(distinct_replicates) <= 1:
                point_label = "benchmark"
                dist_title = "Benchmark score distribution by model"
            elif len(distinct_benchmarks) > 1 and len(distinct_replicates) > 1:
                point_label = "benchmark \u00d7 replicate"
                dist_title = "Benchmark \u00d7 replicate score distribution by model"
            else:
                point_label = "replicate"
                dist_title = "Replicate score distribution by model"
            ax.set_ylabel(primary_metric)
            ax.set_title(dist_title)
            if _is_bounded_correctness_metric(primary_metric):
                ax.set_ylim(bottom=0)
            _annotate_boxplot_means(ax, data, color=PUBLICATION_STYLE["ink"])
            _apply_report_axes_style(ax)
            ax.legend(
                handles=[
                    Line2D([0], [0], color=PUBLICATION_STYLE["ink"], linewidth=2.2, label="mean"),
                    Line2D([0], [0], color=PUBLICATION_STYLE["local_median"], linewidth=1.5, label="median"),
                    Line2D(
                        [0],
                        [0],
                        marker="o",
                        color="none",
                        markerfacecolor=PUBLICATION_STYLE["replicate_dot"],
                        markeredgecolor=PUBLICATION_STYLE["replicate_dot"],
                        markersize=5,
                        label=point_label,
                    ),
                ],
                loc="best",
                frameon=False,
            )
            plt.tight_layout()
            plt.subplots_adjust(bottom=0.32)
            _save_plot(plots_dir / "suite_replicate_score_distribution.png")
            plt.close()


def generate_optimize_plots(experiment_dir: Path, primary_metric: str) -> None:
    results_csv = experiment_dir / "results" / "results.csv"
    rows = _load_rows(results_csv)
    if not rows:
        return

    plots_dir = experiment_dir / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)

    primary_key = f"primary.{primary_metric}"

    typed_rows: list[dict[str, Any]] = []
    for row in rows:
        round_index = _safe_float(row.get("round_index"))
        score = _safe_float(row.get(primary_key))
        runtime = _safe_float(row.get("runtime_seconds"))
        typed_rows.append(
            {
                "round_index": int(round_index) if round_index is not None else None,
                "candidate_id": row.get("candidate_id", ""),
                "parent_candidate_id": row.get("parent_candidate_id", ""),
                "score": score,
                "runtime_seconds": runtime,
                "promotion_decision": row.get("promotion_decision", ""),
            }
        )

    typed_rows = [r for r in typed_rows if r["round_index"] is not None]
    if not typed_rows:
        return

    _write_plot_csv(plots_dir / "optimize_points.csv", typed_rows)
    _write_optimize_status_plots(plots_dir, rows)

    by_round: dict[int, list[dict[str, Any]]] = {}
    for row in typed_rows:
        by_round.setdefault(row["round_index"], []).append(row)

    rounds = sorted(by_round)
    best_by_round: list[float] = []
    runtime_by_round_minutes: list[float] = []
    delta_by_round: list[float] = []
    champion_trace: list[float] = []

    incumbent_best: float | None = None
    for rnd in rounds:
        scores = [r["score"] for r in by_round[rnd] if r["score"] is not None]
        runtimes = [r["runtime_seconds"] for r in by_round[rnd] if r["runtime_seconds"] is not None]
        if scores:
            round_best = max(scores)
            best_by_round.append(round_best)
            champion_trace.append(round_best)
            if incumbent_best is None:
                delta_by_round.append(0.0)
            else:
                delta_by_round.append(round_best - incumbent_best)
            incumbent_best = max(incumbent_best or round_best, round_best)
        else:
            best_by_round.append(0.0)
            champion_trace.append(0.0)
            delta_by_round.append(0.0)

        avg_runtime_seconds = sum(runtimes) / len(runtimes) if runtimes else 0.0
        runtime_by_round_minutes.append(_seconds_to_minutes(avg_runtime_seconds))

    best_rows = [{"round_index": r, "best_score": s} for r, s in zip(rounds, best_by_round)]
    delta_rows = [{"round_index": r, "score_delta": d} for r, d in zip(rounds, delta_by_round)]
    runtime_rows = [{"round_index": r, "avg_runtime_minutes": t} for r, t in zip(rounds, runtime_by_round_minutes)]

    _write_plot_csv(plots_dir / "optimize_best_by_round.csv", best_rows)
    _write_plot_csv(plots_dir / "optimize_delta_by_round.csv", delta_rows)
    _write_plot_csv(plots_dir / "optimize_runtime_by_round.csv", runtime_rows)

    decision_counts_rows: list[dict[str, Any]] = []
    for rnd in rounds:
        entries = by_round[rnd]
        decision_counts_rows.append(
            {
                "round_index": rnd,
                "promoted_count": sum(1 for row in entries if row["promotion_decision"] == "promoted"),
                "rejected_count": sum(1 for row in entries if row["promotion_decision"] == "rejected"),
                "incumbent_count": sum(1 for row in entries if row["promotion_decision"] == "incumbent"),
            }
        )
    _write_plot_csv(plots_dir / "optimize_decision_counts_by_round.csv", decision_counts_rows)

    plt.figure(figsize=(7, 4))
    plt.plot(rounds, best_by_round, marker="o", label="best_score")
    plt.xlabel("round")
    plt.ylabel(primary_metric)
    plt.title("Best score by round")
    plt.tight_layout()
    _save_plot(plots_dir / "optimize_best_by_round.png")
    plt.close()

    plt.figure(figsize=(8, 4))
    for rnd in rounds:
        scores = [r["score"] for r in by_round[rnd] if r["score"] is not None]
        plt.scatter([rnd] * len(scores), scores)
    plt.xlabel("round")
    plt.ylabel(primary_metric)
    plt.title("All candidate scores by round")
    plt.tight_layout()
    _save_plot(plots_dir / "optimize_all_scores_by_round.png")
    plt.close()

    plt.figure(figsize=(7, 4))
    plt.plot(rounds, runtime_by_round_minutes, marker="o")
    plt.xlabel("round")
    plt.ylabel("avg_runtime_minutes")
    plt.title("Runtime by round")
    plt.tight_layout()
    _save_plot(plots_dir / "optimize_runtime_by_round.png")
    plt.close()

    plt.figure(figsize=(7, 4))
    plt.bar(rounds, delta_by_round)
    plt.xlabel("round")
    plt.ylabel("score_delta")
    plt.title("Score delta by round")
    plt.tight_layout()
    _save_plot(plots_dir / "optimize_score_delta_by_round.png")
    plt.close()

    plt.figure(figsize=(7, 4))
    plt.plot(rounds, champion_trace, marker="o")
    plt.xlabel("round")
    plt.ylabel(primary_metric)
    plt.title("Champion lineage trace")
    plt.tight_layout()
    _save_plot(plots_dir / "optimize_champion_lineage.png")
    plt.close()

    best_so_far: list[float] = []
    cur: float | None = None
    for score in best_by_round:
        cur = score if cur is None else max(cur, score)
        best_so_far.append(cur)

    plt.figure(figsize=(7, 4))
    plt.plot(rounds, best_so_far, marker="o")
    plt.xlabel("round")
    plt.ylabel(primary_metric)
    plt.title("Optimization history (best-so-far)")
    plt.tight_layout()
    _save_plot(plots_dir / "optimize_history_best_so_far.png")
    plt.close()

    if decision_counts_rows:
        plt.figure(figsize=(8, 4))
        plt.plot(rounds, [row["promoted_count"] for row in decision_counts_rows], marker="o", label="promoted")
        plt.plot(rounds, [row["rejected_count"] for row in decision_counts_rows], marker="x", label="rejected")
        plt.plot(rounds, [row["incumbent_count"] for row in decision_counts_rows], marker="s", label="incumbent")
        plt.xlabel("round")
        plt.ylabel("candidate_count")
        plt.title("Decision counts by round")
        plt.legend()
        plt.tight_layout()
        _save_plot(plots_dir / "optimize_decision_counts_by_round.png")
        plt.close()

    _write_optimize_retrieval_plot(plots_dir, rows, primary_key)
    _write_optimize_disagreement_plot(plots_dir, rows)

    sample_row = rows[0]
    knob_keys = sorted(key for key in sample_row.keys() if key.startswith("knob."))
    for knob_key in knob_keys:
        sweep_rows: list[dict[str, Any]] = []
        xs: list[float] = []
        ys: list[float] = []
        for row in rows:
            knob_value = _safe_float(row.get(knob_key))
            score = _safe_float(row.get(primary_key))
            round_index = _safe_float(row.get("round_index"))
            if knob_value is None or score is None or round_index is None:
                continue
            xs.append(knob_value)
            ys.append(score)
            sweep_rows.append(
                {
                    "round_index": int(round_index),
                    knob_key: knob_value,
                    "primary_score": score,
                    "candidate_id": row.get("candidate_id", ""),
                }
            )
        if not sweep_rows:
            continue
        base_name = f"optimize_primary_by_{_slugify(knob_key)}"
        _write_plot_csv(plots_dir / f"{base_name}.csv", sweep_rows)
        plt.figure(figsize=(7, 4))
        plt.scatter(xs, ys)
        plt.xlabel(knob_key)
        plt.ylabel(primary_metric)
        plt.title(f"Primary score by {knob_key}")
        plt.tight_layout()
        _save_plot(plots_dir / f"{base_name}.png")
        plt.close()
