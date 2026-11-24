from __future__ import annotations

import argparse
import csv
from pathlib import Path

from paper_optimizer.publication_plots import (
    PlotCandidate,
    PlotGroup,
    render_grouped_score_plot,
)

LOCAL_SPECS = [
    ("cand_0010", "Gemma-4-12b-qat"),
    ("cand_0011", "Qwen3.6-27b"),
    ("cand_0002", "Gemma-4-12b"),
    ("cand_0009", "Qwen3.6-27b-mtp"),
    ("cand_0003", "Gemma-4-26b-a4b"),
    ("cand_0001", "Gemma-4-e4b"),
    ("cand_0007", "Ministral-3-14b-reasoning"),
    ("cand_0004", "GPT-Oss-20b"),
    ("cand_0006", "Nuextract3"),
    ("cand_0005", "Nemotron-3-nano-omni"),
    ("cand_0008", "Glm-4.6v-flash"),
]

COMMERCIAL_SPECS = [
    ("ext_kitchin", "jkitchin/scientific-data-extraction"),
    ("ext_codex", "default"),
    ("ext_agentkit", "jjfroehlich/agent-kit"),
]

CONTROL_SPECS = [
    ("ext_gold", "positive"),
    ("ext_gold_word_shuffle", "negative\nwithin-field shuffle"),
    ("ext_gold_cross_field", "negative\ncross-field shuffle"),
]


def _load_scores(path: Path) -> dict[str, list[float]]:
    grouped: dict[str, list[float]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            candidate_id = str(row.get("candidate_id") or "").strip()
            score = str(row.get("primary_score") or "").strip()
            if candidate_id and score:
                grouped.setdefault(candidate_id, []).append(float(score) * 100.0)
    return grouped


def _make_candidates(
    specs: list[tuple[str, str]],
    scores: dict[str, list[float]],
    *,
    family: str,
) -> tuple[PlotCandidate, ...]:
    result: list[PlotCandidate] = []
    for cid, label in specs:
        vals = scores.get(cid)
        if vals:
            result.append(PlotCandidate(candidate_id=cid, label=label, family=family, scores=tuple(vals)))
    return tuple(result)


def render_all(input_csv: Path, output_dir: Path, *, formats: tuple[str, ...] = ("jpg", "svg")) -> None:
    scores = _load_scores(input_csv)
    prefix = "20260615_004637_compare_models_plots_v2"

    all_local = _make_candidates(LOCAL_SPECS, scores, family="local")
    all_commercial = _make_candidates(COMMERCIAL_SPECS, scores, family="commercial")
    all_controls = _make_candidates(CONTROL_SPECS, scores, family="control")
    failed_local_agents = (
        PlotCandidate("local_agent_codex", "", family="local_agent", failed=True, failure_text="failed"),
        PlotCandidate("local_agent_hermes", "", family="local_agent", failed=True, failure_text="failed"),
    )

    render_grouped_score_plot(
        groups=[
            PlotGroup("Papers-to-table", all_local),
            PlotGroup("Codex", all_commercial, italic_subtitle="GPT-5.5xhigh"),
            PlotGroup("Local agents", failed_local_agents),
            PlotGroup("Controls", all_controls),
        ],
        output_path=output_dir / f"{prefix}_scores_of_all_candidates",
        formats=formats,
        figsize=(20.0, 8.5),
        show_legend=True,
        point_label="benchmark \u00d7 replicate",
    )

    selected_local = _make_candidates(
        [LOCAL_SPECS[idx] for idx in (0, 1, 6, 7, 8, 9, 10)],
        scores,
        family="local",
    )
    agent_kit_item = tuple(
        PlotCandidate(
            "ext_agentkit",
            "Codex with \u201cagent-kit\u201d\nGPT-5.5xhigh",
            family="commercial",
            scores=tuple(scores["ext_agentkit"]),
        )
        for _ in ([1] if "ext_agentkit" in scores else [])
    )
    main_groups = [
        PlotGroup("Papers-to-table", selected_local),
        *( [PlotGroup("Commercial", agent_kit_item)] if agent_kit_item else [] ),
    ]
    render_grouped_score_plot(
        groups=main_groups,
        output_path=output_dir / f"{prefix}_main_plot_docs",
        formats=formats,
        figsize=(9.5, 7.8),
        bar_underlay=False,
    )
    render_grouped_score_plot(
        groups=main_groups,
        output_path=output_dir / f"{prefix}_main_plot_readme",
        formats=formats,
        figsize=(9.5, 7.8),
        bar_underlay=True,
    )

    top_two_local = _make_candidates(LOCAL_SPECS[:2], scores, family="local")
    render_grouped_score_plot(
        groups=[
            PlotGroup("Papers-to-table", top_two_local),
            PlotGroup("Codex\nLocal", (PlotCandidate("codex_local", "", family="local_agent", failed=True),)),
            PlotGroup("Hermes\nLocal", (PlotCandidate("hermes_local", "", family="local_agent", failed=True),)),
        ],
        output_path=output_dir / f"{prefix}_compare_to_local_agents",
        formats=formats,
        figsize=(5.8, 7.5),
    )

    agent_pair = _make_candidates(
        [("ext_codex", "default"), ("ext_agentkit", "\u201cagent-kit\u201d skill")],
        scores,
        family="commercial",
    )
    if agent_pair:
        render_grouped_score_plot(
            groups=[PlotGroup("Codex", agent_pair, italic_subtitle="GPT-5.5xhigh")],
            output_path=output_dir / f"{prefix}_agent_kit",
            formats=formats,
            figsize=(4.2, 7.5),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Regenerate the published 20260615 model-comparison boxplots.")
    parser.add_argument("--input-csv", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--formats", default="jpg,svg", help="Comma-separated output formats (e.g. jpg,svg or png,svg)")
    args = parser.parse_args()
    formats = tuple(part.strip() for part in args.formats.split(",") if part.strip()) or ("jpg", "svg")
    render_all(args.input_csv.resolve(), args.output_dir.resolve(), formats=formats)


if __name__ == "__main__":
    main()
