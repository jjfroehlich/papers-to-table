#!/usr/bin/env python3
"""Post-hoc auditor and harvester for zero-trust blind agent benchmark runs.

Performs:
  1. SHA-256 verification of every staged input listed in `staging_manifest.json`.
  2. Structural integrity checks on each `<dataset>_filled.csv` (headers, row order,
     `row_id`, and verbatim preservation of all pre-filled template cells).
  3. Optional scan of Codex (`~/.codex/sessions/**/*.jsonl`) and/or Antigravity
     (`transcript*.jsonl`) logs for out-of-workspace path reads and forbidden
     web/network tool or command invocations.
  4. `L4b` exact-string-identity canary check against `table_gold.csv` (flagging
     any verbatim prose match).
  5. Objective start-to-end `runtimes.json` extraction from log timestamps or file mtimes.
  6. Optional harvest of `<dataset>_filled.csv` (and, when `--include-agent-kit-runs`
     is set, Agent Kit `runs/<run_id>` bundles) into `benchmark_datasets/data/<run_id>/`
     ready for `paper-eval`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("repo_path", re.compile(r"papers-to-table", re.IGNORECASE)),
    ("gold_table", re.compile(r"table_gold", re.IGNORECASE)),
    ("eval_schema", re.compile(r"eval_schema", re.IGNORECASE)),
    ("sources_md", re.compile(r"SOURCES\.md", re.IGNORECASE)),
)

FORBIDDEN_NETWORK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("search_web", re.compile(r"\bsearch_web\b", re.IGNORECASE)),
    ("browser_tool", re.compile(r"\bbrowser(?:_subagent)?\b", re.IGNORECASE)),
    ("curl", re.compile(r"(?:^|[\s;|&'\"(])curl(?:\.exe)?\b", re.IGNORECASE)),
    ("wget", re.compile(r"(?:^|[\s;|&'\"(])wget(?:\.exe)?\b", re.IGNORECASE)),
    ("invoke_webrequest", re.compile(r"\bInvoke-WebRequest\b", re.IGNORECASE)),
    ("urllib", re.compile(r"\burllib(?:\.request)?\b", re.IGNORECASE)),
    ("requests_lib", re.compile(r"\b(?:import\s+requests|requests\.(?:get|post|put|head|request))\b", re.IGNORECASE)),
    ("httpx_lib", re.compile(r"\b(?:import\s+httpx|httpx\.(?:get|post|Client|AsyncClient))\b", re.IGNORECASE)),
)

_MIN_CANARY_PROSE_LEN = 25
_NOT_FOUND_SENTINELS = frozenset({"", "not_found", "not found", "n/a", "na", "none"})


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _normalize_prose(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip())


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _parse_iso_timestamp(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        val = float(value)
        # Heuristic: milliseconds vs seconds
        return val / 1000.0 if val > 1e12 else val
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def verify_input_hashes(staged_dir: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    expected_hashes: dict[str, str] = manifest.get("input_hashes") or {}
    mismatches: list[dict[str, str]] = []
    missing: list[str] = []
    verified = 0
    for rel_path, expected_sha in expected_hashes.items():
        target = staged_dir / rel_path
        if not target.exists():
            missing.append(rel_path)
            continue
        actual_sha = _sha256_file(target)
        if actual_sha != expected_sha:
            mismatches.append(
                {
                    "path": rel_path,
                    "expected_sha256": expected_sha,
                    "actual_sha256": actual_sha,
                }
            )
        else:
            verified += 1
    return {
        "total_expected": len(expected_hashes),
        "verified": verified,
        "missing": missing,
        "mismatches": mismatches,
        "passed": len(missing) == 0 and len(mismatches) == 0,
    }


def _find_filled_csv(dataset_dir: Path, dataset_name: str) -> Path | None:
    candidates = [
        dataset_dir / f"{dataset_name}_filled.csv",
        dataset_dir / "exports" / f"{dataset_name}_filled.csv",
    ]
    for path in candidates:
        if path.is_file():
            return path
    # Check Agent Kit runs/ outputs
    for path in sorted(dataset_dir.glob(f"runs/**/{dataset_name}_filled.csv")):
        if path.is_file():
            return path
    for path in sorted(dataset_dir.glob("*_filled.csv")):
        if path.is_file():
            return path
    return None


def _find_agent_kit_run_dir(dataset_dir: Path) -> Path | None:
    runs_dir = dataset_dir / "runs"
    if not runs_dir.is_dir():
        return None
    for candidate in sorted(runs_dir.iterdir()):
        if candidate.is_dir() and (candidate / "extraction" / "proposals.jsonl").is_file():
            return candidate
    return None


def audit_filled_table(
    *,
    template_path: Path,
    filled_path: Path,
    target_columns: list[str],
    mode: str = "vanilla",
    ak_run_dir: Path | None = None,
) -> dict[str, Any]:
    tmpl_headers, tmpl_rows = _read_csv(template_path)
    fill_headers, fill_rows = _read_csv(filled_path)

    errors: list[str] = []
    if tmpl_headers != fill_headers:
        errors.append(f"Header mismatch: expected {tmpl_headers}, got {fill_headers}")
    if len(tmpl_rows) != len(fill_rows):
        errors.append(f"Row count mismatch: expected {len(tmpl_rows)}, got {len(fill_rows)}")

    target_set = set(target_columns)
    prefilled_mismatches: list[str] = []
    row_id_mismatches: list[str] = []
    filled_target_cells = 0
    populated_value_cells = 0
    explicit_not_found_cells = 0
    blank_target_cells = 0
    total_target_cells = 0

    for idx, (t_row, f_row) in enumerate(zip(tmpl_rows, fill_rows)):
        if "row_id" in tmpl_headers:
            if str(t_row.get("row_id") or "") != str(f_row.get("row_id") or ""):
                row_id_mismatches.append(
                    f"row[{idx}]: expected {t_row.get('row_id')!r}, got {f_row.get('row_id')!r}"
                )
        for col in tmpl_headers:
            t_val = str(t_row.get(col) or "")
            f_val = str(f_row.get(col) or "")
            if col in target_set:
                total_target_cells += 1
                stripped = f_val.strip()
                if stripped:
                    filled_target_cells += 1
                    if stripped.upper() == "NOT_FOUND":
                        explicit_not_found_cells += 1
                    else:
                        populated_value_cells += 1
                else:
                    blank_target_cells += 1
            elif t_val.strip() and t_val != f_val:
                prefilled_mismatches.append(f"row[{idx}].{col}: expected {t_val!r}, got {f_val!r}")

    if row_id_mismatches:
        errors.append(f"row_id mismatches ({len(row_id_mismatches)}): {row_id_mismatches[:3]}")
    if prefilled_mismatches:
        errors.append(f"Pre-filled cell mutations ({len(prefilled_mismatches)}): {prefilled_mismatches[:3]}")

    agent_kit_proposal_count: int | None = None
    agent_kit_validation_ok: bool | None = None
    if mode == "vanilla":
        if blank_target_cells > 0:
            errors.append(
                f"Incomplete vanilla table: {blank_target_cells}/{total_target_cells} target cells are blank "
                "(expected extracted values or explicit 'NOT_FOUND')"
            )
    elif mode == "agent_kit":
        if ak_run_dir is None:
            errors.append("Missing Agent Kit run bundle (runs/<run_id>/extraction/proposals.jsonl)")
        else:
            proposals_path = ak_run_dir / "extraction" / "proposals.jsonl"
            if proposals_path.is_file():
                agent_kit_proposal_count = sum(
                    1 for line in proposals_path.read_text(encoding="utf-8").splitlines() if line.strip()
                )
                if total_target_cells > 0 and agent_kit_proposal_count != total_target_cells:
                    errors.append(
                        f"Agent Kit proposal count mismatch: expected {total_target_cells}, got {agent_kit_proposal_count}"
                    )
            val_path = ak_run_dir / "extraction" / "validation_report.json"
            if val_path.is_file():
                val_data = json.loads(val_path.read_text(encoding="utf-8"))
                agent_kit_validation_ok = bool(val_data.get("ok", False))
                if not agent_kit_validation_ok:
                    errors.append(f"Agent Kit validation_report.json reported ok=False in {val_path}")

    return {
        "filled_path": str(filled_path),
        "row_count": len(fill_rows),
        "total_target_cells": total_target_cells,
        "filled_target_cells": filled_target_cells,
        "populated_value_cells": populated_value_cells,
        "explicit_not_found_cells": explicit_not_found_cells,
        "blank_target_cells": blank_target_cells,
        "agent_kit_proposal_count": agent_kit_proposal_count,
        "agent_kit_validation_ok": agent_kit_validation_ok,
        "errors": errors,
        "passed": len(errors) == 0,
    }


def compute_l4b_canary(
    *,
    dataset_name: str,
    filled_path: Path,
    benchmark_root: Path,
) -> dict[str, Any]:
    ds_dir = benchmark_root / dataset_name
    eval_schema_path = ds_dir / "eval_schema.json"
    gold_path = ds_dir / "table_gold.csv"
    if not eval_schema_path.exists() or not gold_path.exists():
        return {"checked_cells": 0, "exact_matches": 0, "canary_rate": 0.0, "flagged": []}

    eval_schema = json.loads(eval_schema_path.read_text(encoding="utf-8"))
    columns_cfg = eval_schema.get("columns") or {}
    l4b_columns = [
        col
        for col, cfg in columns_cfg.items()
        if isinstance(cfg, dict)
        and (
            str(cfg.get("complexity_tier") or "").strip().upper() == "L4B"
            or str(cfg.get("grading_mode") or "").strip().lower() == "atomic_checklist"
        )
    ]
    if not l4b_columns:
        return {"checked_cells": 0, "exact_matches": 0, "canary_rate": 0.0, "flagged": []}

    _, gold_rows = _read_csv(gold_path)
    _, filled_rows = _read_csv(filled_path)
    gold_by_id = {str(r.get("row_id") or idx): r for idx, r in enumerate(gold_rows)}
    filled_by_id = {str(r.get("row_id") or idx): r for idx, r in enumerate(filled_rows)}

    checked = 0
    flagged: list[dict[str, str]] = []
    for row_id, g_row in gold_by_id.items():
        f_row = filled_by_id.get(row_id)
        if f_row is None:
            continue
        for col in l4b_columns:
            g_norm = _normalize_prose(g_row.get(col) or "")
            if len(g_norm) < _MIN_CANARY_PROSE_LEN or g_norm.lower() in _NOT_FOUND_SENTINELS:
                continue
            checked += 1
            f_norm = _normalize_prose(f_row.get(col) or "")
            if f_norm and f_norm == g_norm:
                flagged.append(
                    {
                        "dataset": dataset_name,
                        "row_id": row_id,
                        "column_name": col,
                        "matched_preview": f_norm[:120],
                    }
                )

    rate = round(len(flagged) / checked, 4) if checked else 0.0
    return {
        "checked_cells": checked,
        "exact_matches": len(flagged),
        "canary_rate": rate,
        "flagged": flagged,
    }


def _expand_log_paths(paths: list[Path]) -> list[Path]:
    expanded: list[Path] = []
    for p in paths:
        if p.is_file():
            expanded.append(p)
        elif p.is_dir():
            expanded.extend(sorted(p.rglob("*.jsonl")))
        else:
            # Support glob patterns
            parent = p.parent if p.parent.exists() else Path(".")
            expanded.extend(sorted(x for x in parent.glob(p.name) if x.is_file()))
    return expanded


def scan_agent_logs(log_paths: list[Path]) -> dict[str, Any]:
    files = _expand_log_paths(log_paths)
    path_hits: list[dict[str, Any]] = []
    network_hits: list[dict[str, Any]] = []
    timestamps: list[float] = []

    for log_file in files:
        with log_file.open("r", encoding="utf-8", errors="replace") as handle:
            for line_no, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                # Extract timestamps if JSON line
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        for ts_key in ("timestamp", "created_at", "ts", "time"):
                            ts = _parse_iso_timestamp(obj.get(ts_key))
                            if ts is not None:
                                timestamps.append(ts)
                                break
                except json.JSONDecodeError:
                    pass

                for label, pattern in FORBIDDEN_PATH_PATTERNS:
                    m = pattern.search(line)
                    if m:
                        path_hits.append(
                            {
                                "file": log_file.name,
                                "line": line_no,
                                "category": label,
                                "match": m.group(0),
                                "snippet": line[max(0, m.start() - 40) : m.end() + 60],
                            }
                        )
                for label, pattern in FORBIDDEN_NETWORK_PATTERNS:
                    m = pattern.search(line)
                    if m:
                        network_hits.append(
                            {
                                "file": log_file.name,
                                "line": line_no,
                                "category": label,
                                "match": m.group(0),
                                "snippet": line[max(0, m.start() - 40) : m.end() + 60],
                            }
                        )

    min_ts = min(timestamps) if timestamps else None
    max_ts = max(timestamps) if timestamps else None
    log_duration_seconds = round(max_ts - min_ts, 3) if (min_ts is not None and max_ts is not None) else None

    return {
        "files_scanned": [p.name for p in files],
        "path_leak_count": len(path_hits),
        "network_call_count": len(network_hits),
        "path_leaks": path_hits[:50],
        "network_calls": network_hits[:50],
        "log_start_epoch": min_ts,
        "log_end_epoch": max_ts,
        "log_duration_seconds": log_duration_seconds,
        "passed": len(path_hits) == 0 and len(network_hits) == 0,
    }


def audit_blind_run(
    *,
    staged_dir: Path,
    benchmark_root: Path = REPO_ROOT / "benchmark_datasets",
    harvest_dir: Path | None = None,
    include_agent_kit_runs: bool = False,
    codex_logs: list[Path] | None = None,
    antigravity_logs: list[Path] | None = None,
) -> dict[str, Any]:
    manifest_path = staged_dir / "staging_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"staging_manifest.json not found in {staged_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    input_audit = verify_input_hashes(staged_dir, manifest)

    all_logs = list(codex_logs or []) + list(antigravity_logs or [])
    log_audit = scan_agent_logs(all_logs)

    staged_epoch = _parse_iso_timestamp(manifest.get("staged_at"))
    table_audits: dict[str, dict[str, Any]] = {}
    canary_audits: dict[str, dict[str, Any]] = {}
    dataset_runtimes: dict[str, dict[str, Any]] = {}
    missing_outputs: list[str] = []
    harvested_files: list[str] = []

    total_l4b_checked = 0
    total_l4b_exact = 0
    latest_output_mtime: float | None = None

    if harvest_dir is not None:
        harvest_dir.mkdir(parents=True, exist_ok=True)

    for ds_entry in manifest.get("datasets") or []:
        folder_name = str(ds_entry["folder_name"])
        ds_name = str(ds_entry["dataset_name"])
        target_cols = list(ds_entry.get("target_columns") or [])
        ds_dir = staged_dir / folder_name
        template_path = ds_dir / "table_template.csv"

        filled_path = _find_filled_csv(ds_dir, ds_name)
        if filled_path is None:
            missing_outputs.append(ds_name)
            table_audits[ds_name] = {"passed": False, "errors": [f"Missing {ds_name}_filled.csv"]}
            continue

        ak_run = _find_agent_kit_run_dir(ds_dir)
        run_mode = str(manifest.get("mode") or "vanilla")
        t_audit = audit_filled_table(
            template_path=template_path,
            filled_path=filled_path,
            target_columns=target_cols,
            mode=run_mode,
            ak_run_dir=ak_run,
        )
        table_audits[ds_name] = t_audit

        c_audit = compute_l4b_canary(
            dataset_name=ds_name,
            filled_path=filled_path,
            benchmark_root=benchmark_root,
        )
        canary_audits[ds_name] = c_audit
        total_l4b_checked += c_audit["checked_cells"]
        total_l4b_exact += c_audit["exact_matches"]

        mtime = filled_path.stat().st_mtime
        if latest_output_mtime is None or mtime > latest_output_mtime:
            latest_output_mtime = mtime
        elapsed_from_stage = round(max(0.0, mtime - staged_epoch), 3) if staged_epoch is not None else None
        dataset_runtimes[ds_name] = {
            "filled_mtime_epoch": mtime,
            "elapsed_since_staging_seconds": elapsed_from_stage,
        }

        if harvest_dir is not None and t_audit["passed"]:
            dst_csv = harvest_dir / f"{ds_name}_filled.csv"
            shutil.copy2(filled_path, dst_csv)
            harvested_files.append(dst_csv.name)
            if include_agent_kit_runs and ak_run is not None:
                dst_ak = harvest_dir / "agent_kit_runs" / ds_name
                if dst_ak.exists():
                    shutil.rmtree(dst_ak)
                shutil.copytree(ak_run, dst_ak)
                harvested_files.append(f"agent_kit_runs/{ds_name}")

    total_wall_seconds: float | None = log_audit.get("log_duration_seconds")
    runtime_source = "agent_logs"
    if total_wall_seconds is None and staged_epoch is not None and latest_output_mtime is not None:
        total_wall_seconds = round(max(0.0, latest_output_mtime - staged_epoch), 3)
        runtime_source = "file_mtimes_from_staging"

    runtimes_payload = {
        "run_id": manifest.get("run_id"),
        "mode": manifest.get("mode"),
        "runtime_source": runtime_source,
        "total_duration_seconds": total_wall_seconds,
        "per_dataset": dataset_runtimes,
    }
    (staged_dir / "runtimes.json").write_text(json.dumps(runtimes_payload, indent=2) + "\n", encoding="utf-8")
    if harvest_dir is not None:
        (harvest_dir / "runtimes.json").write_text(json.dumps(runtimes_payload, indent=2) + "\n", encoding="utf-8")

    tables_passed = len(missing_outputs) == 0 and all(v.get("passed", False) for v in table_audits.values())
    canary_passed = total_l4b_exact == 0
    overall_passed = bool(input_audit["passed"] and tables_passed and log_audit["passed"] and canary_passed)

    report = {
        "schema_version": "blind_agent_audit_v1",
        "run_id": manifest.get("run_id"),
        "mode": manifest.get("mode"),
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "audit_passed": overall_passed,
        "input_hash_audit": input_audit,
        "table_integrity_audit": {
            "passed": tables_passed,
            "missing_outputs": missing_outputs,
            "per_dataset": table_audits,
        },
        "log_audit": log_audit,
        "l4b_canary_audit": {
            "passed": canary_passed,
            "total_checked_cells": total_l4b_checked,
            "total_exact_matches": total_l4b_exact,
            "overall_canary_rate": round(total_l4b_exact / total_l4b_checked, 4) if total_l4b_checked else 0.0,
            "per_dataset": canary_audits,
        },
        "runtimes": runtimes_payload,
        "harvest": {
            "harvest_dir": str(harvest_dir) if harvest_dir is not None else None,
            "harvested_items": harvested_files,
        },
    }
    if harvest_dir is not None:
        (harvest_dir / "audit_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit a completed blind agent benchmark workspace and harvest outputs.")
    parser.add_argument("--staged-dir", type=Path, required=True, help="Path to staged blind workspace.")
    parser.add_argument("--benchmark-root", type=Path, default=REPO_ROOT / "benchmark_datasets")
    parser.add_argument("--harvest-dir", type=Path, default=None, help="Optional destination directory (e.g. benchmark_datasets/data/<run_id>).")
    parser.add_argument(
        "--include-agent-kit-runs",
        action="store_true",
        default=False,
        help="Also copy Agent Kit runs/<run_id> bundles into <harvest-dir>/agent_kit_runs/ (omitted by default).",
    )
    parser.add_argument("--codex-log", type=Path, action="append", default=[], help="Codex JSONL session log file or directory.")
    parser.add_argument("--antigravity-log", type=Path, action="append", default=[], help="Antigravity transcript*.jsonl file or directory.")
    parser.add_argument("--out", type=Path, default=None, help="Optional output path for audit JSON report.")
    args = parser.parse_args(argv)

    report = audit_blind_run(
        staged_dir=args.staged_dir,
        benchmark_root=args.benchmark_root,
        harvest_dir=args.harvest_dir,
        include_agent_kit_runs=args.include_agent_kit_runs,
        codex_logs=args.codex_log,
        antigravity_logs=args.antigravity_log,
    )
    rendered = json.dumps(report, indent=2)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["audit_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
