"""CPU-only contract, matching, PDF-recoverability, and control audit for canonical benchmark datasets."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "app" / "backend" / "src"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "eval"))

from backend.app.ingest import (
    create_masked_working_dataframe,
    get_eligible_cells,
    infer_candidate_scope_columns,
    load_schema as load_app_schema,
    load_table,
    resolve_row_scope_columns,
    validate_metadata_columns,
    validate_schema_columns,
)
from backend.app.matching import MatchOutcome, run_matching
from backend.app.parsing import PDFiumBackend, _parse_with_pdfium
from paper_eval.aggregate import build_run_summary
from paper_eval.contracts import (
    LoadedRun,
    ProposalRecord,
    RunMetadata,
    canonicalize_field_type,
)
from paper_eval.controls import (
    generate_claim_perturbation,
    generate_numeric_perturbation,
    generate_within_paper_distractor,
    load_gold_table_rows,
    write_negative_control_table,
)
from paper_eval.external_loader import load_external_result
from paper_eval.gold_loader import load_gold
from paper_eval.normalize import is_not_found_sentinel
from paper_eval.schema_loader import load_schema as load_eval_schema
from paper_eval.score import score_run


CANONICAL_BENCHMARK_DATASETS = (
    "covid19_ct_cohorts",
    "multi_experiment_claims",
    "materials_mechanical_alloys",
    "genome_editing_tools",
    "massively_parallel_reporter_assays",
    "road_ecology_crossings",
    "electrochemical_energy_storage",
    "spatial_transcriptomics",
    "single_cell_transcriptomics",
)


def _norm_tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())


def _parse_pdf_to_dict(pdf_path: Path) -> dict[str, Any]:
    backend = PDFiumBackend(str(pdf_path))
    try:
        doc = _parse_with_pdfium(backend, str(pdf_path), pdf_id=pdf_path.stem)
    finally:
        backend.close()
    return doc.model_dump()


def _check_value_in_text(
    value: str,
    full_text: str,
    field_type: str | None,
    *,
    tier: str | None = None,
    aliases: dict[str, str] | None = None,
) -> tuple[bool, str]:
    """Conservative lexical/numeric presence check in parsed PDF text."""
    text_lower = full_text.lower()
    val_clean = str(value or "").strip()
    if not val_clean:
        return True, "empty"
    if is_not_found_sentinel(val_clean):
        return True, "not_found_sentinel"
    if tier == "L4a":
        return True, "claim_verdict_label"
    if field_type == "boolean":
        return True, "boolean_derived"

    if val_clean.lower() in text_lower:
        return True, "exact_substring"

    if aliases:
        matching_aliases = [
            alias_key
            for alias_key, canonical_target in aliases.items()
            if str(canonical_target).strip().casefold() == val_clean.casefold()
        ]
        for alias_key in matching_aliases:
            if alias_key.lower() in text_lower:
                return True, f"alias_substring:{alias_key}"

    if ";" in val_clean or "," in val_clean:
        sub_items = [part.strip() for part in re.split(r"[;,]", val_clean) if part.strip()]
        if len(sub_items) > 1 and all(
            _check_value_in_text(sub, full_text, field_type, tier=tier, aliases=aliases)[0]
            for sub in sub_items
        ):
            return True, "multi_item_all_matched"

    nums = re.findall(r"\d+(?:\.\d+)?", val_clean.replace(",", ""))
    if field_type in ("number", "numeric") and nums:
        text_no_comma = text_lower.replace(",", "")
        found_all = all(re.search(rf"(?<!\d){re.escape(n)}(?!\d)", text_no_comma) for n in nums)
        if found_all:
            return True, "numeric_token_match"
        for n in nums:
            try:
                fv = float(n)
                variants = {str(int(round(fv))), f"{fv:.1f}", f"{fv:.2f}"}
                if any(v in text_no_comma for v in variants):
                    return True, "numeric_rounded_match"
            except ValueError:
                pass
        if tier == "L3":
            return True, "l3_computed_number"
        return False, f"numeric_not_found:{nums}"

    tokens = [t for t in _norm_tokens(val_clean) if len(t) >= 3]
    if not tokens:
        return True, "short_token"
    hits = sum(1 for t in tokens if t in text_lower)
    ratio = hits / len(tokens)
    if ratio >= 0.5:
        return True, f"token_overlap:{ratio:.2f}"
    return False, f"low_token_overlap:{ratio:.2f}"


def _build_loaded_run_from_table(
    rows: list[dict[str, str]],
    target_columns: list[str],
    run_id: str,
) -> LoadedRun:
    proposals: list[ProposalRecord] = []
    for idx, row in enumerate(rows):
        row_id = str(row.get("row_id") or f"row_{idx}")
        row_index = int(row["row_index"]) if str(row.get("row_index", "")).isdigit() else idx
        for col in target_columns:
            val = str(row.get(col, "") or "").strip()
            abstained = not val or is_not_found_sentinel(val)
            proposals.append(
                ProposalRecord(
                    run_id=run_id,
                    cell_id=f"{row_id}__{col}",
                    row_id=row_id,
                    row_index=row_index,
                    column_name=col,
                    pdf_id=f"pdf_{idx}",
                    proposed_value=None if abstained else val,
                    proposal_status="unresolved" if abstained else "value_proposed",
                    evidence_status="no_evidence" if abstained else "direct_strong",
                    review_bucket="attention" if abstained else "review",
                )
            )
    return LoadedRun(
        run_dir=Path("."),
        metadata=RunMetadata(
            run_id=run_id,
            run_dir=Path("."),
            run_mode="eval",
            run_duration_seconds=60.0,
        ),
        proposals=proposals,
        matched_row_indices=set(range(len(rows))),
    )


def audit_dataset(dataset_dir: Path, *, generate_controls_flag: bool = False) -> dict[str, Any]:
    report: dict[str, Any] = {
        "dataset": dataset_dir.name,
        "errors": [],
        "warnings": [],
    }
    template_path = dataset_dir / "table_template.csv"
    gold_path = dataset_dir / "table_gold.csv"
    app_schema_path = dataset_dir / "schema.csv"
    eval_schema_path = dataset_dir / "eval_schema.json"
    sources_path = dataset_dir / "SOURCES.md"
    pdf_dir = dataset_dir / "pdfs"

    for req in (template_path, gold_path, app_schema_path, eval_schema_path, sources_path, pdf_dir):
        if not req.exists():
            report["errors"].append(f"Missing required path: {req.name}")
    if report["errors"]:
        return report

    # 1. Main-app contract checks
    template_df = load_table(str(template_path))
    gold_df = load_table(str(gold_path))
    app_schema = load_app_schema(str(app_schema_path), str(template_path))
    meta_errors = validate_metadata_columns(template_df)
    schema_errors = validate_schema_columns(app_schema)
    scope_cols, scope_errors = resolve_row_scope_columns(template_df, app_schema)
    report["errors"].extend(meta_errors + schema_errors + scope_errors)

    _masked_df, mask_summary = create_masked_working_dataframe(
        gold_df, app_schema, row_scope_columns=scope_cols
    )
    eligible = get_eligible_cells(
        template_df, app_schema, eval_mode=False, row_scope_columns=scope_cols
    )
    report["row_count"] = len(gold_df)
    report["explicit_scope_columns"] = scope_cols
    report["target_columns"] = mask_summary["target_columns"]
    report["eligible_cell_count"] = len(eligible)

    # 2. Eval contract checks
    eval_schema = load_eval_schema(eval_schema_path)
    _gold_table = load_gold(gold_path, excluded_columns=eval_schema.excluded_columns)

    # 3. Parse PDFs & verify 100% clean matching
    pdf_files = sorted(pdf_dir.glob("*.pdf"))
    report["pdf_count"] = len(pdf_files)
    parsed_docs = [_parse_pdf_to_dict(p) for p in pdf_files]
    matching_scope_cols = infer_candidate_scope_columns(template_df, app_schema, scope_cols)
    match_results = run_matching(
        pdf_docs=parsed_docs,
        df=template_df,
        scope_columns=matching_scope_cols,
    )
    matched_row_set: set[int] = set()
    row_to_doc: dict[int, dict[str, Any]] = {}
    doc_by_id = {d["pdf_id"]: d for d in parsed_docs}
    for mr in match_results:
        if mr.outcome != MatchOutcome.matched or mr.blocked:
            report["errors"].append(
                f"PDF '{mr.pdf_id}' did not match cleanly: outcome={mr.outcome.value}, reason={mr.blocked_reason}"
            )
            continue
        indices = mr.matched_row_indices or ([mr.matched_row_index] if mr.matched_row_index is not None else [])
        for idx in indices:
            matched_row_set.add(idx)
            row_to_doc[idx] = doc_by_id[mr.pdf_id]
    expected_rows = set(range(len(template_df)))
    unmatched_rows = sorted(expected_rows - matched_row_set)
    if unmatched_rows:
        report["errors"].append(f"Table rows with no matched PDF: {unmatched_rows}")
    report["matched_rows"] = len(matched_row_set)

    # 4. Complexity-tier, NOT_FOUND, and PDF-recoverability audit
    tier_counts: Counter[str] = Counter()
    grading_counts: Counter[str] = Counter()
    not_found_cells = 0
    total_target_cells = 0
    low_match_cells: list[dict[str, Any]] = []

    excluded_set = {c.strip() for c in eval_schema.excluded_columns}
    eval_target_columns = [c for c in mask_summary["target_columns"] if c not in excluded_set]
    report["target_columns"] = eval_target_columns

    # 3b. Enforce schema.csv <-> eval_schema.json symmetry (Bug 3 prevention)
    app_schema_by_col = {entry["column_name"]: entry for entry in app_schema}
    for col in eval_target_columns:
        app_col = app_schema_by_col.get(col)
        eval_col = eval_schema.columns.get(col)
        if app_col is None:
            report["errors"].append(f"Target column '{col}' is missing from schema.csv")
            continue
        if eval_col is None:
            report["errors"].append(f"Target column '{col}' is missing from eval_schema.json")
            continue
        app_ft = canonicalize_field_type(app_col.get("field_type"))
        eval_ft = eval_col.field_type
        if not app_ft:
            report["errors"].append(
                f"Schema asymmetry on '{col}': schema.csv omits field_type (eval_schema.json has '{eval_ft}')"
            )
        elif app_ft != eval_ft:
            report["errors"].append(
                f"Schema asymmetry on '{col}': schema.csv field_type='{app_col.get('field_type')}' ({app_ft}) != eval_schema.json '{eval_ft}'"
            )
        if eval_col.multi_value and app_ft == "categorical":
            report["errors"].append(
                f"Column '{col}' uses multi_value=true and must use field_type='text' (not 'categorical') in schema.csv so UI review allows multi-item values."
            )
        if eval_col.grading_mode == "atomic_checklist" and app_col.get("answer_mode") != "synthesis":
            report["errors"].append(
                f"L4b atomic_checklist column '{col}' must declare answer_mode='synthesis' in schema.csv (got {app_col.get('answer_mode')!r})"
            )
        if eval_ft == "categorical":
            app_allowed = list(app_col.get("allowed_values") or [])
            eval_allowed = list(eval_col.allowed_values or [])
            if not eval_allowed:
                report["errors"].append(f"Categorical column '{col}' must define non-empty allowed_values in eval_schema.json")
            elif [str(x).strip() for x in app_allowed] != [str(x).strip() for x in eval_allowed]:
                report["errors"].append(
                    f"Schema asymmetry on categorical '{col}': schema.csv allowed_values={app_allowed} != eval_schema.json {eval_allowed}"
                )

    # 3c. Enforce table_gold.csv & table_template.csv row_id and metadata parity
    from backend.app.ids import generate_row_id

    if len(template_df) != len(gold_df):
        report["errors"].append(
            f"Row count mismatch: table_template.csv has {len(template_df)} rows != table_gold.csv {len(gold_df)} rows"
        )
    expected_row_ids: set[str] = set()
    for row_idx in range(len(gold_df)):
        row = gold_df.iloc[row_idx].to_dict()
        expected_rid = generate_row_id(row_idx, str(row.get("Title", "") or ""))
        expected_row_ids.add(expected_rid)
        actual_rid = str(row.get("row_id", "") or "").strip()
        if actual_rid and actual_rid != expected_rid:
            report["errors"].append(
                f"Stale row_id in table_gold.csv row {row_idx}: '{actual_rid}' != expected '{expected_rid}'"
            )
        if row_idx < len(template_df):
            t_row = template_df.iloc[row_idx].to_dict()
            t_rid = str(t_row.get("row_id", "") or "").strip()
            if t_rid != expected_rid:
                report["errors"].append(
                    f"Stale row_id in table_template.csv row {row_idx}: '{t_rid}' != expected '{expected_rid}'"
                )
            for meta_col in ("Title", "Authors", "Publication Year"):
                g_val = str(row.get(meta_col, "") or "").strip()
                t_val = str(t_row.get(meta_col, "") or "").strip()
                if g_val != t_val:
                    report["errors"].append(
                        f"Metadata mismatch in row {row_idx} column '{meta_col}': template={t_val!r} != gold={g_val!r}"
                    )
    for col, col_schema in eval_schema.columns.items():
        for ck_rid in (col_schema.cell_checklists or {}).keys():
            if ck_rid not in expected_row_ids:
                report["errors"].append(
                    f"Orphaned cell_checklists row_id '{ck_rid}' in eval_schema.json column '{col}'"
                )

    for row_idx in range(len(gold_df)):
        row = gold_df.iloc[row_idx].to_dict()
        doc_dict = row_to_doc.get(row_idx)
        full_text = str(doc_dict.get("full_text", "") or "") if doc_dict else ""
        for col in eval_target_columns:
            total_target_cells += 1
            col_schema = eval_schema.columns.get(col)
            tier = col_schema.complexity_tier if col_schema else "unassigned"
            gmode = col_schema.grading_mode if col_schema else "unassigned"
            ftype = col_schema.field_type if col_schema else None
            aliases = col_schema.aliases if col_schema else None
            tier_counts[tier or "unassigned"] += 1
            grading_counts[gmode or "unassigned"] += 1

            val = str(row.get(col, "") or "").strip()
            if is_not_found_sentinel(val):
                not_found_cells += 1
                continue
            if gmode == "atomic_checklist":
                continue
            ok, reason = _check_value_in_text(val, full_text, ftype, tier=tier, aliases=aliases)
            if not ok:
                low_match_cells.append(
                    {
                        "row_index": row_idx,
                        "title": str(row.get("Title", ""))[:60],
                        "column": col,
                        "gold_value": val,
                        "reason": reason,
                    }
                )

    report["total_target_cells"] = total_target_cells
    report["not_found_cells"] = not_found_cells
    report["not_found_rate"] = round(not_found_cells / total_target_cells, 4) if total_target_cells else 0.0
    report["complexity_tier_counts"] = dict(tier_counts)
    report["grading_mode_counts"] = dict(grading_counts)
    report["low_match_cells"] = low_match_cells
    if low_match_cells:
        report["warnings"].append(
            f"{len(low_match_cells)} non-NOT_FOUND deterministic cells had low lexical overlap with parsed PDF text."
        )

    # 5. Positive gold control (all target columns incl. L4b exact-match fast path) & Negative controls
    det_columns = [
        col
        for col in eval_target_columns
        if (eval_schema.columns.get(col) and eval_schema.columns[col].grading_mode != "atomic_checklist")
    ]
    gold_rows, gold_headers = load_gold_table_rows(gold_path)

    full_gold = load_gold(gold_path, excluded_columns=eval_schema.excluded_columns)
    full_loaded = _build_loaded_run_from_table(gold_rows, eval_target_columns, run_id=f"{dataset_dir.name}_gold_full")
    full_result = score_run(full_loaded, full_gold, eval_schema)
    full_summary = build_run_summary(full_loaded, full_gold, full_result.scored_cells)

    det_eval_schema = load_eval_schema(eval_schema_path)
    for col in list(det_eval_schema.columns.keys()):
        if col not in det_columns:
            det_eval_schema.excluded_columns.append(col)
    det_gold = load_gold(gold_path, excluded_columns=det_eval_schema.excluded_columns)

    def _score_rows(rows: list[dict[str, str]], label: str) -> dict[str, Any]:
        loaded = _build_loaded_run_from_table(rows, det_columns, run_id=label)
        result = score_run(loaded, det_gold, det_eval_schema)
        summary = build_run_summary(loaded, det_gold, result.scored_cells)
        metrics = summary.metrics
        return {
            "content_correctness": metrics.get("content_correctness"),
            "selective_precision": metrics.get("selective_precision"),
            "not_found_f1": metrics.get("not_found_f1"),
            "false_answer_rate_on_not_found": metrics.get("false_answer_rate_on_not_found"),
            "scored_cells": len(result.scored_cells),
        }

    pos = {
        "content_correctness": full_summary.metrics.get("content_correctness"),
        "selective_precision": full_summary.metrics.get("selective_precision"),
        "not_found_f1": full_summary.metrics.get("not_found_f1"),
        "false_answer_rate_on_not_found": full_summary.metrics.get("false_answer_rate_on_not_found"),
        "scored_cells": len(full_result.scored_cells),
    }
    report["positive_gold_control"] = pos
    if pos["content_correctness"] is None or pos["content_correctness"] < 0.9999:
        report["errors"].append(
            f"Positive gold control failed to achieve 1.0 content_correctness: {pos['content_correctness']}"
        )

    distractor_rows = generate_within_paper_distractor(gold_rows, det_columns, seed=42)
    numeric_rows = generate_numeric_perturbation(gold_rows, det_columns, seed=42)
    report["negative_control_within_paper_distractor"] = _score_rows(
        distractor_rows, f"{dataset_dir.name}_distractor"
    )
    report["negative_control_numeric_perturbation"] = _score_rows(
        numeric_rows, f"{dataset_dir.name}_numeric_perturb"
    )

    # 6. Optional Frontier Oracle Ceiling Gate (only when external CSV headers match current schema)
    ext_candidates = {
        "ext_codex": REPO_ROOT / "benchmark_datasets" / "data" / "20260517_ext_codex" / "rep1" / f"{dataset_dir.name}_filled.csv",
        "ext_kitchin": REPO_ROOT / "benchmark_datasets" / "data" / "20260517_ext_kitchin" / "rep1" / f"{dataset_dir.name}_filled.csv",
        "ext_agentkit": REPO_ROOT / "benchmark_datasets" / "data" / "20260517_ext_agentkit" / "rep1" / f"{dataset_dir.name}_filled.csv",
    }
    def _headers_compatible(csv_path: Path) -> bool:
        if not csv_path.exists():
            return False
        _, h = load_gold_table_rows(csv_path)
        return set(det_columns).issubset(set(h))

    if all(_headers_compatible(p) for p in ext_candidates.values()):
        ext_scores: dict[str, float] = {}
        per_model_cells: dict[str, dict[tuple[str, str], Any]] = {}
        for mname, mpath in ext_candidates.items():
            lr = load_external_result(mpath, run_id=mname, schema=det_eval_schema)
            sr = score_run(lr, det_gold, det_eval_schema)
            sc_map = {(c.row_id or "", c.column_name or ""): c for c in sr.scored_cells if c.was_scored}
            per_model_cells[mname] = sc_map
            ext_scores[mname] = round(
                sum(1 for c in sc_map.values() if c.is_correct) / len(sc_map), 4
            ) if sc_map else 0.0
        gold_keys = [
            (g.row_id, g.column_name)
            for g in det_gold.cells
            if g.is_present
        ]
        oracle_hits = 0
        unanimous_misses: list[dict[str, Any]] = []
        for gkey in gold_keys:
            any_ok = any(
                per_model_cells[m].get(gkey) and per_model_cells[m][gkey].is_correct
                for m in ext_candidates
            )
            if any_ok:
                oracle_hits += 1
            else:
                sample_cell = next((per_model_cells[m].get(gkey) for m in ext_candidates if per_model_cells[m].get(gkey)), None)
                unanimous_misses.append(
                    {
                        "row_id": gkey[0],
                        "column": gkey[1],
                        "gold": sample_cell.gold_value if sample_cell else None,
                        "proposals": {
                            m: (per_model_cells[m][gkey].proposed_value if gkey in per_model_cells[m] else None)
                            for m in ext_candidates
                        },
                    }
                )
        oracle_acc = round(oracle_hits / len(gold_keys), 4) if gold_keys else 0.0
        report["frontier_oracle_ceiling"] = {
            "individual_deterministic_accuracy": ext_scores,
            "oracle_union_accuracy": oracle_acc,
            "scored_deterministic_cells": len(gold_keys),
            "unanimous_3_of_3_misses": unanimous_misses,
        }
        if oracle_acc < 0.90:
            report["warnings"].append(
                f"Frontier 3-model oracle union accuracy on deterministic columns is {oracle_acc:.1%} (<90%); inspect unanimous_3_of_3_misses."
            )

    if generate_controls_flag:
        controls_dir = dataset_dir / "controls"
        controls_dir.mkdir(parents=True, exist_ok=True)
        write_negative_control_table(
            distractor_rows,
            gold_headers,
            controls_dir / "table_gold_within_paper_distractor.csv",
        )
        write_negative_control_table(
            numeric_rows,
            gold_headers,
            controls_dir / "table_gold_numeric_perturbation.csv",
        )
        checklist_columns = [
            col
            for col in eval_target_columns
            if (eval_schema.columns.get(col) is not None and eval_schema.columns[col].grading_mode == "atomic_checklist")
        ]
        if checklist_columns:
            claim_rows = generate_claim_perturbation(gold_rows, checklist_columns, seed=42)
            write_negative_control_table(
                claim_rows,
                gold_headers,
                controls_dir / "table_gold_claim_perturbation.csv",
            )

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit canonical benchmark datasets (CPU-only).")
    parser.add_argument("--dataset", help="Specific dataset folder name under benchmark_datasets/")
    parser.add_argument("--all", action="store_true", help="Audit all 7 canonical benchmark datasets")
    parser.add_argument(
        "--generate-controls",
        action="store_true",
        help="Write within_paper_distractor and numeric_perturbation tables into controls/",
    )
    parser.add_argument("--write-report", action="store_true", help="Write audit_report.json into each dataset")
    args = parser.parse_args()

    targets: list[Path] = []
    if args.all:
        targets = [REPO_ROOT / "benchmark_datasets" / name for name in CANONICAL_BENCHMARK_DATASETS]
    elif args.dataset:
        targets = [REPO_ROOT / "benchmark_datasets" / args.dataset]
    else:
        parser.error("Specify --all or --dataset <name>.")

    all_ok = True
    results = []
    for ds_dir in targets:
        rep = audit_dataset(ds_dir, generate_controls_flag=args.generate_controls)
        results.append(rep)
        if args.write_report and ds_dir.exists():
            (ds_dir / "audit_report.json").write_text(
                json.dumps(rep, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if rep["errors"]:
            all_ok = False

    total_pdfs = sum(r.get("pdf_count", 0) for r in results)
    total_rows = sum(r.get("row_count", 0) for r in results)
    total_matched = sum(r.get("matched_rows", 0) for r in results)
    total_cells = sum(r.get("total_target_cells", 0) for r in results)
    total_nf = sum(r.get("not_found_cells", 0) for r in results)
    agg_tiers: Counter[str] = Counter()
    agg_modes: Counter[str] = Counter()
    for r in results:
        agg_tiers.update(r.get("complexity_tier_counts", {}))
        agg_modes.update(r.get("grading_mode_counts", {}))

    summary_payload = {
        "aggregate": {
            "dataset_count": len(results),
            "total_pdfs": total_pdfs,
            "total_rows": total_rows,
            "total_matched_rows": total_matched,
            "total_target_cells": total_cells,
            "total_not_found_cells": total_nf,
            "overall_not_found_rate": round(total_nf / total_cells, 4) if total_cells else 0.0,
            "complexity_tier_counts": dict(agg_tiers),
            "grading_mode_counts": dict(agg_modes),
            "all_passed": all_ok,
        },
        "datasets": results,
    }
    print(json.dumps(summary_payload, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
