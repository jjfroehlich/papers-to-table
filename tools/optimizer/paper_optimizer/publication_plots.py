from __future__ import annotations

import csv
import json
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.transforms import Bbox

from ._security import read_export_companion

# Unified minimalist scientific publication theme aligned with the
# Illustrator-polished comparison figures in docs/plots/.
PUBLICATION_STYLE: dict[str, Any] = {
    "font_family": "sans-serif",
    "font_sans_serif": ["DejaVu Sans", "Arial", "Helvetica"],
    "svg_fonttype": "none",
    "ink": "#111827",
    "muted_ink": "#4b5563",
    "scatter_label_local": "#6b7280",
    "scatter_label_commercial": "#9ca3af",
    "connector_color": "#cbd5e1",
    "local_bar_fill": "#3a7eb0",
    "local_bar_edge": "#111827",
    "local_box_fill": "#78add0",
    "local_box_edge": "#5ba0ca",
    "local_whisker": "#6baed6",
    "local_median": "#0b6fa4",
    "local_scatter_fill": "#3b82b6",
    "local_scatter_edge": "#111827",
    "commercial_bar_fill": "#d1d5db",
    "commercial_bar_edge": "#111827",
    "commercial_box_fill": "#d1d5db",
    "commercial_box_edge": "#9ca3af",
    "commercial_whisker": "#9ca3af",
    "commercial_median": "#6b7280",
    "commercial_scatter_fill": "#e5e7eb",
    "commercial_scatter_edge": "#9ca3af",
    "control_bar_fill": "#d1d5db",
    "control_bar_edge": "#4b5563",
    "control_box_fill": "#d1d5db",
    "control_box_edge": "#9ca3af",
    "control_whisker": "#9ca3af",
    "control_median": "#6b7280",
    "control_scatter_fill": "#e5e7eb",
    "control_scatter_edge": "#9ca3af",
    "replicate_dot": "#4b5563",
    "dataset_palette": [
        "#2b6a99",
        "#4e91c2",
        "#7db5dc",
        "#a8cee8",
        "#64748b",
        "#94a3b8",
        "#cbd5e1",
    ],
    "spine_linewidth": 1.3,
    "tick_width": 1.2,
    "dpi_png": 300,
    "dpi_jpg": 200,
    "jpg_quality": 92,
}

SUPPORTED_FORMATS = {"png", "svg", "jpg", "jpeg", "pdf"}


@dataclass(frozen=True)
class PlotCandidate:
    """Single column in a grouped score plot or point in a scatter plot."""

    candidate_id: str
    label: str
    family: str = "local"  # "local", "commercial", "control", or "local_agent"
    scores: tuple[float, ...] = ()  # 0-100 percentage scale
    runtime_minutes: float | None = None
    failed: bool = False
    failure_text: str = "failed"
    position: float | None = None
    quantization: str | None = None
    model_file: str | None = None
    model_params: str | None = None

    @property
    def mean_score(self) -> float | None:
        if not self.scores:
            return None
        return sum(self.scores) / len(self.scores)


@dataclass(frozen=True)
class PlotGroup:
    """Visual X-axis group separated by a horizontal group divider rule."""

    label: str
    candidates: tuple[PlotCandidate, ...]
    italic_subtitle: str | None = None
    rule_span: tuple[float, float] | None = None


@dataclass(frozen=True)
class ScatterPoint:
    """Single point for the score-vs-runtime publication scatter plot."""

    candidate_id: str
    label: str
    runtime_minutes: float
    score_pct: float
    family: str = "local"  # "local" | "commercial" | "control"


@dataclass
class PlotRenderResult:
    """Metadata returned by publication plot renderers (useful for manifests and tests)."""

    output_paths: list[Path] = field(default_factory=list)
    label_bboxes: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


def _apply_rcparams() -> None:
    plt.rcParams["font.family"] = PUBLICATION_STYLE["font_family"]
    plt.rcParams["font.sans-serif"] = PUBLICATION_STYLE["font_sans_serif"]
    plt.rcParams["svg.fonttype"] = PUBLICATION_STYLE["svg_fonttype"]
    plt.rcParams["axes.edgecolor"] = PUBLICATION_STYLE["ink"]
    plt.rcParams["axes.labelcolor"] = PUBLICATION_STYLE["ink"]
    plt.rcParams["xtick.color"] = PUBLICATION_STYLE["ink"]
    plt.rcParams["ytick.color"] = PUBLICATION_STYLE["ink"]


def apply_publication_axes_style(ax: Any) -> None:
    """Apply the shared spineless, gridless publication axes look."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(PUBLICATION_STYLE["ink"])
    ax.spines["bottom"].set_color(PUBLICATION_STYLE["ink"])
    ax.spines["left"].set_linewidth(PUBLICATION_STYLE["spine_linewidth"])
    ax.spines["bottom"].set_linewidth(PUBLICATION_STYLE["spine_linewidth"])
    ax.tick_params(
        axis="both",
        width=PUBLICATION_STYLE["tick_width"],
        colors=PUBLICATION_STYLE["ink"],
    )
    ax.grid(False)


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
        if math.isnan(parsed) or math.isinf(parsed):
            return None
        return parsed
    except (TypeError, ValueError):
        return None


def _to_percentage(value: float) -> float:
    """Normalize a 0..1 fraction to 0..100 percentage scale (idempotent for >1.01)."""
    return value * 100.0 if value <= 1.0001 else value


def _load_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    raw = path.with_suffix(path.suffix + ".raw.json")
    if raw.exists():
        return list(read_export_companion(path).get("rows", []))
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _normalize_formats(formats: Sequence[str] | str) -> list[str]:
    if isinstance(formats, str):
        items = [part.strip().casefold() for part in formats.split(",") if part.strip()]
    else:
        items = [str(part).strip().casefold() for part in formats if str(part).strip()]
    normalized: list[str] = []
    for fmt in items:
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported plot format '{fmt}'. Supported: {sorted(SUPPORTED_FORMATS)}")
        if fmt not in normalized:
            normalized.append(fmt)
    if not normalized:
        return ["png", "svg"]
    return normalized


def _save_figure(fig: Any, base_path: Path, formats: Sequence[str]) -> list[Path]:
    """Save figure to one or more formats (e.g. PNG + SVG) without mutating existing dirs."""
    base_no_ext = base_path.with_suffix("") if base_path.suffix.casefold().lstrip(".") in SUPPORTED_FORMATS else base_path
    base_no_ext.parent.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for fmt in _normalize_formats(formats):
        target = base_no_ext.with_suffix(f".{fmt}")
        if fmt == "png":
            fig.savefig(
                target,
                dpi=PUBLICATION_STYLE["dpi_png"],
                facecolor="white",
                bbox_inches="tight",
                pad_inches=0.18,
            )
        elif fmt in {"jpg", "jpeg"}:
            fig.savefig(
                target,
                dpi=PUBLICATION_STYLE["dpi_jpg"],
                facecolor="white",
                bbox_inches="tight",
                pad_inches=0.18,
                pil_kwargs={"quality": PUBLICATION_STYLE["jpg_quality"]},
            )
        elif fmt == "svg":
            fig.savefig(target, format="svg", facecolor="white", bbox_inches="tight", pad_inches=0.18)
        elif fmt == "pdf":
            fig.savefig(target, format="pdf", facecolor="white", bbox_inches="tight", pad_inches=0.18)
        written.append(target)
    return written


def clean_model_display_name(raw_name: str, overrides: dict[str, str] | None = None) -> str:
    """Turn a model id like 'qwen/qwen3.8-27b' into a clean publication label like 'Qwen3.8-27b'."""
    text = str(raw_name or "").strip()
    if overrides:
        if text in overrides:
            return overrides[text]
        short_key = text.split("/")[-1]
        if short_key in overrides:
            return overrides[short_key]
    if not text:
        return "Unknown"
    leaf = text.split("/")[-1]
    leaf = re.sub(r"(?i)^models[-_]", "", leaf)
    # Capitalize the leading token nicely while preserving version numbers and casing of acronyms
    if leaf.lower().startswith("gpt-"):
        return "GPT-" + leaf[4:].capitalize()
    if leaf.lower().startswith("glm-"):
        return "GLM-" + leaf[4:]
    if leaf.lower().startswith("qwen"):
        return "Qwen" + leaf[4:]
    if leaf.lower().startswith("gemma"):
        return "Gemma" + leaf[5:]
    if leaf.lower().startswith("ministral"):
        return "Ministral" + leaf[9:]
    if leaf.lower().startswith("nemotron"):
        return "Nemotron" + leaf[8:]
    if leaf.lower().startswith("nuextract"):
        return "NuExtract" + leaf[9:]
    if leaf.lower().startswith("llama"):
        return "Llama" + leaf[5:]
    return leaf[0].upper() + leaf[1:] if leaf else "Unknown"


def format_candidate_label(
    base_label: str,
    *,
    quantization: str | None = None,
    include_quantization: bool = False,
) -> str:
    """Optionally append a compact quantization badge to a candidate display label."""
    if not include_quantization or not quantization:
        return base_label
    quant = str(quantization).strip()
    if not quant or quant.casefold() in base_label.casefold():
        return base_label
    return f"{base_label}\n({quant})"


def _family_colors(family: str) -> dict[str, str]:
    normalized = str(family or "local").strip().casefold()
    if normalized == "local":
        return {
            "bar_fill": PUBLICATION_STYLE["local_bar_fill"],
            "bar_edge": PUBLICATION_STYLE["local_bar_edge"],
            "box_fill": PUBLICATION_STYLE["local_box_fill"],
            "box_edge": PUBLICATION_STYLE["local_box_edge"],
            "whisker": PUBLICATION_STYLE["local_whisker"],
            "median": PUBLICATION_STYLE["local_median"],
            "scatter_fill": PUBLICATION_STYLE["local_scatter_fill"],
            "scatter_edge": PUBLICATION_STYLE["local_scatter_edge"],
            "scatter_label": PUBLICATION_STYLE["scatter_label_local"],
        }
    if normalized == "control":
        return {
            "bar_fill": PUBLICATION_STYLE["control_bar_fill"],
            "bar_edge": PUBLICATION_STYLE["control_bar_edge"],
            "box_fill": PUBLICATION_STYLE["control_box_fill"],
            "box_edge": PUBLICATION_STYLE["control_box_edge"],
            "whisker": PUBLICATION_STYLE["control_whisker"],
            "median": PUBLICATION_STYLE["control_median"],
            "scatter_fill": PUBLICATION_STYLE["control_scatter_fill"],
            "scatter_edge": PUBLICATION_STYLE["control_scatter_edge"],
            "scatter_label": PUBLICATION_STYLE["scatter_label_commercial"],
        }
    # commercial / local_agent / external default to cool neutral gray
    return {
        "bar_fill": PUBLICATION_STYLE["commercial_bar_fill"],
        "bar_edge": PUBLICATION_STYLE["commercial_bar_edge"],
        "box_fill": PUBLICATION_STYLE["commercial_box_fill"],
        "box_edge": PUBLICATION_STYLE["commercial_box_edge"],
        "whisker": PUBLICATION_STYLE["commercial_whisker"],
        "median": PUBLICATION_STYLE["commercial_median"],
        "scatter_fill": PUBLICATION_STYLE["commercial_scatter_fill"],
        "scatter_edge": PUBLICATION_STYLE["commercial_scatter_edge"],
        "scatter_label": PUBLICATION_STYLE["scatter_label_commercial"],
    }


def _assign_group_positions(
    groups: Sequence[PlotGroup],
    *,
    group_gap: float = 1.0,
) -> tuple[list[tuple[PlotCandidate, float]], list[tuple[float, float, str, str | None]], tuple[float, float]]:
    """Assign x-positions for every candidate and compute group divider spans."""
    positioned: list[tuple[PlotCandidate, float]] = []
    rules: list[tuple[float, float, str, str | None]] = []
    cursor = 1.0

    for group_idx, group in enumerate(groups):
        if group_idx > 0:
            cursor += group_gap
        group_positions: list[float] = []
        for candidate in group.candidates:
            pos = float(candidate.position) if candidate.position is not None else cursor
            positioned.append((candidate, pos))
            group_positions.append(pos)
            cursor = max(cursor, pos) + 1.0
        if group_positions:
            if group.rule_span is not None:
                start, end = group.rule_span
            else:
                start = min(group_positions) - 0.55
                end = max(group_positions) + 0.55
            rules.append((start, end, group.label, group.italic_subtitle))

    if not positioned:
        return [], [], (0.0, 1.0)
    all_x = [pos for _, pos in positioned]
    x_min = min(min(all_x) - 0.9, min(r[0] for r in rules) - 0.4) if rules else min(all_x) - 0.9
    x_max = max(max(all_x) + 0.9, max(r[1] for r in rules) + 0.4) if rules else max(all_x) + 0.9
    return positioned, rules, (x_min, x_max)


def render_grouped_score_plot(
    *,
    groups: Sequence[PlotGroup],
    output_path: Path,
    formats: Sequence[str] = ("png", "svg"),
    bar_underlay: bool = False,
    show_legend: bool = False,
    point_label: str = "benchmark",
    ylabel: str = "Score (%)",
    title: str | None = None,
    figsize: tuple[float, float] | None = None,
    x_limit: tuple[float, float] | None = None,
    y_limit: tuple[float, float] = (0.0, 110.0),
    rotate_labels: float = 45.0,
) -> PlotRenderResult:
    """Render an Illustrator-aligned grouped boxplot/bar comparison figure."""
    _apply_rcparams()
    positioned, group_rules, auto_xlim = _assign_group_positions(groups)
    if not positioned:
        raise ValueError("Cannot render grouped score plot with zero candidates")

    scored_items = [(cand, pos) for cand, pos in positioned if not cand.failed and cand.scores]
    failed_items = [(cand, pos) for cand, pos in positioned if cand.failed or not cand.scores]

    # Dynamic sizing so narrow 2-column and wide 22-column charts stay crisp without clipping
    total_span = (x_limit[1] - x_limit[0]) if x_limit else (auto_xlim[1] - auto_xlim[0])
    max_label_len = max((max((len(line) for line in cand.label.splitlines()), default=0) for cand, _ in positioned), default=10)
    has_subtitle = any(rule[3] is not None or "\n" in rule[2] for rule in group_rules)

    if figsize is None:
        min_width = 6.8 if show_legend else 4.6
        width = max(min_width, min(20.5, total_span * 0.92 + (2.6 if show_legend else 0.9)))
        height = max(6.4, min(8.8, 5.2 + max_label_len * 0.085 + (0.6 if has_subtitle else 0.0)))
        figsize = (width, height)

    fig, ax = plt.subplots(figsize=figsize)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    if scored_items:
        positions = [pos for _, pos in scored_items]
        data = [list(cand.scores) for cand, _ in scored_items]
        means = [sum(vals) / len(vals) for vals in data]

        if bar_underlay:
            bar_fills = [_family_colors(cand.family)["bar_fill"] for cand, _ in scored_items]
            bar_edges = [_family_colors(cand.family)["bar_edge"] for cand, _ in scored_items]
            ax.bar(
                positions,
                means,
                width=0.72,
                color=bar_fills,
                edgecolor=bar_edges,
                linewidth=1.0,
                alpha=0.95,
                zorder=1,
            )

        # Render each boxplot individually so family colors (local steel-blue vs commercial gray)
        # apply to boxes, whiskers, caps, and medians cleanly.
        for (cand, pos), values in zip(scored_items, data, strict=True):
            palette = _family_colors(cand.family)
            # Only draw a full boxplot when there are multiple observations OR when bar_underlay is off;
            # with a single replicate and bar_underlay=True the crisp bar + mean line + dot is cleaner.
            if len(values) > 1 or not bar_underlay:
                box = ax.boxplot(
                    [values],
                    positions=[pos],
                    widths=0.62,
                    showmeans=True,
                    meanline=True,
                    showfliers=False,
                    patch_artist=True,
                    medianprops={"color": palette["median"], "linewidth": 1.5, "zorder": 4},
                    meanprops={"color": PUBLICATION_STYLE["ink"], "linestyle": "-", "linewidth": 2.2, "zorder": 5},
                    whiskerprops={"color": palette["whisker"], "linewidth": 1.1, "zorder": 3},
                    capprops={"color": palette["whisker"], "linewidth": 1.1, "zorder": 3},
                )
                for patch in box["boxes"]:
                    patch.set_facecolor(palette["box_fill"])
                    patch.set_edgecolor(palette["box_edge"])
                    patch.set_linewidth(1.0)
                    patch.set_alpha(0.68 if not bar_underlay else 0.25)
                    patch.set_zorder(2)
            else:
                ax.plot(
                    [pos - 0.34, pos + 0.34],
                    [values[0], values[0]],
                    color=PUBLICATION_STYLE["ink"],
                    linewidth=2.0,
                    zorder=5,
                )

            # Replicate dots (horizontally spread evenly like the Illustrator plots)
            count = len(values)
            offsets = [0.0] if count == 1 else [(-0.16 + (0.32 * idx / (count - 1))) for idx in range(count)]
            ax.scatter(
                [pos + offset for offset in offsets],
                values,
                color=PUBLICATION_STYLE["replicate_dot"],
                s=18,
                alpha=0.62,
                linewidths=0,
                zorder=6,
            )

            # Direct bold 1-decimal mean label above highest point
            mean_val = sum(values) / len(values)
            top_val = max(values)
            y_label_pos = top_val + (y_limit[1] - y_limit[0]) * 0.022
            lbl = ax.text(
                pos,
                y_label_pos,
                f"{mean_val:.1f}",
                ha="center",
                va="bottom",
                fontsize=9.5,
                fontweight="bold",
                color=PUBLICATION_STYLE["ink"],
                zorder=7,
            )
            lbl.set_gid("boxplot-mean-label")

    # Render failed candidate slots cleanly inside their group
    for cand, pos in failed_items:
        ax.text(
            pos,
            max(6.0, y_limit[0] + (y_limit[1] - y_limit[0]) * 0.075),
            cand.failure_text or "failed",
            ha="center",
            va="bottom",
            fontsize=10.0,
            color=PUBLICATION_STYLE["ink"],
            zorder=5,
        )

    ax.set_ylim(*y_limit)
    if y_limit[0] == 0.0 and y_limit[1] >= 100.0:
        ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_xlim(*(x_limit if x_limit is not None else auto_xlim))
    ax.set_ylabel(ylabel, fontsize=12, labelpad=8)
    if title:
        ax.set_title(title, fontsize=12.5, fontweight="semibold", pad=12, color=PUBLICATION_STYLE["ink"])

    apply_publication_axes_style(ax)

    # X-axis ticks: show labels for scored items AND any failed items that carry an explicit label
    tick_items = [(cand, pos) for cand, pos in positioned if cand.label.strip()]
    tick_positions = [pos for _, pos in tick_items]
    tick_labels = [cand.label for cand, _ in tick_items]

    # Place group rules between the x-axis spine and the rotated candidate tick labels
    # (matching the exact layout in the Illustrator-polished docs figures).
    has_group_rules = bool(group_rules)
    tick_pad = (58 if has_subtitle else 42) if has_group_rules else 8
    ax.set_xticks(tick_positions)
    ax.set_xticklabels(
        tick_labels,
        rotation=rotate_labels,
        ha="right" if rotate_labels else "center",
        rotation_mode="anchor" if rotate_labels else None,
        fontsize=9.5,
    )
    ax.tick_params(axis="x", pad=tick_pad, length=4)

    for start, end, group_label, italic_subtitle in group_rules:
        ax.plot(
            [start, end],
            [-0.048, -0.048],
            transform=ax.get_xaxis_transform(),
            color=PUBLICATION_STYLE["ink"],
            linewidth=1.1,
            clip_on=False,
        )
        ax.text(
            (start + end) / 2.0,
            -0.068,
            group_label,
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="top",
            fontsize=11.0,
            color=PUBLICATION_STYLE["ink"],
            clip_on=False,
        )
        if italic_subtitle:
            ax.text(
                (start + end) / 2.0,
                -0.125,
                italic_subtitle,
                transform=ax.get_xaxis_transform(),
                ha="center",
                va="top",
                fontsize=9.8,
                fontstyle="italic",
                color=PUBLICATION_STYLE["ink"],
                clip_on=False,
            )

    if show_legend:
        legend_handles = [
            Line2D([0], [0], color=PUBLICATION_STYLE["ink"], linewidth=2.2, label="mean (value labeled)"),
            Line2D([0], [0], color=PUBLICATION_STYLE["local_median"], linewidth=1.5, label="median"),
            Line2D(
                [0],
                [0],
                marker="o",
                color="none",
                markerfacecolor=PUBLICATION_STYLE["replicate_dot"],
                markersize=5,
                label=point_label,
            ),
        ]
        ax.legend(
            handles=legend_handles,
            loc="center left",
            bbox_to_anchor=(1.01, 0.22),
            frameon=False,
            fontsize=9.5,
        )

    # Dynamic subplot margins so long rotated labels + group rules + right legend never clip
    bottom_margin = min(0.50, max(0.28, 0.16 + max_label_len * 0.0085 + (0.06 if has_subtitle else 0.0)))
    right_margin = min(0.84, max(0.58, 1.0 - 2.25 / figsize[0])) if show_legend else 0.97
    left_margin = max(0.10, min(0.18, 0.85 / figsize[0]))
    fig.subplots_adjust(left=left_margin, right=right_margin, top=0.95 if not title else 0.91, bottom=bottom_margin)

    written = _save_figure(fig, output_path, formats)
    plt.close(fig)
    return PlotRenderResult(
        output_paths=written,
        metadata={
            "plot_type": "grouped_score",
            "candidate_count": len(positioned),
            "scored_count": len(scored_items),
            "failed_count": len(failed_items),
            "bar_underlay": bar_underlay,
        },
    )


def _bboxes_overlap(a: Bbox, b: Bbox, pad_px: float = 3.0) -> bool:
    return not (
        (a.x1 + pad_px) <= b.x0
        or (b.x1 + pad_px) <= a.x0
        or (a.y1 + pad_px) <= b.y0
        or (b.y1 + pad_px) <= a.y0
    )


def _bbox_intersection_area(a: Bbox, b: Bbox, pad_px: float = 3.0) -> float:
    x_overlap = min(a.x1 + pad_px, b.x1 + pad_px) - max(a.x0 - pad_px, b.x0 - pad_px)
    y_overlap = min(a.y1 + pad_px, b.y1 + pad_px) - max(a.y0 - pad_px, b.y0 - pad_px)
    if x_overlap <= 0 or y_overlap <= 0:
        return 0.0
    return float(x_overlap * y_overlap)


def _place_non_overlapping_labels(
    fig: Any,
    ax: Any,
    points: Sequence[ScatterPoint],
    *,
    fontsize: float = 9.5,
) -> dict[str, tuple[float, float, float, float]]:
    """Greedy bounding-box collision-avoiding direct labels in display coordinates."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    axes_bbox = ax.get_window_extent(renderer=renderer)
    dpi = float(fig.dpi)
    pt_to_px = dpi / 72.0

    # Convert every scatter point to display pixels and build padded marker exclusion boxes
    dot_radius_px = 7.5 * pt_to_px
    dot_coords: list[tuple[float, float]] = []
    dot_bboxes: list[Bbox] = []
    for pt in points:
        dx, dy = ax.transData.transform((pt.runtime_minutes, pt.score_pct))
        dot_coords.append((float(dx), float(dy)))
        dot_bboxes.append(Bbox.from_extents(dx - dot_radius_px, dy - dot_radius_px, dx + dot_radius_px, dy + dot_radius_px))

    # Candidate offset ring: (dx_pt, dy_pt, ha, va) ordered from cleanest to fallback rings
    candidate_offsets: list[tuple[float, float, str, str]] = [
        (8, 3, "left", "bottom"),
        (8, -3, "left", "top"),
        (-8, 3, "right", "bottom"),
        (-8, -3, "right", "top"),
        (0, 9, "center", "bottom"),
        (0, -10, "center", "top"),
        (10, 0, "left", "center"),
        (-10, 0, "right", "center"),
        (14, 11, "left", "bottom"),
        (-14, 11, "right", "bottom"),
        (14, -12, "left", "top"),
        (-14, -12, "right", "top"),
        (0, 18, "center", "bottom"),
        (0, -19, "center", "top"),
        (22, 16, "left", "bottom"),
        (-22, 16, "right", "bottom"),
        (22, -17, "left", "top"),
        (-22, -17, "right", "top"),
        (28, 0, "left", "center"),
        (-28, 0, "right", "center"),
        (0, 28, "center", "bottom"),
        (0, -29, "center", "top"),
        (32, 24, "left", "bottom"),
        (-32, 24, "right", "bottom"),
        (32, -25, "left", "top"),
        (-32, -25, "right", "top"),
    ]

    # Sort highest-score / leftmost points first so hero models claim the cleanest slots
    order = sorted(range(len(points)), key=lambda i: (-points[i].score_pct, points[i].runtime_minutes))
    placed_bboxes: list[Bbox] = []
    placed_map: dict[str, tuple[float, float, float, float]] = {}

    for idx in order:
        pt = points[idx]
        palette = _family_colors(pt.family)
        label_color = palette["scatter_label"]

        # Measure raw label width & height once using a temporary text object
        probe = ax.text(
            0.0,
            0.0,
            pt.label,
            fontsize=fontsize,
            fontstyle="italic",
            alpha=0.0,
        )
        fig.canvas.draw()
        raw_bb = probe.get_window_extent(renderer=renderer)
        probe.remove()
        text_w = float(raw_bb.width)
        text_h = float(raw_bb.height)

        anchor_x, anchor_y = dot_coords[idx]
        best_cost = float("inf")
        best_choice = candidate_offsets[0]
        best_bb = Bbox.from_extents(anchor_x, anchor_y, anchor_x + text_w, anchor_y + text_h)

        for dx_pt, dy_pt, ha, va in candidate_offsets:
            px = anchor_x + dx_pt * pt_to_px
            py = anchor_y + dy_pt * pt_to_px
            if ha == "left":
                x0, x1 = px, px + text_w
            elif ha == "right":
                x0, x1 = px - text_w, px
            else:
                x0, x1 = px - text_w / 2.0, px + text_w / 2.0

            if va == "bottom":
                y0, y1 = py, py + text_h
            elif va == "top":
                y0, y1 = py - text_h, py
            else:
                y0, y1 = py - text_h / 2.0, py + text_h / 2.0

            cand_bb = Bbox.from_extents(x0, y0, x1, y1)

            # Compute cost: heavy penalty for overlapping other labels or dots or leaving axes
            label_overlap = sum(_bbox_intersection_area(cand_bb, other, pad_px=4.0) for other in placed_bboxes)
            dot_overlap = sum(_bbox_intersection_area(cand_bb, dbb, pad_px=2.0) for dbb in dot_bboxes)
            out_of_bounds = 0.0
            if x0 < axes_bbox.x0 + 2.0:
                out_of_bounds += (axes_bbox.x0 + 2.0 - x0) * text_h
            if x1 > axes_bbox.x1 - 2.0:
                out_of_bounds += (x1 - (axes_bbox.x1 - 2.0)) * text_h
            if y0 < axes_bbox.y0 + 2.0:
                out_of_bounds += (axes_bbox.y0 + 2.0 - y0) * text_w
            if y1 > axes_bbox.y1 - 2.0:
                out_of_bounds += (y1 - (axes_bbox.y1 - 2.0)) * text_w

            dist_penalty = math.hypot(dx_pt, dy_pt) * 2.0
            cost = label_overlap * 200.0 + dot_overlap * 120.0 + out_of_bounds * 80.0 + dist_penalty
            if cost < best_cost:
                best_cost = cost
                best_choice = (dx_pt, dy_pt, ha, va)
                best_bb = cand_bb
                if label_overlap == 0.0 and dot_overlap == 0.0 and out_of_bounds == 0.0 and dist_penalty <= 24.0:
                    break

        dx_pt, dy_pt, ha, va = best_choice
        use_connector = math.hypot(dx_pt, dy_pt) >= 18.0
        arrowprops = (
            {
                "arrowstyle": "-",
                "color": PUBLICATION_STYLE["connector_color"],
                "lw": 0.75,
                "shrinkA": 2,
                "shrinkB": 4,
            }
            if use_connector
            else None
        )
        annotation = ax.annotate(
            pt.label,
            xy=(pt.runtime_minutes, pt.score_pct),
            xytext=(dx_pt, dy_pt),
            textcoords="offset points",
            ha=ha,
            va=va,
            fontsize=fontsize,
            fontstyle="italic",
            color=label_color,
            arrowprops=arrowprops,
            zorder=6,
        )
        annotation.set_gid(f"scatter-label:{pt.candidate_id}")
        placed_bboxes.append(best_bb)
        placed_map[pt.candidate_id] = (float(best_bb.x0), float(best_bb.y0), float(best_bb.x1), float(best_bb.y1))

    return placed_map


def render_score_vs_runtime_scatter(
    *,
    points: Sequence[ScatterPoint],
    output_path: Path,
    formats: Sequence[str] = ("png", "svg"),
    footer_text: str | None = None,
    xlabel: str = "Runtime (minutes)",
    ylabel: str = "Average Score (%)",
    title: str | None = None,
    figsize: tuple[float, float] = (8.4, 6.2),
    y_limit: tuple[float, float] | None = None,
) -> PlotRenderResult:
    """Render the publication score-vs-runtime scatter with collision-avoiding direct labels."""
    _apply_rcparams()
    if not points:
        raise ValueError("Cannot render score-vs-runtime scatter with zero points")

    fig, ax = plt.subplots(figsize=figsize)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    # Plot commercial / control points beneath local points so steel-blue hero dots stay prominent
    ordered_points = sorted(points, key=lambda p: 0 if p.family != "local" else 1)
    for pt in ordered_points:
        palette = _family_colors(pt.family)
        is_local = pt.family == "local"
        ax.scatter(
            [pt.runtime_minutes],
            [pt.score_pct],
            s=125 if is_local else 110,
            color=palette["scatter_fill"],
            edgecolors=palette["scatter_edge"],
            linewidths=1.2 if is_local else 0.9,
            zorder=4 if is_local else 3,
        )

    xs = [pt.runtime_minutes for pt in points]
    ys = [pt.score_pct for pt in points]
    x_min, x_max = min(xs), max(xs)
    x_span = max(x_max - x_min, 1.0)
    ax.set_xlim(max(0.0, x_min - x_span * 0.14), x_max + x_span * 0.24)

    if y_limit is not None:
        ax.set_ylim(*y_limit)
    else:
        y_min, y_max = min(ys), max(ys)
        y_span = max(y_max - y_min, 10.0)
        low = max(0.0, math.floor((y_min - y_span * 0.16) / 10.0) * 10.0)
        high = min(105.0, math.ceil((y_max + y_span * 0.16) / 10.0) * 10.0)
        ax.set_ylim(low, max(high, low + 10.0))

    ax.set_xlabel(xlabel, fontsize=12, labelpad=8)
    ax.set_ylabel(ylabel, fontsize=12, labelpad=8)
    if title:
        ax.set_title(title, fontsize=12.5, fontweight="semibold", pad=12, color=PUBLICATION_STYLE["ink"])

    apply_publication_axes_style(ax)

    bottom_margin = 0.19 if footer_text else 0.14
    fig.subplots_adjust(left=0.12, right=0.96, top=0.95 if not title else 0.91, bottom=bottom_margin)

    # Place labels after subplot margins are finalized so display coordinates match final canvas
    placed_map = _place_non_overlapping_labels(fig, ax, list(points), fontsize=9.5)

    if footer_text:
        fig.text(
            0.54,
            0.035,
            footer_text,
            ha="center",
            va="bottom",
            fontsize=10.5,
            fontstyle="italic",
            color=PUBLICATION_STYLE["ink"],
        )

    written = _save_figure(fig, output_path, formats)
    plt.close(fig)
    return PlotRenderResult(
        output_paths=written,
        label_bboxes=placed_map,
        metadata={
            "plot_type": "score_vs_runtime",
            "point_count": len(points),
            "footer_text": footer_text,
        },
    )


def render_per_dataset_grouped_plot(
    *,
    benchmarks: Sequence[str],
    series: Sequence[tuple[str, str, Sequence[float | None]]],  # (label, family, scores_by_benchmark_pct)
    output_path: Path,
    formats: Sequence[str] = ("png", "svg"),
    ylabel: str = "Score (%)",
    title: str | None = None,
    figsize: tuple[float, float] | None = None,
) -> PlotRenderResult:
    """Render a publication multi-domain benchmark breakdown grouped bar chart."""
    _apply_rcparams()
    if not benchmarks or not series:
        raise ValueError("Cannot render per-dataset breakdown with empty benchmarks or series")

    n_bench = len(benchmarks)
    n_series = len(series)
    dense_series = n_series >= 5
    group_width = min(0.86 if dense_series else 0.80, max(0.46, n_series * 0.24))
    bar_width = group_width / max(n_series, 1)

    if figsize is None:
        max_width = 20.0 if dense_series else 17.0
        width = max(8.2, min(max_width, n_bench * max(1.65, n_series * 0.44) + 3.2))
        height = 6.2 if dense_series else 5.8
        figsize = (width, height)

    fig, ax = plt.subplots(figsize=figsize)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    local_palette = PUBLICATION_STYLE["dataset_palette"]
    local_idx = 0
    x_centers = list(range(n_bench))
    label_texts: list[tuple[str, Any]] = []

    for s_idx, (label, family, vals) in enumerate(series):
        offset = -group_width / 2.0 + (s_idx + 0.5) * bar_width
        xs = [x + offset for x in x_centers]
        heights = [v if v is not None else 0.0 for v in vals]
        if family == "local":
            color = local_palette[local_idx % len(local_palette)]
            local_idx += 1
        else:
            color = PUBLICATION_STYLE["commercial_bar_fill"]

        bars = ax.bar(
            xs,
            heights,
            width=bar_width * (0.86 if dense_series else 0.84),
            label=label,
            color=color,
            edgecolor=PUBLICATION_STYLE["ink"],
            linewidth=0.8,
            zorder=2,
        )
        for b_idx, (bar, raw_val) in enumerate(zip(bars, vals, strict=True)):
            if raw_val is None:
                continue
            text_fontsize = (7.2 if n_series >= 7 else 7.6) if dense_series else (7.6 if n_series >= 3 else 8.4)
            txt = ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                raw_val + (1.6 if dense_series else 1.8),
                f"{raw_val:.1f}",
                ha="center",
                va="bottom",
                rotation=90 if dense_series else 0,
                fontsize=text_fontsize,
                fontweight="bold",
                color=PUBLICATION_STYLE["ink"],
            )
            label_texts.append((f"{s_idx}:{b_idx}", txt))

    clean_bench_labels = [str(b).replace("_", " ") for b in benchmarks]
    ax.set_xticks(x_centers)
    ax.set_xticklabels(clean_bench_labels, rotation=24, ha="right", rotation_mode="anchor", fontsize=9.5)
    ax.set_ylim(0, 118 if dense_series else 112)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel(ylabel, fontsize=12, labelpad=8)
    if title:
        ax.set_title(title, fontsize=12.5, fontweight="semibold", pad=12, color=PUBLICATION_STYLE["ink"])

    apply_publication_axes_style(ax)
    ax.legend(
        loc="upper left",
        bbox_to_anchor=(1.01, 1.0),
        frameon=False,
        fontsize=9.2,
    )
    left_margin = 0.06 if dense_series else 0.10
    right_margin = 0.81 if dense_series else 0.77
    fig.subplots_adjust(left=left_margin, right=right_margin, top=0.94 if not title else 0.90, bottom=0.26)

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    placed_map: dict[str, tuple[float, float, float, float]] = {}
    for key, txt in label_texts:
        bb = txt.get_window_extent(renderer=renderer)
        placed_map[key] = (float(bb.x0), float(bb.y0), float(bb.x1), float(bb.y1))

    written = _save_figure(fig, output_path, formats)
    plt.close(fig)
    return PlotRenderResult(
        output_paths=written,
        label_bboxes=placed_map,
        metadata={
            "plot_type": "per_dataset_breakdown",
            "benchmark_count": n_bench,
            "series_count": n_series,
            "rotated_value_labels": dense_series,
        },
    )


def _is_external_row(row: dict[str, Any]) -> bool:
    cid = str(row.get("candidate_id") or "")
    pbid = str(row.get("prompt_bundle_id") or "")
    model = str(row.get("text_model_id") or "")
    return (
        cid.startswith("ext_")
        or cid.startswith("external_")
        or pbid == "external_result"
        or model.startswith("external_")
    )


def _infer_family(row: dict[str, Any]) -> str:
    cid = str(row.get("candidate_id") or "").casefold()
    if cid.startswith("ext_gold") or "control" in cid or "shuffle" in cid:
        return "control"
    if _is_external_row(row):
        return "commercial"
    return "local"


def _load_experiment_candidates(
    experiment_dir: Path,
    *,
    primary_metric: str = "content_correctness",
    display_names: dict[str, str] | None = None,
    include_quantization_in_labels: bool = False,
) -> tuple[dict[str, PlotCandidate], dict[str, dict[str, float]], dict[str, Any]]:
    """Read results.csv, replicate_results.csv, benchmark_summary.csv, and suite_summary.csv."""
    results_dir = experiment_dir / "results"
    results_rows = _load_csv_rows(results_dir / "results.csv")
    replicate_rows = _load_csv_rows(results_dir / "replicate_results.csv")
    benchmark_rows = _load_csv_rows(results_dir / "benchmark_summary.csv")
    suite_rows = _load_csv_rows(results_dir / "suite_summary.csv")

    primary_key = f"primary.{primary_metric}"
    fallback_primary_keys = [
        primary_key,
        "primary.content_correctness",
        "primary.correctness",
        "primary_score",
    ]

    def _extract_score(row: dict[str, str]) -> float | None:
        for key in fallback_primary_keys:
            val = _safe_float(row.get(key))
            if val is not None:
                return _to_percentage(val)
        return None

    # Group replicate-level scores per candidate when available
    replicate_scores_by_cid: dict[str, list[float]] = {}
    replicate_provenance_by_cid: dict[str, dict[str, str | None]] = {}
    benchmark_ids_seen: set[str] = set()
    replicate_indices_seen: set[str] = set()
    for row in replicate_rows:
        cid = str(row.get("candidate_id") or "").strip()
        if not cid:
            continue
        bid = str(row.get("benchmark_id") or "").strip()
        if bid:
            benchmark_ids_seen.add(bid)
        ridx = str(row.get("replicate_index") or "").strip()
        if ridx:
            replicate_indices_seen.add(ridx)
        score = _extract_score(row)
        if score is not None:
            replicate_scores_by_cid.setdefault(cid, []).append(score)
        if cid not in replicate_provenance_by_cid:
            quant = str(row.get("text_model_quantization") or "").strip() or None
            mfile = str(row.get("text_model_file") or "").strip() or None
            mparams = str(row.get("text_model_params") or "").strip() or None
            if quant or mfile or mparams:
                replicate_provenance_by_cid[cid] = {
                    "quantization": quant,
                    "model_file": mfile,
                    "model_params": mparams,
                }

    # Aggregate runtime & suite-level score per candidate from results.csv
    candidates: dict[str, PlotCandidate] = {}
    candidate_provenance: dict[str, dict[str, Any]] = {}
    scored_cells_total: int | None = None
    for row in results_rows:
        cid = str(row.get("candidate_id") or "").strip()
        if not cid:
            continue
        model_id = str(row.get("text_model_id") or cid).strip()
        rep_prov = replicate_provenance_by_cid.get(cid, {})
        quantization = str(row.get("text_model_quantization") or "").strip() or rep_prov.get("quantization")
        model_file = str(row.get("text_model_file") or "").strip() or rep_prov.get("model_file")
        model_params = str(row.get("text_model_params") or "").strip() or rep_prov.get("model_params")
        label = format_candidate_label(
            clean_model_display_name(
                (display_names or {}).get(cid) or model_id,
                overrides=display_names,
            ),
            quantization=quantization,
            include_quantization=include_quantization_in_labels,
        )
        family = _infer_family(row)
        agg_score = _extract_score(row)
        rep_scores = replicate_scores_by_cid.get(cid, [])
        # If there are multiple benchmarks with 1 replicate each, replicate_scores holds per-benchmark scores;
        # if suite_summary has a single aggregate score and replicate_count == 1, keep per-benchmark distribution
        # for boxplots while preserving accurate weighted mean if only one benchmark exists.
        scores = tuple(rep_scores) if rep_scores else ((agg_score,) if agg_score is not None else ())
        runtime_sec = _safe_float(row.get("suite.runtime_total_seconds")) or _safe_float(row.get("runtime_seconds"))
        runtime_min = (runtime_sec / 60.0) if runtime_sec is not None else None
        status = str(row.get("candidate_status") or "").strip().casefold()
        failed = (status == "failed") or (not scores)
        candidates[cid] = PlotCandidate(
            candidate_id=cid,
            label=label,
            family=family,
            scores=scores,
            runtime_minutes=runtime_min,
            failed=failed,
            quantization=quantization,
            model_file=model_file,
            model_params=model_params,
        )
        candidate_provenance[cid] = {
            "text_model_id": model_id,
            "quantization": quantization,
            "model_file": model_file,
            "model_params": model_params,
        }
        cells_val = _safe_float(row.get("suite.scored_cell_count_total")) or _safe_float(row.get("diagnostic.scored_cell_count"))
        if cells_val is not None:
            scored_cells_total = max(scored_cells_total or 0, int(cells_val))

    # Per-benchmark breakdown: candidate_id -> {benchmark_id: score_pct}
    per_benchmark: dict[str, dict[str, float]] = {}
    for row in benchmark_rows:
        cid = str(row.get("candidate_id") or "").strip()
        bid = str(row.get("benchmark_id") or "").strip()
        val = _safe_float(row.get("primary_metric_mean"))
        if cid and bid and val is not None:
            per_benchmark.setdefault(cid, {})[bid] = _to_percentage(val)
            benchmark_ids_seen.add(bid)

    # Also honor suite_summary.csv weighted mean for scatter points (more exact than unweighted benchmark mean)
    suite_weighted_means: dict[str, float] = {}
    for row in suite_rows:
        cid = str(row.get("candidate_id") or "").strip()
        val = _safe_float(row.get("suite_primary_metric_weighted_mean"))
        if cid and val is not None:
            suite_weighted_means[cid] = _to_percentage(val)

    meta = {
        "benchmark_ids": sorted(benchmark_ids_seen),
        "replicate_count": max(1, len(replicate_indices_seen)),
        "scored_cells_total": scored_cells_total,
        "suite_weighted_means": suite_weighted_means,
        "candidate_provenance": candidate_provenance,
    }
    return candidates, per_benchmark, meta


def _infer_point_label(benchmark_count: int, replicate_count: int) -> str:
    """Return a truthful legend label for individual observations plotted in a boxplot."""
    if benchmark_count > 1 and replicate_count <= 1:
        return "benchmark"
    if benchmark_count > 1 and replicate_count > 1:
        return "benchmark \u00d7 replicate"
    return "replicate"


def _build_default_footer(meta: dict[str, Any]) -> str:
    n_bench = len(meta.get("benchmark_ids") or [])
    n_cells = meta.get("scored_cells_total")
    n_reps = int(meta.get("replicate_count") or 1)
    parts: list[str] = []
    if n_bench:
        parts.append(f"{n_bench} benchmark{'s' if n_bench != 1 else ''}")
    if n_cells:
        parts.append(f"{n_cells} cells")
    if n_reps > 1:
        rep_str = f"{n_reps} replicates"
        return f"{', '.join(parts)} \u00d7 {rep_str}" if parts else rep_str
    return ", ".join(parts) if parts else "1 pass"


def _resolve_spec_groups(
    spec_groups: Sequence[dict[str, Any]],
    loaded: dict[str, PlotCandidate],
    display_names: dict[str, str],
) -> list[PlotGroup]:
    resolved: list[PlotGroup] = []
    for raw_group in spec_groups:
        group_cands: list[PlotCandidate] = []
        for entry in raw_group.get("items", []):
            cid = str(entry.get("candidate_id") or entry.get("id") or "")
            base = loaded.get(cid)
            family = str(entry.get("family") or (base.family if base else "local"))
            label = str(entry.get("label") or (base.label if base else clean_model_display_name(cid, display_names)))
            failed = bool(entry.get("failed", False))
            failure_text = str(entry.get("failure_text") or "failed")
            if "scores" in entry and entry["scores"] is not None:
                raw_scores = [_to_percentage(float(v)) for v in entry["scores"]]
                scores = tuple(raw_scores)
            elif base is not None and not failed:
                scores = base.scores
            else:
                scores = ()
            runtime = (
                float(entry["runtime_minutes"])
                if entry.get("runtime_minutes") is not None
                else (base.runtime_minutes if base else None)
            )
            position = float(entry["position"]) if entry.get("position") is not None else None
            group_cands.append(
                PlotCandidate(
                    candidate_id=cid or label,
                    label=label,
                    family=family,
                    scores=scores,
                    runtime_minutes=runtime,
                    failed=failed or (not scores),
                    failure_text=failure_text,
                    position=position,
                )
            )
        span_raw = raw_group.get("rule_span")
        rule_span = (float(span_raw[0]), float(span_raw[1])) if span_raw and len(span_raw) == 2 else None
        resolved.append(
            PlotGroup(
                label=str(raw_group.get("label") or ""),
                candidates=tuple(group_cands),
                italic_subtitle=raw_group.get("italic_subtitle"),
                rule_span=rule_span,
            )
        )
    return resolved


def render_docs_plot_pack(
    experiment_dir: Path,
    output_dir: Path,
    *,
    spec_path: Path | None = None,
    formats: Sequence[str] | str = ("png", "svg"),
    primary_metric: str = "content_correctness",
    prefix: str | None = None,
) -> dict[str, Any]:
    """Generate a complete publication-grade documentation plot pack from an optimizer experiment."""
    fmt_list = _normalize_formats(formats)
    spec: dict[str, Any] = {}
    if spec_path is not None:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))

    display_names: dict[str, str] = dict(spec.get("display_names") or {})
    loaded, per_benchmark, meta = _load_experiment_candidates(
        experiment_dir,
        primary_metric=str(spec.get("primary_metric") or primary_metric),
        display_names=display_names,
        include_quantization_in_labels=bool(spec.get("include_quantization_in_labels", False)),
    )
    if not loaded and not spec.get("groups"):
        raise ValueError(f"No candidate results found in {experiment_dir / 'results'}")

    file_prefix = str(prefix or spec.get("filename_prefix") or experiment_dir.name).strip()
    if file_prefix and not file_prefix.endswith("_"):
        file_prefix = f"{file_prefix}_"

    # Build default groups sorted descending by mean score when no custom spec is provided
    if spec.get("groups"):
        all_groups = _resolve_spec_groups(spec["groups"], loaded, display_names)
    else:
        local_cands = sorted(
            [c for c in loaded.values() if c.family == "local"],
            key=lambda c: (c.mean_score if c.mean_score is not None else -1.0),
            reverse=True,
        )
        commercial_cands = sorted(
            [c for c in loaded.values() if c.family == "commercial"],
            key=lambda c: (c.mean_score if c.mean_score is not None else -1.0),
            reverse=True,
        )
        control_cands = sorted(
            [c for c in loaded.values() if c.family == "control"],
            key=lambda c: (c.mean_score if c.mean_score is not None else -1.0),
            reverse=True,
        )
        all_groups = []
        if local_cands:
            all_groups.append(PlotGroup("Papers-to-table", tuple(local_cands)))
        if commercial_cands:
            all_groups.append(PlotGroup("Commercial", tuple(commercial_cands)))
        if control_cands:
            all_groups.append(PlotGroup("Controls", tuple(control_cands)))

    output_dir.mkdir(parents=True, exist_ok=True)
    generated: dict[str, list[str]] = {}
    point_label = str(
        spec.get("point_label")
        or _infer_point_label(len(meta.get("benchmark_ids") or []), int(meta.get("replicate_count") or 1))
    )

    # 1. All candidates boxplot with legend
    res_all = render_grouped_score_plot(
        groups=all_groups,
        output_path=output_dir / f"{file_prefix}scores_of_all_candidates",
        formats=fmt_list,
        bar_underlay=False,
        show_legend=True,
        point_label=point_label,
    )
    generated["scores_of_all_candidates"] = [str(p) for p in res_all.output_paths]

    # 2. Main docs (pure box + replicate dots) & main README (hero solid bar underlay)
    main_groups = (
        _resolve_spec_groups(spec["main_groups"], loaded, display_names)
        if spec.get("main_groups")
        else [g for g in all_groups if g.label.casefold() != "controls"] or all_groups
    )
    res_docs = render_grouped_score_plot(
        groups=main_groups,
        output_path=output_dir / f"{file_prefix}main_plot_docs",
        formats=fmt_list,
        bar_underlay=False,
        show_legend=False,
    )
    generated["main_plot_docs"] = [str(p) for p in res_docs.output_paths]

    res_readme = render_grouped_score_plot(
        groups=main_groups,
        output_path=output_dir / f"{file_prefix}main_plot_readme",
        formats=fmt_list,
        bar_underlay=True,
        show_legend=False,
    )
    generated["main_plot_readme"] = [str(p) for p in res_readme.output_paths]

    # 3. Score vs Runtime scatter (local + any commercial points with runtime_minutes)
    suite_means = meta.get("suite_weighted_means") or {}
    scatter_points: list[ScatterPoint] = []
    seen_scatter_ids: set[str] = set()
    for group in all_groups:
        for cand in group.candidates:
            if cand.failed or cand.family == "control" or cand.candidate_id in seen_scatter_ids:
                continue
            score = suite_means.get(cand.candidate_id, cand.mean_score)
            if score is None or cand.runtime_minutes is None:
                continue
            seen_scatter_ids.add(cand.candidate_id)
            scatter_points.append(
                ScatterPoint(
                    candidate_id=cand.candidate_id,
                    label=cand.label.replace("\n", " "),
                    runtime_minutes=cand.runtime_minutes,
                    score_pct=score,
                    family=cand.family,
                )
            )
    if scatter_points:
        footer = str(spec.get("footer") or _build_default_footer(meta))
        res_scatter = render_score_vs_runtime_scatter(
            points=scatter_points,
            output_path=output_dir / f"{file_prefix}score_vs_runtime",
            formats=fmt_list,
            footer_text=footer,
        )
        generated["score_vs_runtime"] = [str(p) for p in res_scatter.output_paths]

    # 4. Per-dataset breakdown when multi-benchmark data exists
    benchmarks = list(meta.get("benchmark_ids") or [])
    if len(benchmarks) >= 2 and per_benchmark:
        ordered_cands: list[PlotCandidate] = []
        for group in main_groups:
            for cand in group.candidates:
                if cand.candidate_id in per_benchmark and not cand.failed:
                    ordered_cands.append(cand)
        if ordered_cands:
            series = [
                (
                    cand.label.replace("\n", " "),
                    cand.family,
                    [per_benchmark[cand.candidate_id].get(bid) for bid in benchmarks],
                )
                for cand in ordered_cands
            ]
            res_ds = render_per_dataset_grouped_plot(
                benchmarks=benchmarks,
                series=series,
                output_path=output_dir / f"{file_prefix}per_dataset_breakdown",
                formats=fmt_list,
            )
            generated["per_dataset_breakdown"] = [str(p) for p in res_ds.output_paths]

    # 5. Optional custom extra grouped plots from spec (e.g. compare_to_local_agents, agent_kit)
    for extra in spec.get("extra_grouped_plots") or []:
        name = str(extra.get("name") or "").strip()
        if not name or not extra.get("groups"):
            continue
        extra_groups = _resolve_spec_groups(extra["groups"], loaded, display_names)
        res_extra = render_grouped_score_plot(
            groups=extra_groups,
            output_path=output_dir / f"{file_prefix}{name}",
            formats=fmt_list,
            bar_underlay=bool(extra.get("bar_underlay", False)),
            show_legend=bool(extra.get("show_legend", False)),
            point_label=str(extra.get("point_label") or point_label),
        )
        generated[name] = [str(p) for p in res_extra.output_paths]

    manifest = {
        "experiment_dir": str(experiment_dir),
        "output_dir": str(output_dir),
        "formats": fmt_list,
        "generated": generated,
        "benchmarks": benchmarks,
        "replicate_count": meta.get("replicate_count", 1),
        "point_label": point_label,
        "scored_cells_total": meta.get("scored_cells_total"),
        "candidate_provenance": meta.get("candidate_provenance", {}),
    }
    (output_dir / "docs_plots_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
