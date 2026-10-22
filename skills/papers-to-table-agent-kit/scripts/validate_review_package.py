#!/usr/bin/env python3
from __future__ import annotations

import argparse
from path_policy import validate_tree
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from review_package_common import (  # noqa: E402
    DECISIONS,
    EVIDENCE_STATUSES,
    MAIN_COMPAT_SOURCE_TYPES,
    MAIN_EVIDENCE_SCHEMA_VERSION,
    PROPOSAL_STATUSES,
    REVIEW_BUCKETS,
    REVIEW_INPUT_SCHEMA_VERSION,
    decisions_path,
    evidence_tier,
    evidence_path,
    extraction_summary_path,
    filled_table_path,
    human_review_dir,
    is_finite_number,
    is_non_empty,
    load_review_input,
    normalized_regions,
    proposals_path,
    read_csv,
    read_json,
    read_jsonl,
    resolve_input_path,
    review_package_path,
    stable_id,
    validation_report_path,
    write_json,
)


def _report(mode: str, errors: list[str], warnings: list[str], counts: dict[str, int]) -> dict[str, Any]:
    return {
        "schema_version": "papers_to_table.validation_report.v1",
        "mode": mode,
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "counts": counts,
    }


def _page_number(value: Any) -> int | None:
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        return parsed if parsed > 0 else None
    return None


def _validate_regions(
    raw_value: Any,
    *,
    context: str,
    label: str,
    default_page: Any,
    errors: list[str],
    warnings: list[str],
) -> None:
    if raw_value is None:
        return
    regions = normalized_regions(raw_value, default_page=_page_number(default_page))
    if not regions:
        errors.append(f"{context}.{label} must be a region object/list or a [x0, y0, x1, y1] bbox.")
        return

    conventions: set[str] = set()
    for index, region in enumerate(regions):
        prefix = f"{context}.{label}[{index}]"
        coords: dict[str, float] = {}
        for key in ("x0", "y0", "x1", "y1"):
            value = region.get(key)
            if not is_finite_number(value):
                errors.append(f"{prefix}.{key} must be a finite number.")
                continue
            coords[key] = float(value)

        page = _page_number(region.get("page"))
        if page is None:
            errors.append(f"{prefix}.page must be present and a positive integer.")

        if len(coords) != 4:
            continue
        if math.isclose(coords["x0"], coords["x1"]) or math.isclose(coords["y0"], coords["y1"]):
            errors.append(f"{prefix} must have nonzero area.")
            continue

        max_abs = max(abs(value) for value in coords.values())
        min_value = min(coords.values())
        max_value = max(coords.values())
        if max_abs <= 1.05:
            conventions.add("normalized")
            if min_value < 0 or max_value > 1:
                errors.append(f"{prefix} looks normalized but coordinates must stay within [0, 1].")
        else:
            conventions.add("absolute")
            if max_abs <= 100:
                warnings.append(
                    f"{prefix} uses small absolute coordinates; verify they are page-space units rather than percentages."
                )

    if len(conventions) > 1:
        warnings.append(f"{context}.{label} mixes normalized and absolute coordinate conventions.")


EVIDENCE_TEXT_KEYS = ("quote_text", "table_text", "evidence_text", "caption_text")
GENERIC_RATIONALE_PREFIXES = (
    "extracted from the provided pdf evidence for",
    "the quoted sentence directly supports the proposed value",
    "the provided evidence directly supports the proposed value",
    "supported by the provided evidence",
)
GENERIC_RATIONALE_SUBSTRINGS = (
    "states or shows the relevant method, assay, result, or figure",
    "page-specific evidence because it states or shows",
    "relevant method, assay, result, or figure",
    "evidence specifically describes that field",
    "is recorded because the cited",
)
EXTRACTION_MODES = {"fill_blanks", "fill_and_verify"}
NUMERIC_VALUE_FORMS = {"exact", "range", "approximate"}
FIELD_TYPE_ALIASES = {
    "string": "text",
    "free_text": "text",
    "numeric": "number",
    "enum": "categorical",
    "category": "categorical",
    "bool": "boolean",
}


def _normalize_field_type(value: Any) -> str | None:
    if value is None:
        return None
    raw = str(value).strip().lower()
    return FIELD_TYPE_ALIASES.get(raw, raw if raw in {"text", "number", "categorical", "boolean"} else None)


def _normalize_allowed_values(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    parsed = value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = [part.strip() for part in value.split("|") if part.strip()]
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if is_non_empty(item)]


def _authoring_columns(run_dir: Path, payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    definitions: dict[str, dict[str, Any]] = {}
    schema_value = str(payload.get("schema_path") or "").strip()
    if schema_value:
        schema_path = resolve_input_path(run_dir, schema_value)
        if schema_path.exists():
            if schema_path.suffix.lower() == ".csv":
                schema_items, _fieldnames = read_csv(schema_path)
            else:
                schema_payload = read_json(schema_path)
                schema_items = schema_payload.get("columns", []) if isinstance(schema_payload, dict) else schema_payload
                if isinstance(schema_items, dict):
                    schema_items = [{"column_name": name, **(value or {})} for name, value in schema_items.items()]
            if isinstance(schema_items, list):
                for item in schema_items:
                    if isinstance(item, dict):
                        name = str(item.get("column_name") or item.get("name") or "").strip()
                        if name:
                            definitions[name] = item
    for item in payload.get("columns", []) if isinstance(payload.get("columns"), list) else []:
        if isinstance(item, dict):
            name = str(item.get("column_name") or item.get("name") or "").strip()
            if name:
                definitions[name] = item
    return definitions


def _existing_values(run_dir: Path, payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    values_by_row: dict[str, dict[str, Any]] = {}
    for item in payload.get("rows", []) if isinstance(payload.get("rows"), list) else []:
        if not isinstance(item, dict):
            continue
        row_id = str(item.get("row_id") or "").strip()
        if row_id:
            values_by_row[row_id] = dict(item.get("values") if isinstance(item.get("values"), dict) else {})
    source_value = str(payload.get("source_table_path") or "").strip()
    if source_value:
        source_path = resolve_input_path(run_dir, source_value)
        if source_path.exists():
            source_rows, _fieldnames = read_csv(source_path)
            for index, row in enumerate(source_rows):
                row_id = str(row.get("row_id") or "").strip() or stable_id("row", index, row)
                values_by_row.setdefault(row_id, {}).update(row)
    return values_by_row


def _compact_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_generic_rationale(value: Any) -> bool:
    text = _compact_text(value).casefold().rstrip(".")
    if not text:
        return False
    return any(text.startswith(prefix) for prefix in GENERIC_RATIONALE_PREFIXES) or any(
        fragment in text for fragment in GENERIC_RATIONALE_SUBSTRINGS
    )


def _evidence_signature(evidence_items: list[Any], *, inherited_pdf_id: str = "") -> tuple[tuple[str, int, str, str, str], ...]:
    signature: list[tuple[str, int, str, str, str]] = []
    for evidence in evidence_items:
        if not isinstance(evidence, dict):
            continue
        text_parts = []
        for key in EVIDENCE_TEXT_KEYS:
            text = _compact_text(evidence.get(key))
            if text:
                text_parts.append(f"{key}={text.casefold()}")
        figure_ref = _compact_text(evidence.get("figure_ref")).casefold()
        if not text_parts and not figure_ref:
            continue
        pdf_id = _compact_text(evidence.get("pdf_id") or inherited_pdf_id).casefold()
        page = _page_number(evidence.get("page_number")) or 0
        source_type = _compact_text(evidence.get("source_type")).casefold()
        signature.append((pdf_id, page, source_type, "|".join(text_parts), figure_ref))
    return tuple(sorted(signature))


def _valid_reuse_record(proposal: dict[str, Any], evidence: list[Any]) -> bool:
    """Check an auditable attestation, not the scientific truth of its claim."""
    record = proposal.get("evidence_reuse")
    if not isinstance(record, dict):
        return False
    if set(record) != {"column_name", "proposed_value", "rationale", "source_excerpt"}:
        return False
    for field in ("column_name", "proposed_value", "rationale"):
        if field not in proposal or type(record[field]) is not type(proposal[field]) or record[field] != proposal[field]:
            return False
    if not isinstance(record["column_name"], str) or record["column_name"] != record["column_name"].strip():
        return False
    if not isinstance(record["rationale"], str):
        return False
    rationale = _compact_text(proposal.get("rationale"))
    excerpt = record.get("source_excerpt")
    if not rationale or _is_generic_rationale(rationale) or not isinstance(excerpt, str) or not excerpt.strip():
        return False
    return any(
        isinstance(item, dict)
        and _page_number(item.get("page_number")) is not None
        and any(isinstance(item.get(key), str) and excerpt in item[key]
                for key in ("quote_text", "table_text", "caption_text", "evidence_text"))
        for item in evidence
    )


def _warn_reused_evidence_sets(
    groups: dict[tuple, list[tuple[str, str, dict[str, Any], list[Any]]]],
    warnings: list[str],
) -> None:
    for (row_id, pdf_id, _signature), references in sorted(groups.items()):
        columns = {column_name for _, column_name, _, _ in references}
        if len(columns) < 2:
            continue
        rationales = {_compact_text(proposal.get("rationale")).casefold()
                      for _, _, proposal, _ in references}
        if len(rationales) == len(references) and all(
            _valid_reuse_record(proposal, evidence) for _, _, proposal, evidence in references
        ):
            continue
        examples = ", ".join(f"{reference}/{column_name}" for reference, column_name, _, _ in references[:5])
        suffix = "" if len(references) <= 5 else f" and {len(references) - 5} more"
        warnings.append(
            f"{examples}{suffix} reuse the same evidence set for different columns in row_id={row_id} pdf_id={pdf_id}; "
            "each proposal needs a valid evidence_reuse record and a distinct value-specific rationale. "
            "Do not alter accurate quotations to evade this check."
        )


def validate_authoring(run_dir: Path, payload=None) -> dict[str, Any]:
    run_dir = validate_tree(run_dir)
    errors: list[str] = []
    warnings: list[str] = []
    counts = {"pdfs": 0, "rows": 0, "columns": 0, "proposals": 0, "evidence": 0}

    try:
        payload = load_review_input(run_dir) if payload is None else payload
    except Exception as exc:
        return _report("authoring", [str(exc)], warnings, counts)

    version = str(payload.get("schema_version") or "").strip()
    if version and version != REVIEW_INPUT_SCHEMA_VERSION:
        errors.append(f"Unsupported schema_version {version!r}; expected {REVIEW_INPUT_SCHEMA_VERSION!r}.")
    if not version:
        warnings.append("review_input.json is missing schema_version; assuming papers_to_table.review_input.v1.")

    extraction_mode = str(payload.get("extraction_mode") or "fill_blanks").strip()
    if extraction_mode not in EXTRACTION_MODES:
        errors.append(
            f"Unsupported extraction_mode {extraction_mode!r}; expected 'fill_blanks' or 'fill_and_verify'."
        )

    output_name = str(payload.get("output_table_name") or "").strip()
    if not output_name:
        errors.append("review_input.json must include output_table_name.")
    elif not output_name.lower().endswith(".csv"):
        warnings.append("output_table_name should end with .csv.")
    output_path = str(payload.get("output_table_path") or "").strip()
    if output_path and not output_path.lower().endswith(".csv"):
        warnings.append("output_table_path should end with .csv.")

    pdfs = payload.get("pdfs")
    if not isinstance(pdfs, list) or not pdfs:
        errors.append("review_input.json must include a non-empty pdfs list.")
        pdfs = []
    pdf_ids: set[str] = set()
    for index, item in enumerate(pdfs):
        if not isinstance(item, dict):
            errors.append(f"pdfs[{index}] must be an object.")
            continue
        pdf_id = str(item.get("pdf_id") or "").strip()
        if not pdf_id:
            errors.append(f"pdfs[{index}] is missing pdf_id.")
            continue
        if pdf_id in pdf_ids:
            errors.append(f"Duplicate pdf_id: {pdf_id}")
        pdf_ids.add(pdf_id)
        path_value = str(item.get("path") or "").strip()
        if not path_value:
            errors.append(f"pdfs[{index}] is missing path.")
        else:
            path = resolve_input_path(run_dir, path_value)
            if not path.exists():
                errors.append(f"PDF file does not exist for pdf_id={pdf_id}: {path_value}")
    counts["pdfs"] = len(pdf_ids)

    resolved_inputs: dict[str, Path] = {}
    for field_name in ("source_table_path", "schema_path", "baseline_manifest_path"):
        value = str(payload.get(field_name) or "").strip()
        if not value:
            continue
        path = resolve_input_path(run_dir, value)
        if not path.exists():
            errors.append(f"{field_name} does not exist: {value}")
        else:
            resolved_inputs[field_name] = path

    column_definitions = _authoring_columns(run_dir, payload)
    column_names = set(column_definitions)
    column_names.discard("")
    counts["columns"] = len(column_names)

    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    row_ids: set[str] = set()
    row_pdf_by_id: dict[str, str] = {}
    for index, item in enumerate(rows):
        if not isinstance(item, dict):
            warnings.append(f"rows[{index}] is not an object and will be ignored.")
            continue
        row_id = str(item.get("row_id") or "").strip()
        if not row_id:
            warnings.append(f"rows[{index}] is missing row_id and will not be addressable by proposals.")
            continue
        if row_id in row_ids:
            errors.append(f"Duplicate row_id: {row_id}")
        row_ids.add(row_id)
        pdf_id = str(item.get("pdf_id") or "").strip()
        if pdf_id:
            row_pdf_by_id[row_id] = pdf_id
            if pdf_id not in pdf_ids:
                errors.append(f"rows[{index}] references unknown pdf_id: {pdf_id}")
    counts["rows"] = len(row_ids)
    existing_values = _existing_values(run_dir, payload)

    source_path = resolved_inputs.get("source_table_path")
    manifest_path = resolved_inputs.get("baseline_manifest_path")
    if manifest_path is not None:
        try:
            manifest = read_json(manifest_path)
            expected_hash = str(manifest.get("effective_source_table_sha256") or "").strip()
            if source_path is None:
                errors.append("baseline_manifest_path requires source_table_path.")
            elif not expected_hash:
                errors.append("baseline manifest is missing effective_source_table_sha256.")
            elif _sha256(source_path) != expected_hash:
                errors.append("source_table_path no longer matches the baseline manifest SHA-256; re-scaffold before extraction.")
        except Exception as exc:
            errors.append(f"Could not validate baseline manifest: {exc}")

    if source_path is not None and rows:
        source_rows, _fieldnames = read_csv(source_path)
        authored_values = {
            str(item.get("row_id") or "").strip(): dict(item.get("values") if isinstance(item.get("values"), dict) else {})
            for item in rows
            if isinstance(item, dict) and str(item.get("row_id") or "").strip()
        }
        for index, source_row in enumerate(source_rows):
            row_id = str(source_row.get("row_id") or "").strip() or f"row_{index + 1}"
            if row_id not in authored_values:
                continue
            for column_name in column_names:
                source_value = source_row.get(column_name)
                if not is_non_empty(source_value):
                    continue
                if authored_values[row_id].get(column_name) != source_value:
                    errors.append(
                        f"rows[].values does not preserve source target value byte-for-byte for "
                        f"row_id={row_id} column={column_name}; re-scaffold from the authoritative baseline."
                    )

    proposals = payload.get("proposals")
    if not isinstance(proposals, list) or not proposals:
        errors.append("review_input.json must include a non-empty proposals list.")
        proposals = []
    counts["proposals"] = len(proposals)

    seen_proposal_ids: set[str] = set()
    seen_evidence_ids: set[str] = set()
    evidence_signature_groups: dict[tuple, list[tuple[str, str, dict[str, Any], list[Any]]]] = {}
    for proposal_index, proposal in enumerate(proposals):
        if not isinstance(proposal, dict):
            errors.append(f"proposals[{proposal_index}] must be an object.")
            continue
        proposal_id = str(proposal.get("proposal_id") or "").strip()
        if proposal_id:
            if proposal_id in seen_proposal_ids:
                errors.append(f"Duplicate proposal_id: {proposal_id}")
            seen_proposal_ids.add(proposal_id)
        row_id = str(proposal.get("row_id") or "").strip()
        column_name = str(proposal.get("column_name") or "").strip()
        if not row_id:
            errors.append(f"proposals[{proposal_index}] is missing row_id.")
        elif row_ids and row_id not in row_ids:
            warnings.append(f"proposals[{proposal_index}] references row_id not listed in rows; builder will synthesize it: {row_id}")
        if not column_name:
            errors.append(f"proposals[{proposal_index}] is missing column_name.")
        elif column_names and column_name not in column_names:
            warnings.append(f"proposals[{proposal_index}] references column not listed in columns; builder will synthesize it: {column_name}")
        if proposal.get("proposal_status") and str(proposal["proposal_status"]) not in PROPOSAL_STATUSES:
            errors.append(f"proposals[{proposal_index}] has unsupported proposal_status: {proposal['proposal_status']!r}")

        proposal_pdf_id = str(proposal.get("pdf_id") or row_pdf_by_id.get(row_id, "")).strip()
        if proposal_pdf_id and proposal_pdf_id not in pdf_ids:
            errors.append(f"proposals[{proposal_index}] references unknown pdf_id: {proposal_pdf_id}")

        proposed_value = proposal.get("proposed_value")
        existing_value = existing_values.get(row_id, {}).get(column_name)
        if is_non_empty(existing_value) and extraction_mode == "fill_blanks":
            errors.append(
                f"proposals[{proposal_index}] targets populated cell {row_id}/{column_name}; "
                "use extraction_mode='fill_and_verify' only when existing-value verification was explicitly requested."
            )

        column_definition = column_definitions.get(column_name, {})
        field_type = _normalize_field_type(
            column_definition.get("field_type") or column_definition.get("type") or column_definition.get("format")
        )
        allowed_values = _normalize_allowed_values(column_definition.get("allowed_values"))
        if is_non_empty(proposed_value) and field_type == "number" and not is_finite_number(proposed_value):
            errors.append(
                f"proposals[{proposal_index}].proposed_value must be a finite JSON number for number field {column_name!r}."
            )
        if is_non_empty(proposed_value) and field_type == "categorical" and allowed_values:
            if proposed_value not in allowed_values:
                errors.append(
                    f"proposals[{proposal_index}].proposed_value {proposed_value!r} is not an allowed value for "
                    f"{column_name!r}: {allowed_values!r}."
                )

        numeric_value_form = proposal.get("numeric_value_form")
        if numeric_value_form is not None and str(numeric_value_form) not in NUMERIC_VALUE_FORMS:
            errors.append(
                f"proposals[{proposal_index}].numeric_value_form must be exact, range, or approximate."
            )
        raw_reason_codes = proposal.get("reason_codes") if isinstance(proposal.get("reason_codes"), list) else []
        reason_codes = {str(code).strip() for code in raw_reason_codes if str(code).strip()}
        if "calculation" in reason_codes and not is_non_empty(proposal.get("calculation")):
            errors.append(f"proposals[{proposal_index}] uses reason code 'calculation' but has no calculation.")
        evidence_items = proposal.get("evidence") if isinstance(proposal.get("evidence"), list) else []
        if "evidence_reuse" in proposal and not _valid_reuse_record(proposal, evidence_items):
            errors.append(f"proposals[{proposal_index}] has an invalid or stale evidence_reuse record.")
        signature = _evidence_signature(evidence_items, inherited_pdf_id=proposal_pdf_id)
        if signature and row_id and column_name:
            group_key = (row_id, proposal_pdf_id, signature)
            evidence_signature_groups.setdefault(group_key, []).append((f"proposals[{proposal_index}]", column_name, proposal, evidence_items))
        counts["evidence"] += len(evidence_items)
        valid_evidence_count = 0
        has_figure_evidence = False
        evidence_tiers: list[dict[str, Any]] = []
        for evidence_index, evidence in enumerate(evidence_items):
            if not isinstance(evidence, dict):
                errors.append(f"proposals[{proposal_index}].evidence[{evidence_index}] must be an object.")
                continue
            evidence_id = str(evidence.get("evidence_id") or "").strip()
            if evidence_id:
                if evidence_id in seen_evidence_ids:
                    errors.append(f"Duplicate evidence_id: {evidence_id}")
                seen_evidence_ids.add(evidence_id)
            evidence_pdf_id = str(evidence.get("pdf_id") or proposal_pdf_id or "").strip()
            if evidence_pdf_id and evidence_pdf_id not in pdf_ids:
                errors.append(f"proposals[{proposal_index}].evidence[{evidence_index}] references unknown pdf_id: {evidence_pdf_id}")
            context = f"proposals[{proposal_index}].evidence[{evidence_index}]"
            _validate_regions(
                evidence.get("exact_highlight_regions"),
                context=context,
                label="exact_highlight_regions",
                default_page=evidence.get("page_number"),
                errors=errors,
                warnings=warnings,
            )
            _validate_regions(
                evidence.get("approximate_highlight_regions") or evidence.get("bbox"),
                context=context,
                label="approximate_highlight_regions" if evidence.get("approximate_highlight_regions") else "bbox",
                default_page=evidence.get("page_number"),
                errors=errors,
                warnings=warnings,
            )
            tier = evidence_tier(evidence, inherited_pdf_id=proposal_pdf_id)
            evidence_tiers.append(tier)
            if tier["tier"] != "D":
                valid_evidence_count += 1
            if (
                is_non_empty(evidence.get("figure_ref"))
                and _page_number(evidence.get("page_number")) is not None
                and (
                    is_non_empty(evidence.get("caption_text"))
                    or bool(evidence.get("exact_highlight_regions"))
                    or bool(evidence.get("approximate_highlight_regions"))
                    or bool(evidence.get("bbox"))
                )
            ):
                has_figure_evidence = True
        if is_non_empty(proposed_value) and valid_evidence_count == 0:
            errors.append(
                f"proposals[{proposal_index}] has non-empty proposed_value but no structured Tier A/B/C evidence."
            )
        has_rationale = is_non_empty(proposal.get("rationale"))
        if "figure_estimate" in reason_codes and not has_figure_evidence:
            errors.append(
                f"proposals[{proposal_index}] uses reason code 'figure_estimate' but lacks page-specific figure_ref plus caption or rendered-panel region evidence."
            )
        if "figure_estimate" in reason_codes and numeric_value_form not in {None, "approximate"}:
            errors.append(
                f"proposals[{proposal_index}] figure estimates must use numeric_value_form='approximate'."
            )
        if "absence_inference" in reason_codes and (not has_rationale or valid_evidence_count == 0):
            errors.append(
                f"proposals[{proposal_index}] absence inference requires a reviewer-facing rationale and structured evidence for the audited scope."
            )
        if _is_generic_rationale(proposal.get("rationale")):
            warnings.append(
                f"proposals[{proposal_index}] has a generic proposal-level rationale; explain why the value follows from the specific evidence."
            )
        has_weak_or_inferred_evidence = any(tier.get("tier") == "C" or tier.get("evidence_status") == "inferred_weak" for tier in evidence_tiers)
        if not has_rationale and has_weak_or_inferred_evidence:
            warnings.append(
                f"proposals[{proposal_index}] uses weak/inferred evidence but has no proposal-level rationale."
            )
        elif not has_rationale and (is_non_empty(proposed_value) or str(proposal.get("proposal_status") or "") == "no_data"):
            warnings.append(
                f"proposals[{proposal_index}] has no proposal-level rationale; add a concise reviewer-facing extraction rationale."
            )

    _warn_reused_evidence_sets(evidence_signature_groups, warnings)

    return _report("authoring", errors, warnings, counts)


def validate_generated(run_dir: Path) -> dict[str, Any]:
    run_dir = validate_tree(run_dir)
    errors: list[str] = []
    warnings: list[str] = []
    counts = {"proposals": 0, "evidence": 0, "decisions": 0, "tables": 0}
    try:
        payload = load_review_input(run_dir)
    except Exception as exc:
        return _report("generated", [str(exc)], warnings, counts)

    required_paths = [
        proposals_path(run_dir),
        evidence_path(run_dir),
        validation_report_path(run_dir),
        extraction_summary_path(run_dir),
    ]
    for path in required_paths:
        try:
            label = path.relative_to(run_dir).as_posix()
        except ValueError:
            label = str(path)
        if not path.exists():
            errors.append(f"Missing generated artifact: {label}")

    review_dir = human_review_dir(run_dir)
    has_human_review = review_dir.exists()
    if has_human_review:
        for rel_path in (review_dir / "index.html", review_package_path(run_dir)):
            if not rel_path.exists():
                errors.append(f"Missing generated artifact: {rel_path.relative_to(run_dir).as_posix()}")

    if errors:
        return _report("generated", errors, warnings, counts)

    package = {}
    if has_human_review:
        try:
            package = read_json(review_package_path(run_dir))
        except Exception as exc:
            errors.append(f"Cannot read human_review/review_package.json: {exc}")
            package = {}
    proposals = read_jsonl(proposals_path(run_dir))
    evidence = read_jsonl(evidence_path(run_dir))
    counts["proposals"] = len(proposals)
    counts["evidence"] = len(evidence)
    counts["tables"] = 1

    proposal_ids = {str(item.get("proposal_id")) for item in proposals if item.get("proposal_id")}
    evidence_ids = {str(item.get("evidence_id")) for item in evidence if item.get("evidence_id")}
    evidence_by_proposal: dict[str, list[dict[str, Any]]] = {}
    for item in evidence:
        if isinstance(item, dict) and item.get("proposal_id"):
            evidence_by_proposal.setdefault(str(item["proposal_id"]), []).append(item)
    if len(proposal_ids) != len(proposals):
        errors.append("extraction/proposals.jsonl contains duplicate or missing proposal_id values.")
    if len(evidence_ids) != len(evidence):
        errors.append("extraction/evidence.jsonl contains duplicate or missing evidence_id values.")
    evidence_signature_groups: dict[tuple, list[tuple[str, str, dict[str, Any], list[Any]]]] = {}
    for index, proposal in enumerate(proposals):
        for field in ["proposal_id", "run_id", "row_id", "column_name", "cell_id", "proposal_status", "evidence_status", "review_bucket", "evidence_ids"]:
            if field not in proposal:
                errors.append(f"proposal #{index + 1} is missing {field}.")
        if proposal.get("proposal_status") not in PROPOSAL_STATUSES:
            errors.append(f"proposal {proposal.get('proposal_id')} has invalid proposal_status.")
        if proposal.get("evidence_status") not in EVIDENCE_STATUSES:
            errors.append(f"proposal {proposal.get('proposal_id')} has invalid evidence_status.")
        if proposal.get("review_bucket") not in REVIEW_BUCKETS:
            errors.append(f"proposal {proposal.get('proposal_id')} has invalid review_bucket.")
        if _is_generic_rationale(proposal.get("rationale")):
            warnings.append(
                f"proposal {proposal.get('proposal_id')} has a generic proposal-level rationale; explain why the value follows from the specific evidence."
            )
        if "evidence_reuse" in proposal and not _valid_reuse_record(
            proposal, evidence_by_proposal.get(str(proposal.get("proposal_id")), [])
        ):
            errors.append(f"proposal {proposal.get('proposal_id')} has an invalid or stale evidence_reuse record.")
        signature = _evidence_signature(
            evidence_by_proposal.get(str(proposal.get("proposal_id")), []),
            inherited_pdf_id=str(proposal.get("pdf_id") or ""),
        )
        row_id = str(proposal.get("row_id") or "")
        column_name = str(proposal.get("column_name") or "")
        pdf_id = str(proposal.get("pdf_id") or "")
        if signature and row_id and column_name:
            reference = str(proposal.get("proposal_id") or f"proposal #{index + 1}")
            evidence_signature_groups.setdefault((row_id, pdf_id, signature), []).append((reference, column_name, proposal, evidence_by_proposal.get(str(proposal.get("proposal_id")), [])))
        for evidence_id in proposal.get("evidence_ids", []) or []:
            if evidence_id not in evidence_ids:
                errors.append(f"proposal {proposal.get('proposal_id')} references missing evidence_id {evidence_id}.")
    for index, item in enumerate(evidence):
        for field in ["evidence_id", "proposal_id", "run_id", "pdf_id", "source_type", "is_primary", "evidence_status", "review_bucket"]:
            if field not in item:
                errors.append(f"evidence #{index + 1} is missing {field}.")
        if item.get("evidence_schema_version") != MAIN_EVIDENCE_SCHEMA_VERSION:
            errors.append(f"evidence {item.get('evidence_id')} has invalid evidence_schema_version.")
        if item.get("proposal_id") not in proposal_ids:
            errors.append(f"evidence {item.get('evidence_id')} references missing proposal_id {item.get('proposal_id')}.")
        if item.get("source_type") not in MAIN_COMPAT_SOURCE_TYPES:
            errors.append(f"evidence {item.get('evidence_id')} has invalid review-compatible source_type {item.get('source_type')!r}.")
        if item.get("evidence_status") not in EVIDENCE_STATUSES:
            errors.append(f"evidence {item.get('evidence_id')} has invalid evidence_status.")
        if item.get("review_bucket") not in REVIEW_BUCKETS:
            errors.append(f"evidence {item.get('evidence_id')} has invalid review_bucket.")
        context = f"extraction/evidence.jsonl[{index}]"
        _validate_regions(
            item.get("exact_highlight_regions"),
            context=context,
            label="exact_highlight_regions",
            default_page=item.get("page_number"),
            errors=errors,
            warnings=warnings,
        )
        _validate_regions(
            item.get("approximate_highlight_regions"),
            context=context,
            label="approximate_highlight_regions",
            default_page=item.get("page_number"),
            errors=errors,
            warnings=warnings,
        )

    pdfs = package.get("pdfs") if isinstance(package, dict) else []
    if has_human_review and isinstance(pdfs, list):
        for pdf in pdfs:
            if not isinstance(pdf, dict):
                continue
            path_value = str(pdf.get("path") or "").strip()
            if path_value:
                path = resolve_input_path(run_dir, path_value)
                if not path.exists():
                    errors.append(f"PDF source is missing: {path_value}")

    decision_file = decisions_path(run_dir)
    if decision_file.exists():
        decisions = read_jsonl(decision_file)
        counts["decisions"] = len(decisions)
        for decision in decisions:
            if decision.get("proposal_id") not in proposal_ids:
                errors.append(f"decision {decision.get('review_decision_id')} references missing proposal_id {decision.get('proposal_id')}.")
            if decision.get("decision") not in DECISIONS:
                errors.append(f"decision {decision.get('review_decision_id')} has invalid decision {decision.get('decision')!r}.")

    _warn_reused_evidence_sets(evidence_signature_groups, warnings)

    return _report("generated", errors, warnings, counts)


def persist_report(run_dir: Path, report: dict[str, Any]) -> None:
    write_json(validation_report_path(run_dir), report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a papers-to-table rich agent-kit review package.")
    parser.add_argument("--run", required=True, help="Path to the run directory.")
    parser.add_argument("--mode", choices=["authoring", "generated"], default="authoring")
    parser.add_argument("--write-report", action="store_true", help="Write extraction/validation_report.json.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable validation output.")
    args = parser.parse_args(argv)

    run_dir = Path(args.run)
    report = validate_authoring(run_dir) if args.mode == "authoring" else validate_generated(run_dir)
    if args.write_report:
        persist_report(run_dir, report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    else:
        print(f"mode: {report['mode']}")
        print(f"ok: {report['ok']}")
        for error in report["errors"]:
            print(f"ERROR: {error}")
        for warning in report["warnings"]:
            print(f"WARNING: {warning}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
