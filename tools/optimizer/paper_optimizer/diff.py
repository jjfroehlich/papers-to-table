from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class _LoadedRun:
    source_path: Path
    candidate_id: str
    cells: dict[tuple[str, str, str], dict[str, Any]]
    summaries: dict[str, dict[str, Any]]
    runtimes_seconds: dict[str, float]


def _canonical_benchmark_id(benchmark_id: str) -> str:
    text = str(benchmark_id or "").strip()
    if text.startswith("bench_"):
        text = text[len("bench_") :]
    if text.endswith("_det"):
        text = text[: -len("_det")]
    return text


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(parsed) or math.isinf(parsed):
        return None
    return parsed


def _as_int(value: Any) -> int:
    parsed = _as_float(value)
    if parsed is None:
        return 0
    return int(round(parsed))


def _cell_score(record: dict[str, Any]) -> float:
    score = _as_float(record.get("cell_score"))
    if score is not None:
        return score
    is_correct = record.get("is_correct")
    if isinstance(is_correct, bool):
        return 1.0 if is_correct else 0.0
    if isinstance(is_correct, str):
        return 1.0 if is_correct.strip().lower() == "true" else 0.0
    return 0.0


def _is_target_scored_cell(record: dict[str, Any]) -> bool:
    record_kind = str(record.get("record_kind") or "gold_cell").strip().lower()
    if record_kind != "gold_cell":
        return False
    lane = str(record.get("extraction_lane") or "content").strip().lower()
    if lane not in ("", "content"):
        return False
    was_scored = record.get("was_scored")
    if isinstance(was_scored, str):
        was_scored = was_scored.strip().lower() == "true"
    if was_scored is False:
        return False
    return bool(record.get("row_id") and record.get("column_name"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def _read_csv_rows(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _resolve_scored_cells_path(eval_summary_path: Path) -> Path | None:
    parent = eval_summary_path.parent
    jsonl_path = parent / "scored_cells.jsonl"
    if jsonl_path.exists():
        return jsonl_path
    csv_path = parent / "scored_cells.csv"
    if csv_path.exists():
        return csv_path
    return None


def _load_cells_from_eval_dir(eval_dir: Path, benchmark_id: str) -> tuple[dict[tuple[str, str, str], dict[str, Any]], dict[str, Any]]:
    summary_path = eval_dir / "run_summary.json"
    summary: dict[str, Any] = {}
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    cells_path = _resolve_scored_cells_path(summary_path)
    if cells_path is None:
        raise FileNotFoundError(f"Could not find scored_cells.jsonl or scored_cells.csv under {eval_dir}")
    records = _read_jsonl(cells_path) if cells_path.suffix == ".jsonl" else _read_csv_rows(cells_path)
    canon_bench = _canonical_benchmark_id(benchmark_id)
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for rec in records:
        if not _is_target_scored_cell(rec):
            continue
        key = (canon_bench, str(rec["row_id"]), str(rec["column_name"]))
        out[key] = rec
    return out, summary


def _select_candidate_id(rows: list[dict[str, Any]], requested: str | None, source_path: Path) -> str:
    candidate_ids = sorted({str(r.get("candidate_id") or "").strip() for r in rows if str(r.get("candidate_id") or "").strip()})
    if not candidate_ids:
        raise ValueError(f"No candidate rows found under {source_path}")
    if requested:
        if requested not in candidate_ids:
            raise ValueError(f"Candidate {requested!r} not found in {source_path}; available: {', '.join(candidate_ids)}")
        return requested
    if len(candidate_ids) == 1:
        return candidate_ids[0]
    raise ValueError(
        f"Multiple candidates found in {source_path} ({', '.join(candidate_ids)}); "
        "specify --baseline-candidate / --candidate-id explicitly."
    )


def _extract_eval_summary_path(row: dict[str, Any]) -> str:
    direct = str(row.get("eval_summary_path") or "").strip()
    if direct:
        return direct
    eval_ref = row.get("eval_output_ref")
    if isinstance(eval_ref, dict):
        summary_path = str(eval_ref.get("summary_path") or "").strip()
        if summary_path:
            return summary_path
        payload = eval_ref.get("payload")
        if isinstance(payload, dict):
            summary_paths = payload.get("run_summary_paths")
            if isinstance(summary_paths, list) and summary_paths:
                first = str(summary_paths[0] or "").strip()
                if first:
                    return first
    return ""


def _load_optimizer_experiment(exp_dir: Path, candidate_id: str | None = None, replicate_index: int = 1) -> _LoadedRun:
    rep_jsonl = exp_dir / "results" / "replicate_results.jsonl"
    rep_csv = exp_dir / "results" / "replicate_results.csv"
    if rep_jsonl.exists():
        rows = _read_jsonl(rep_jsonl)
    elif rep_csv.exists():
        rows = _read_csv_rows(rep_csv)
    else:
        raise FileNotFoundError(f"No results/replicate_results.(jsonl|csv) found under {exp_dir}")

    selected_cand = _select_candidate_id(rows, candidate_id, exp_dir)
    matching = [r for r in rows if str(r.get("candidate_id") or "").strip() == selected_cand]
    rep_filtered = [r for r in matching if _as_int(r.get("replicate_index") or 1) == replicate_index]
    if rep_filtered:
        matching = rep_filtered

    cells: dict[tuple[str, str, str], dict[str, Any]] = {}
    summaries: dict[str, dict[str, Any]] = {}
    runtimes_seconds: dict[str, float] = {}

    for row in matching:
        bench_id = str(row.get("benchmark_id") or "").strip()
        if not bench_id:
            continue
        canon_bench = _canonical_benchmark_id(bench_id)
        eval_summary_raw = _extract_eval_summary_path(row)
        if not eval_summary_raw:
            continue
        eval_summary_path = Path(eval_summary_raw)
        if not eval_summary_path.exists():
            # Fallback to relative resolution inside experiment directory when moved
            rel_candidate = exp_dir / "runs" / selected_cand / "eval"
            if rel_candidate.exists():
                found = list(rel_candidate.rglob("run_summary.json"))
                if len(found) == 1:
                    eval_summary_path = found[0]
        if not eval_summary_path.exists():
            raise FileNotFoundError(f"Missing eval_summary_path for {selected_cand}/{bench_id}: {eval_summary_path}")

        bench_cells, bench_summary = _load_cells_from_eval_dir(eval_summary_path.parent, canon_bench)
        cells.update(bench_cells)
        summaries[canon_bench] = bench_summary
        runtime_val = _as_float(row.get("runtime_seconds"))
        if runtime_val is None:
            runtime_val = _as_float(bench_summary.get("run_duration_seconds"))
        if runtime_val is not None:
            runtimes_seconds[canon_bench] = runtime_val

    return _LoadedRun(
        source_path=exp_dir,
        candidate_id=selected_cand,
        cells=cells,
        summaries=summaries,
        runtimes_seconds=runtimes_seconds,
    )


def load_run_for_diff(path: Path, candidate_id: str | None = None, replicate_index: int = 1) -> _LoadedRun:
    resolved = path.resolve()
    if (resolved / "results" / "replicate_results.jsonl").exists() or (resolved / "results" / "replicate_results.csv").exists():
        return _load_optimizer_experiment(resolved, candidate_id=candidate_id, replicate_index=replicate_index)
    if (resolved / "scored_cells.jsonl").exists() or (resolved / "scored_cells.csv").exists():
        bench_name = resolved.name
        cells, summary = _load_cells_from_eval_dir(resolved, bench_name)
        runtime_val = _as_float(summary.get("run_duration_seconds"))
        return _LoadedRun(
            source_path=resolved,
            candidate_id=candidate_id or resolved.name,
            cells=cells,
            summaries={_canonical_benchmark_id(bench_name): summary},
            runtimes_seconds={_canonical_benchmark_id(bench_name): runtime_val} if runtime_val is not None else {},
        )
    per_run = resolved / "per-run"
    if per_run.is_dir():
        run_dirs = sorted(p for p in per_run.iterdir() if p.is_dir())
        if len(run_dirs) == 1:
            return load_run_for_diff(run_dirs[0], candidate_id=candidate_id, replicate_index=replicate_index)
        raise ValueError(f"Expected 1 run directory under {per_run}, found {len(run_dirs)}; pass a specific per-run directory.")
    raise FileNotFoundError(
        f"Path {resolved} is neither an optimizer experiment directory (with results/replicate_results.*) "
        "nor an eval output directory (with scored_cells.jsonl / per-run/)."
    )


def exact_two_sided_sign_test_p(wins: int, losses: int) -> float:
    n = wins + losses
    if n <= 0:
        return 1.0
    k = min(wins, losses)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2.0**n)
    return min(1.0, 2.0 * tail)


def _aggregate_summary_metrics(
    summaries: dict[str, dict[str, Any]],
    runtimes: dict[str, float],
    matched_benchmarks: list[str],
) -> dict[str, Any]:
    ev_weighted_num = 0.0
    ev_weighted_den = 0.0
    sel_num = 0.0
    sel_den = 0.0
    nf_tp = 0
    nf_fp = 0
    nf_fn = 0
    nf_total = 0
    nf_false_answers = 0
    join_failures = 0
    missing_proposals = 0
    total_runtime = 0.0
    has_runtime = False

    # Also support direct mean fallback if cell counts aren't present in synthetic summaries
    ev_vals: list[float] = []
    sel_vals: list[float] = []
    nf_f1_vals: list[float] = []
    far_vals: list[float] = []

    for bench in matched_benchmarks:
        raw_s = summaries.get(bench) or {}
        s = raw_s.get("metrics") if isinstance(raw_s.get("metrics"), dict) else raw_s
        scored_n = _as_float(s.get("scored_cell_count")) or 1.0

        ev = _as_float(s.get("evidence_grounding_precision"))
        if ev is None:
            ev = _as_float(s.get("anchor_valid_rate"))
        if ev is not None:
            ev_weighted_num += ev * scored_n
            ev_weighted_den += scored_n
            ev_vals.append(ev)

        sel = _as_float(s.get("selective_precision"))
        if sel is not None:
            sel_num += sel * scored_n
            sel_den += scored_n
            sel_vals.append(sel)

        nf_f1 = _as_float(s.get("not_found_f1"))
        if nf_f1 is not None:
            nf_f1_vals.append(nf_f1)

        far = _as_float(s.get("false_answer_rate_on_not_found"))
        if far is not None:
            far_vals.append(far)

        nf_n = _as_int(s.get("not_found_cell_count"))
        if nf_n > 0:
            nf_total += nf_n
            if far is not None:
                nf_false_answers += int(round(far * nf_n))

        join_failures += _as_int(s.get("join_failure_count"))
        missing_proposals += _as_int(s.get("missing_proposal_count"))

        rt = runtimes.get(bench)
        if rt is not None:
            total_runtime += rt
            has_runtime = True

    def _mean(values: list[float]) -> float | None:
        return (sum(values) / len(values)) if values else None

    return {
        "evidence_grounding_precision": (ev_weighted_num / ev_weighted_den) if ev_weighted_den > 0 else _mean(ev_vals),
        "selective_precision": (sel_num / sel_den) if sel_den > 0 else _mean(sel_vals),
        "not_found_f1": _mean(nf_f1_vals),
        "false_answer_rate_on_not_found": (nf_false_answers / nf_total) if nf_total > 0 else _mean(far_vals),
        "join_failure_count": join_failures,
        "missing_proposal_count": missing_proposals,
        "runtime_seconds": total_runtime if has_runtime else None,
    }


def _delta(cand: float | None, base: float | None) -> float | None:
    if cand is None or base is None:
        return None
    return cand - base


def compare_runs(
    baseline_path: Path,
    candidate_path: Path,
    *,
    baseline_candidate_id: str | None = None,
    candidate_id: str | None = None,
    replicate_index: int = 1,
    benchmarks: list[str] | None = None,
    min_net_wins: int = 1,
    min_evidence_grounding: float = 0.85,
    max_evidence_grounding_drop: float = 0.02,
    max_not_found_f1_drop: float = 0.03,
    max_far_increase: float = 0.03,
) -> dict[str, Any]:
    base = load_run_for_diff(baseline_path, candidate_id=baseline_candidate_id, replicate_index=replicate_index)
    cand = load_run_for_diff(candidate_path, candidate_id=candidate_id, replicate_index=replicate_index)

    allowed_benchmarks = {_canonical_benchmark_id(b) for b in benchmarks} if benchmarks else None

    shared_keys = sorted(set(base.cells.keys()) & set(cand.cells.keys()))
    if allowed_benchmarks is not None:
        shared_keys = [k for k in shared_keys if k[0] in allowed_benchmarks]

    if not shared_keys:
        raise ValueError(
            "No overlapping scored target cells between baseline and candidate "
            f"(baseline benchmarks: {sorted({k[0] for k in base.cells})}; "
            f"candidate benchmarks: {sorted({k[0] for k in cand.cells})})."
        )

    matched_benchmarks = sorted({k[0] for k in shared_keys})
    base_scores: list[float] = []
    cand_scores: list[float] = []
    wins = 0
    losses = 0
    ties = 0
    flipped_cells: list[dict[str, Any]] = []
    per_bench_stats: dict[str, dict[str, Any]] = {
        b: {"paired_cells": 0, "base_sum": 0.0, "cand_sum": 0.0, "wins": 0, "losses": 0, "ties": 0}
        for b in matched_benchmarks
    }

    for bench, row_id, col_name in shared_keys:
        b_rec = base.cells[(bench, row_id, col_name)]
        c_rec = cand.cells[(bench, row_id, col_name)]
        b_s = _cell_score(b_rec)
        c_s = _cell_score(c_rec)
        base_scores.append(b_s)
        cand_scores.append(c_s)

        pb = per_bench_stats[bench]
        pb["paired_cells"] += 1
        pb["base_sum"] += b_s
        pb["cand_sum"] += c_s

        if c_s > b_s + 1e-9:
            wins += 1
            pb["wins"] += 1
            outcome = "win"
        elif c_s < b_s - 1e-9:
            losses += 1
            pb["losses"] += 1
            outcome = "loss"
        else:
            ties += 1
            pb["ties"] += 1
            outcome = "tie"

        if outcome != "tie":
            flipped_cells.append(
                {
                    "outcome": outcome,
                    "benchmark": bench,
                    "row_id": row_id,
                    "column_name": col_name,
                    "gold_value": b_rec.get("gold_value"),
                    "baseline_value": b_rec.get("proposed_value"),
                    "candidate_value": c_rec.get("proposed_value"),
                    "baseline_score": round(b_s, 4),
                    "candidate_score": round(c_s, 4),
                    "baseline_status": b_rec.get("selected_proposal_status"),
                    "candidate_status": c_rec.get("selected_proposal_status"),
                }
            )

    paired_count = len(shared_keys)
    base_mean = sum(base_scores) / paired_count
    cand_mean = sum(cand_scores) / paired_count
    score_delta = cand_mean - base_mean
    net_wins = wins - losses
    p_value = exact_two_sided_sign_test_p(wins, losses)

    base_guard = _aggregate_summary_metrics(base.summaries, base.runtimes_seconds, matched_benchmarks)
    cand_guard = _aggregate_summary_metrics(cand.summaries, cand.runtimes_seconds, matched_benchmarks)

    guardrail_violations: list[str] = []
    if cand_guard["join_failure_count"] > base_guard["join_failure_count"]:
        guardrail_violations.append(
            f"join_failure_count increased ({base_guard['join_failure_count']} -> {cand_guard['join_failure_count']})"
        )
    if cand_guard["missing_proposal_count"] > base_guard["missing_proposal_count"] + 1:
        guardrail_violations.append(
            f"missing_proposal_count increased ({base_guard['missing_proposal_count']} -> {cand_guard['missing_proposal_count']})"
        )

    cand_ev = cand_guard["evidence_grounding_precision"]
    base_ev = base_guard["evidence_grounding_precision"]
    if cand_ev is not None:
        if cand_ev < min_evidence_grounding:
            guardrail_violations.append(
                f"evidence_grounding_precision {cand_ev:.4f} below floor {min_evidence_grounding:.4f}"
            )
        if base_ev is not None and (base_ev - cand_ev) > max_evidence_grounding_drop:
            guardrail_violations.append(
                f"evidence_grounding_precision dropped by {base_ev - cand_ev:.4f} (> {max_evidence_grounding_drop:.4f})"
            )

    cand_nf = cand_guard["not_found_f1"]
    base_nf = base_guard["not_found_f1"]
    if cand_nf is not None and base_nf is not None and (base_nf - cand_nf) > max_not_found_f1_drop:
        guardrail_violations.append(
            f"not_found_f1 dropped by {base_nf - cand_nf:.4f} (> {max_not_found_f1_drop:.4f})"
        )

    cand_far = cand_guard["false_answer_rate_on_not_found"]
    base_far = base_guard["false_answer_rate_on_not_found"]
    if cand_far is not None and base_far is not None and (cand_far - base_far) > max_far_increase:
        guardrail_violations.append(
            f"false_answer_rate_on_not_found rose by {cand_far - base_far:.4f} (> {max_far_increase:.4f})"
        )

    if guardrail_violations:
        decision = "reject"
        decision_reason = "guardrail_violation"
    elif net_wins >= min_net_wins and score_delta > 0.0:
        decision = "keep"
        decision_reason = f"net_wins={net_wins} (>= {min_net_wins}) with clean guardrails"
    elif net_wins < 0 or score_delta < -1e-9:
        decision = "reject"
        decision_reason = f"net_wins={net_wins} (score_delta={score_delta:+.4f})"
    else:
        decision = "tie"
        decision_reason = f"net_wins={net_wins} below min_net_wins={min_net_wins}"

    per_benchmark_out = []
    for b in matched_benchmarks:
        pb = per_bench_stats[b]
        n = pb["paired_cells"]
        b_m = pb["base_sum"] / n
        c_m = pb["cand_sum"] / n
        per_benchmark_out.append(
            {
                "benchmark": b,
                "paired_cells": n,
                "baseline_mean": round(b_m, 4),
                "candidate_mean": round(c_m, 4),
                "score_delta": round(c_m - b_m, 4),
                "wins": pb["wins"],
                "losses": pb["losses"],
                "ties": pb["ties"],
                "net_wins": pb["wins"] - pb["losses"],
            }
        )

    runtime_delta = _delta(cand_guard["runtime_seconds"], base_guard["runtime_seconds"])
    runtime_pct = None
    if runtime_delta is not None and base_guard["runtime_seconds"] and base_guard["runtime_seconds"] > 0:
        runtime_pct = (runtime_delta / base_guard["runtime_seconds"]) * 100.0

    return {
        "baseline": {"path": str(base.source_path), "candidate_id": base.candidate_id},
        "candidate": {"path": str(cand.source_path), "candidate_id": cand.candidate_id},
        "decision": decision,
        "decision_reason": decision_reason,
        "guardrail_violations": guardrail_violations,
        "paired_cell_count": paired_count,
        "matched_benchmarks": matched_benchmarks,
        "baseline_score_mean": round(base_mean, 4),
        "candidate_score_mean": round(cand_mean, 4),
        "score_delta": round(score_delta, 4),
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "net_wins": net_wins,
        "sign_test_p_value": round(p_value, 6),
        "guardrails": {
            "baseline": base_guard,
            "candidate": cand_guard,
            "deltas": {
                "evidence_grounding_precision": _delta(cand_ev, base_ev),
                "selective_precision": _delta(cand_guard["selective_precision"], base_guard["selective_precision"]),
                "not_found_f1": _delta(cand_nf, base_nf),
                "false_answer_rate_on_not_found": _delta(cand_far, base_far),
                "runtime_seconds": runtime_delta,
                "runtime_pct_change": round(runtime_pct, 2) if runtime_pct is not None else None,
            },
        },
        "per_benchmark": per_benchmark_out,
        "flipped_cells": flipped_cells,
    }


def format_diff_markdown(report: dict[str, Any], *, max_flips: int = 25) -> str:
    lines: list[str] = []
    lines.append(f"## Paired Diff: `{report['decision'].upper()}` ({report['decision_reason']})")
    lines.append("")
    lines.append(
        f"- **Score:** `{report['baseline_score_mean']:.4f}` -> `{report['candidate_score_mean']:.4f}` "
        f"(`{report['score_delta']:+.4f}` across `{report['paired_cell_count']}` paired cells)"
    )
    lines.append(
        f"- **Paired flips:** `+{report['wins']}` wins, `-{report['losses']}` losses, "
        f"`{report['ties']}` ties (net `{report['net_wins']:+d}`, exact sign-test `p={report['sign_test_p_value']:.4f}`)"
    )

    bg = report["guardrails"]["baseline"]
    cg = report["guardrails"]["candidate"]
    dg = report["guardrails"]["deltas"]
    if cg.get("evidence_grounding_precision") is not None:
        base_str = f"{bg['evidence_grounding_precision']:.4f}" if bg.get("evidence_grounding_precision") is not None else "n/a"
        lines.append(f"- **Evidence grounding:** `{base_str}` -> `{cg['evidence_grounding_precision']:.4f}`")
    if cg.get("not_found_f1") is not None:
        base_str = f"{bg['not_found_f1']:.4f}" if bg.get("not_found_f1") is not None else "n/a"
        lines.append(f"- **NOT_FOUND F1:** `{base_str}` -> `{cg['not_found_f1']:.4f}`")
    if cg.get("runtime_seconds") is not None and bg.get("runtime_seconds") is not None:
        pct = dg.get("runtime_pct_change")
        pct_str = f" ({pct:+.1f}%)" if pct is not None else ""
        lines.append(f"- **Runtime:** `{bg['runtime_seconds']:.1f}s` -> `{cg['runtime_seconds']:.1f}s`{pct_str}")

    if report["guardrail_violations"]:
        lines.append("- **Guardrail violations:** " + "; ".join(report["guardrail_violations"]))

    lines.append("")
    lines.append("| Benchmark | Cells | Baseline | Candidate | Delta | Wins | Losses | Net |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for row in report["per_benchmark"]:
        lines.append(
            f"| `{row['benchmark']}` | {row['paired_cells']} | {row['baseline_mean']:.4f} | "
            f"{row['candidate_mean']:.4f} | {row['score_delta']:+.4f} | {row['wins']} | "
            f"{row['losses']} | {row['net_wins']:+d} |"
        )

    flips = report["flipped_cells"]
    if flips:
        lines.append("")
        shown = flips[:max_flips]
        lines.append(f"### Flipped Cells ({len(flips)} total{f', showing first {len(shown)}' if len(flips) > len(shown) else ''})")
        lines.append("")
        lines.append("| Outcome | Benchmark | Row | Column | Gold | Baseline | Candidate |")
        lines.append("|---|---|---|---|---|---|---|")
        for f in shown:
            lines.append(
                f"| {f['outcome']} | `{f['benchmark']}` | `{f['row_id']}` | {f['column_name']} | "
                f"{f['gold_value']} | {f['baseline_value']} | {f['candidate_value']} |"
            )

    return "\n".join(lines) + "\n"
