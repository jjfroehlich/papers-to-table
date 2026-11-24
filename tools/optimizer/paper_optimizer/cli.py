from __future__ import annotations

import argparse
import json
from pathlib import Path

from .benchmarks import load_benchmarks
from .bundle import build_candidate_from_dict
from .diff import compare_runs, format_diff_markdown
from .overnight import generate_overnight_report
from .proposal_tables import write_proposal_tables
from .publication_plots import render_docs_plot_pack
from .results import ResultsWriter
from .settings import load_config
from .study import evaluate_candidate_suite, run_compare_mode, summarize
from .utils import read_json, write_json
from .validation import validate_preflight


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="paper-optimizer")
    sub = parser.add_subparsers(dest="command", required=True)

    preflight = sub.add_parser("preflight", help="Validate config and benchmark wiring without launching candidates")
    preflight.add_argument("--config", type=Path, required=True)

    compare = sub.add_parser("compare", help="Run a compare study")
    compare.add_argument("--config", type=Path, required=True)
    compare.add_argument("--out", type=Path, required=True)
    compare.add_argument("--suite", help="Benchmark suite id from config.benchmark_suites")
    compare.add_argument("--replicates", type=int, help="Override config replicates.count")
    compare.add_argument("--resume", action="store_true", help="Reuse completed candidate rows already present in the output directory")

    eval_candidate = sub.add_parser("evaluate-candidate", help="Evaluate one candidate against a benchmark suite")
    eval_candidate.add_argument("--config", type=Path, required=True)
    eval_candidate.add_argument("--candidate-file", type=Path, required=True)
    eval_candidate.add_argument("--suite", required=True, help="Benchmark suite id such as smoke_suite or dev_suite")
    eval_candidate.add_argument("--out", type=Path, required=True)

    summarize_cmd = sub.add_parser("summarize", help="Rebuild summaries and plots from saved artifacts")
    summarize_cmd.add_argument("--config", type=Path, required=True)
    summarize_cmd.add_argument("--experiment", type=Path, required=True)

    proposals_cmd = sub.add_parser("proposal-tables", help="Export proposal and scored-cell inspection tables")
    proposals_cmd.add_argument("--experiment", type=Path, required=True)

    overnight_cmd = sub.add_parser("overnight-report", help="Build a combined overnight aggregate table and report")
    overnight_cmd.add_argument("--manifest", type=Path, required=True)

    docs_plots_cmd = sub.add_parser(
        "docs-plots",
        help="Generate publication-grade documentation plots (PNG + SVG) aligned with the repo visual style",
    )
    docs_plots_cmd.add_argument("--experiment", type=Path, required=True, help="Optimizer experiment directory")
    docs_plots_cmd.add_argument("--out", type=Path, required=True, help="Output directory for publication figures")
    docs_plots_cmd.add_argument("--spec", type=Path, help="Optional JSON spec for custom groups, external agents, or labels")
    docs_plots_cmd.add_argument("--formats", default="png,svg", help="Comma-separated formats (png,svg,jpg,pdf)")
    docs_plots_cmd.add_argument("--primary-metric", default="content_correctness", help="Primary metric column suffix")
    docs_plots_cmd.add_argument("--prefix", help="Optional filename prefix for generated figures")

    diff_cmd = sub.add_parser(
        "diff",
        help="Compute a paired cell-by-cell and guardrail diff between a baseline run and a candidate run",
    )
    diff_cmd.add_argument("--baseline", type=Path, required=True, help="Baseline optimizer experiment or eval directory")
    diff_cmd.add_argument("--candidate", type=Path, required=True, help="Candidate optimizer experiment or eval directory")
    diff_cmd.add_argument("--baseline-candidate", help="Candidate ID inside baseline experiment when multiple exist")
    diff_cmd.add_argument("--candidate-id", help="Candidate ID inside candidate experiment when multiple exist")
    diff_cmd.add_argument("--replicate", type=int, default=1, help="Replicate index to compare (default: 1)")
    diff_cmd.add_argument("--benchmarks", help="Optional comma-separated benchmark IDs to restrict comparison")
    diff_cmd.add_argument("--min-net-wins", type=int, default=1, help="Minimum net cell wins (wins - losses) to emit keep")
    diff_cmd.add_argument("--min-evidence-grounding", type=float, default=0.85, help="Minimum evidence_grounding_precision floor")
    diff_cmd.add_argument("--max-evidence-drop", type=float, default=0.02, help="Maximum allowed evidence grounding drop")
    diff_cmd.add_argument("--max-not-found-f1-drop", type=float, default=0.03, help="Maximum allowed NOT_FOUND F1 drop")
    diff_cmd.add_argument("--max-far-increase", type=float, default=0.03, help="Maximum allowed false-answer-rate increase on NOT_FOUND")
    diff_cmd.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Stdout report format")
    diff_cmd.add_argument("--out", type=Path, help="Optional path to write full diff JSON")
    diff_cmd.add_argument("--markdown", type=Path, help="Optional path to write markdown summary")

    return parser


def _cmd_compare(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    if args.replicates is not None:
        if args.replicates <= 0:
            raise ValueError("--replicates must be a positive integer")
        config.setdefault("replicates", {})["count"] = args.replicates
    benchmarks = load_benchmarks(config)
    validate_preflight(config, benchmarks, require_holdout=False)

    run_compare_mode(config, benchmarks, args.out, suite_id=args.suite, resume=args.resume)


def _cmd_preflight(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    benchmarks = load_benchmarks(config)
    validate_preflight(config, benchmarks, require_holdout=False)
    print(
        json.dumps(
            {
                "ok": True,
                "schema_version": config["schema_version"],
                "experiment_id": config["experiment_id"],
                "benchmarks": sorted(benchmarks.manifests.keys()),
                "benchmark_suites": sorted(config.get("benchmark_suites", {}).keys()),
                "splits": dict(sorted(benchmarks.split_to_id.items())),
            },
            sort_keys=True,
        )
    )


def _cmd_evaluate_candidate(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    benchmarks = load_benchmarks(config)
    validate_preflight(config, benchmarks, require_holdout=False)

    payload = read_json(args.candidate_file)
    candidate = build_candidate_from_dict(
        payload.get("candidate_id", "cand_9999"),
        payload,
        parent_candidate_id=payload.get("parent_candidate_id"),
        round_index=payload.get("round_index"),
    )

    writer = ResultsWriter(args.out)
    writer.write_experiment_manifest(
        {
            "schema_version": config["schema_version"],
            "experiment_id": config["experiment_id"],
            "study_type": "single",
            "suite_id": args.suite,
        }
    )
    result = evaluate_candidate_suite(
        config,
        experiment_dir=args.out,
        candidate=candidate,
        suite_id=args.suite,
        study_type="single",
        decision="evaluated",
        reason="single_candidate_eval",
        writer=writer,
    )
    writer.append_result(result)


def _cmd_summarize(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    benchmarks = load_benchmarks(config)
    validate_preflight(config, benchmarks, require_holdout=False, experiment_dir=args.experiment)
    summarize(config, args.experiment)


def _cmd_overnight_report(args: argparse.Namespace) -> None:
    generate_overnight_report(args.manifest)


def _cmd_proposal_tables(args: argparse.Namespace) -> None:
    manifest = write_proposal_tables(args.experiment)
    print(json.dumps(manifest, sort_keys=True))


def _cmd_docs_plots(args: argparse.Namespace) -> None:
    manifest = render_docs_plot_pack(
        args.experiment,
        args.out,
        spec_path=args.spec,
        formats=args.formats,
        primary_metric=args.primary_metric,
        prefix=args.prefix,
    )
    print(json.dumps(manifest, sort_keys=True))


def _cmd_diff(args: argparse.Namespace) -> None:
    benchmarks = [b.strip() for b in args.benchmarks.split(",") if b.strip()] if args.benchmarks else None
    report = compare_runs(
        args.baseline,
        args.candidate,
        baseline_candidate_id=args.baseline_candidate,
        candidate_id=args.candidate_id,
        replicate_index=args.replicate,
        benchmarks=benchmarks,
        min_net_wins=args.min_net_wins,
        min_evidence_grounding=args.min_evidence_grounding,
        max_evidence_grounding_drop=args.max_evidence_drop,
        max_not_found_f1_drop=args.max_not_found_f1_drop,
        max_far_increase=args.max_far_increase,
    )
    if args.out is not None:
        write_json(args.out, report)
    markdown_text = format_diff_markdown(report)
    if args.markdown is not None:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown_text, encoding="utf-8")
    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(markdown_text, end="")


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    if args.command == "compare":
        _cmd_compare(args)
    elif args.command == "preflight":
        _cmd_preflight(args)
    elif args.command == "evaluate-candidate":
        _cmd_evaluate_candidate(args)
    elif args.command == "summarize":
        _cmd_summarize(args)
    elif args.command == "overnight-report":
        _cmd_overnight_report(args)
    elif args.command == "proposal-tables":
        _cmd_proposal_tables(args)
    elif args.command == "docs-plots":
        _cmd_docs_plots(args)
    elif args.command == "diff":
        _cmd_diff(args)
    else:
        parser.error("Unknown command")


if __name__ == "__main__":
    main()
