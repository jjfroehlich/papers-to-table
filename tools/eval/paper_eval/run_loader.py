from __future__ import annotations
from ._security import safe_id, no_links, owned_reference

import json
from json import JSONDecodeError
from pathlib import Path
from typing import Any

from paper_eval.contracts import EvidenceItem, LoadedRun, ProposalRecord, RunMetadata
from paper_eval.errors import CliUsageError, ContractError

_REQUIRED_RUN_FILES = ("run.json", "proposals/proposals.jsonl")
_OPTIONAL_RUN_FILES = (
    "config.snapshot.json",
    "inputs/input_summary.json",
    "summaries/run_summary.json",
    "summaries/reviewer_summary.json",
)
_SIDE_CAR_EVIDENCE_FILES = ("evidence/evidence.jsonl", "evidence/evidence.json")
_PAGE_TEXT_FILES = ("evidence/page_text.json", "evidence/page_texts.json", "evidence/pages.json")
_EVAL_MODE = "eval"
_EVAL_PROVENANCE_TEXT_FIELDS = {
    "gold_source_ref": (
        ("gold_source_ref",),
        ("gold_table_source_reference",),
        ("gold_table_source_ref",),
        ("eval", "gold_source_ref"),
        ("eval", "gold_table_source_ref"),
        ("provenance", "gold_source_ref"),
        ("provenance", "gold_table_source_ref"),
        ("eval_artifacts", "gold_table", "source_reference"),
    ),
    "gold_table_hash": (
        ("gold_table_hash",),
        ("gold_table_content_hash",),
        ("gold_content_hash",),
        ("eval", "gold_table_hash"),
        ("eval", "gold_table_content_hash"),
        ("provenance", "gold_table_hash"),
        ("provenance", "gold_table_content_hash"),
        ("eval_artifacts", "gold_table", "content_hash"),
    ),
    "gold_table_snapshot_path": (
        ("gold_table_snapshot_path",),
        ("gold_snapshot_path",),
        ("eval", "gold_table_snapshot_path"),
        ("eval", "gold_snapshot_path"),
        ("provenance", "gold_table_snapshot_path"),
        ("provenance", "gold_snapshot_path"),
        ("eval_artifacts", "gold_table", "snapshot_path"),
    ),
    "masked_table_hash": (
        ("masked_table_hash",),
        ("masked_working_table_hash",),
        ("masked_table_content_hash",),
        ("eval", "masked_table_hash"),
        ("eval", "masked_working_table_hash"),
        ("provenance", "masked_table_hash"),
        ("provenance", "masked_working_table_hash"),
        ("eval_artifacts", "masked_working_table", "content_hash"),
    ),
    "masked_table_snapshot_path": (
        ("masked_table_snapshot_path",),
        ("masked_working_table_path",),
        ("masked_working_table_snapshot_path",),
        ("masked_snapshot_path",),
        ("eval", "masked_table_snapshot_path"),
        ("eval", "masked_working_table_path"),
        ("eval", "masked_working_table_snapshot_path"),
        ("provenance", "masked_table_snapshot_path"),
        ("provenance", "masked_working_table_path"),
        ("provenance", "masked_working_table_snapshot_path"),
        ("eval_artifacts", "masked_working_table", "path"),
    ),
}
_REQUIRED_EVAL_PROVENANCE_FIELDS = (
    "gold_table_hash",
    "gold_table_snapshot_path",
    "masked_table_hash",
    "masked_table_snapshot_path",
)
_SUPPORTED_RUN_ARTIFACT_SCHEMA_VERSIONS = {"main_run_bundle"}
_SUPPORTED_PROPOSAL_SCHEMA_VERSIONS = {None}
_SUPPORTED_EVIDENCE_SCHEMA_VERSIONS = {"main_evidence"}


def _normalize_optional_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(value)


def _normalize_optional_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    return dict(value)


def discover_run_directories(run_paths: list[Path], runs_root: Path | None, *, allow_empty: bool = False) -> list[Path]:
    if run_paths and runs_root is not None:
        raise CliUsageError("Use either repeated --run values or --runs-root, not both.")
    if not run_paths and runs_root is None:
        if allow_empty:
            return []
        raise CliUsageError("Provide at least one --run or --runs-root.")

    if run_paths:
        resolved = [path.resolve() for path in run_paths]
        missing = [str(path) for path in resolved if not path.exists()]
        if missing:
            raise CliUsageError(f"Run path does not exist: {', '.join(missing)}")
        not_directories = [str(path) for path in resolved if not path.is_dir()]
        if not_directories:
            raise CliUsageError(f"Run path is not a directory: {', '.join(not_directories)}")
    else:
        if not runs_root.exists():
            raise CliUsageError(f"Runs root does not exist: {runs_root}")
        if not runs_root.is_dir():
            raise CliUsageError(f"Runs root is not a directory: {runs_root}")
        resolved = sorted(
            path.resolve()
            for path in runs_root.iterdir()
            if path.is_dir() and (path / "proposals" / "proposals.jsonl").exists()
        )

    if not resolved:
        raise CliUsageError("No run directories matched the provided inputs.")
    return resolved


def load_run(run_dir: Path) -> LoadedRun:
    run_dir=no_links(run_dir)
    for item in run_dir.rglob("*"):no_links(item)
    if not run_dir.exists():
        raise ContractError(f"Run bundle directory does not exist: {run_dir}")
    if not run_dir.is_dir():
        raise ContractError(f"Run bundle path is not a directory: {run_dir}")
    missing_files = [relative_path for relative_path in _REQUIRED_RUN_FILES if not (run_dir / relative_path).exists()]
    if missing_files:
        raise ContractError(
            f"Run bundle '{run_dir}' is missing required artifact files: {', '.join(missing_files)}"
        )

    warnings = [
        f"Optional artifact file not found: {relative_path}"
        for relative_path in _OPTIONAL_RUN_FILES
        if not (run_dir / relative_path).exists()
    ]

    run_payload = _load_json(run_dir / "run.json")
    _validate_supported_schema_version(
        kind="run artifact",
        version=_required_text(run_payload.get("artifact_schema_version")),
        supported_versions=_SUPPORTED_RUN_ARTIFACT_SCHEMA_VERSIONS,
    )
    config_payload = _load_optional_json(run_dir / "config.snapshot.json")
    input_summary_payload = _load_optional_json(run_dir / "inputs" / "input_summary.json")
    run_summary_payload = _load_optional_json(run_dir / "summaries" / "run_summary.json")
    reviewer_summary_payload = _load_optional_json(run_dir / "summaries" / "reviewer_summary.json")
    parsed_page_text_by_pdf = _load_parsed_page_text_by_pdf(run_dir)
    page_text_by_pdf = {
        pdf_id: {
            page_num: entry["source_text"]
            for page_num, entry in pages.items()
            if entry.get("source_text")
        }
        for pdf_id, pages in parsed_page_text_by_pdf.items()
    }
    sidecar_evidence = _load_sidecar_evidence(run_dir, parsed_page_text_by_pdf)
    page_text_by_page = _load_page_text_by_page(run_dir, sidecar_evidence)

    metadata = _build_run_metadata(
        run_dir=run_dir,
        run_payload=run_payload,
        config_payload=config_payload,
        input_summary_payload=input_summary_payload,
        run_summary_payload=run_summary_payload,
        reviewer_summary_payload=reviewer_summary_payload,
    )
    _validate_eval_mode_provenance(
        metadata=metadata,
        run_dir=run_dir,
    )
    proposals = _load_proposals(run_dir, metadata.run_id, sidecar_evidence, parsed_page_text_by_pdf)
    return LoadedRun(
        run_dir=run_dir,
        metadata=metadata,
        proposals=proposals,
        matched_row_indices=_load_matched_row_indices(run_dir),
        page_text_by_page=page_text_by_page,
        page_text_by_pdf=page_text_by_pdf,
        contract_warnings=warnings,
    )


def _load_matched_row_indices(run_dir: Path) -> set[int] | None:
    match_results_path = run_dir / "matching" / "match_results.json"
    if not match_results_path.exists():
        return None

    payload = _load_json(match_results_path)
    if not isinstance(payload, list):
        raise ContractError(
            f"Matching artifact must be a JSON array when present: {match_results_path}"
        )

    matched_row_indices: set[int] = set()
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise ContractError(
                f"Matching artifact contains a non-object entry at {match_results_path} item {index}."
            )
        if item.get("outcome") != "matched":
            continue
        if bool(item.get("blocked", False)):
            continue
        raw_indices = item.get("matched_row_indices")
        if isinstance(raw_indices, list) and raw_indices:
            candidate_indices = raw_indices
        else:
            matched_row_index = item.get("matched_row_index")
            candidate_indices = [matched_row_index] if matched_row_index is not None else []
        for raw_idx in candidate_indices:
            if raw_idx is None:
                continue
            try:
                matched_row_indices.add(int(raw_idx))
            except (TypeError, ValueError) as exc:
                raise ContractError(
                    "Matching artifact published a non-integer matched_row_index at "
                    f"{match_results_path} item {index}."
                ) from exc
    return matched_row_indices


def _load_agent_kit_pdf_page_text(run_dir: Path, review_input: dict[str, Any]) -> dict[str, dict[int, dict[str, str]]]:
    pdfs = review_input.get("pdfs")
    if not isinstance(pdfs, list) or not pdfs:
        return {}
    page_text_by_pdf: dict[str, dict[int, dict[str, str]]] = {}
    for entry in pdfs:
        if not isinstance(entry, dict):
            continue
        pdf_id = _required_text(entry.get("pdf_id"))
        rel_path = _required_text(entry.get("path"))
        if not pdf_id or not rel_path:
            continue
        try:
            pdf_path = owned_reference(run_dir, rel_path)
        except Exception:
            continue
        if not pdf_path.exists() or not pdf_path.is_file():
            continue
        pages = _extract_pdf_page_text(pdf_path)
        if pages:
            page_text_by_pdf[pdf_id] = pages
    return page_text_by_pdf


def _extract_pdf_page_text(pdf_path: Path) -> dict[int, dict[str, str]]:
    try:
        import fitz  # type: ignore[import-not-found]
    except Exception:
        fitz = None
    if fitz is not None:
        pages: dict[int, dict[str, str]] = {}
        try:
            with fitz.open(str(pdf_path)) as doc:
                for page_index, page in enumerate(doc, start=1):
                    text = str(page.get_text("text") or "").strip()
                    if text:
                        pages[page_index] = {"source_text": text, "normalized_source_text": " ".join(text.split())}
            return pages
        except Exception:
            return {}
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]
    except Exception:
        PdfReader = None
    if PdfReader is not None:
        pages = {}
        try:
            reader = PdfReader(str(pdf_path))
            for page_index, page in enumerate(reader.pages, start=1):
                text = str(page.extract_text() or "").strip()
                if text:
                    pages[page_index] = {"source_text": text, "normalized_source_text": " ".join(text.split())}
            return pages
        except Exception:
            pass
    try:
        import pypdfium2 as pdfium  # type: ignore[import-not-found]
    except Exception:
        return {}
    pages = {}
    doc = None
    try:
        doc = pdfium.PdfDocument(str(pdf_path))
        for page_index in range(1, len(doc) + 1):
            page = doc[page_index - 1]
            textpage = page.get_textpage()
            text = str(textpage.get_text_bounded() or "").strip()
            textpage.close()
            page.close()
            if text:
                pages[page_index] = {"source_text": text, "normalized_source_text": " ".join(text.split())}
    except Exception:
        return {}
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass
    return pages


def load_agent_kit_run(run_dir: Path) -> LoadedRun:
    run_dir = no_links(run_dir)
    for item in run_dir.rglob("*"):
        no_links(item)
    if not run_dir.exists():
        raise ContractError(f"Agent-kit run directory does not exist: {run_dir}")
    if not run_dir.is_dir():
        raise ContractError(f"Agent-kit run path is not a directory: {run_dir}")

    proposals_file = run_dir / "extraction" / "proposals.jsonl"
    if not proposals_file.exists():
        raise ContractError(
            f"Agent-kit run '{run_dir}' is missing required artifact file: extraction/proposals.jsonl"
        )

    evidence_file = run_dir / "extraction" / "evidence.jsonl"
    summary_payload = _load_optional_json(run_dir / "extraction" / "extraction_summary.json")
    review_input_payload = _load_optional_json(run_dir / "extraction" / "review_input.json")
    warnings: list[str] = []
    if not evidence_file.exists():
        warnings.append("Optional artifact file not found: extraction/evidence.jsonl")

    parsed_page_text_by_pdf = _load_agent_kit_pdf_page_text(run_dir, review_input_payload)
    page_text_by_pdf = {
        pdf_id: {
            page_num: entry["source_text"]
            for page_num, entry in pages.items()
            if entry.get("source_text")
        }
        for pdf_id, pages in parsed_page_text_by_pdf.items()
    }

    sidecar_evidence: dict[str, dict[str, Any]] = {}
    if evidence_file.exists():
        with no_links(evidence_file).open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except JSONDecodeError as exc:
                    raise ContractError(f"Invalid JSON in {evidence_file}: {exc.msg}") from exc
                _validate_supported_schema_version(
                    kind="evidence artifact",
                    version=_required_text(payload.get("evidence_schema_version")),
                    supported_versions=_SUPPORTED_EVIDENCE_SCHEMA_VERSIONS,
                )
                _enrich_evidence_payload_with_source_text(payload, parsed_page_text_by_pdf)
                evidence_id = _required_text(payload.get("evidence_id") or payload.get("id"))
                if evidence_id:
                    sidecar_evidence[evidence_id] = payload

    run_id = (
        _required_text(summary_payload.get("run_id"))
        or _required_text(review_input_payload.get("run_id"))
        or run_dir.name
    )
    safe_id(run_id)

    proposals = _load_proposals(
        run_dir,
        run_id,
        sidecar_evidence,
        parsed_page_text_by_pdf,
        proposal_path=proposals_file,
    )
    metadata = RunMetadata(
        run_id=run_id,
        run_dir=run_dir,
        artifact_schema_version="agent_kit_run_bundle",
        run_mode="agent_kit",
        extras={
            "extraction_summary": summary_payload,
            "review_input_present": bool(review_input_payload),
        },
    )
    return LoadedRun(
        run_dir=run_dir,
        metadata=metadata,
        proposals=proposals,
        page_text_by_pdf=page_text_by_pdf,
        contract_warnings=warnings,
    )


def _load_proposals(
    run_dir: Path,
    default_run_id: str,
    sidecar_evidence: dict[str, dict[str, Any]],
    parsed_page_text_by_pdf: dict[str, dict[int, dict[str, str]]],
    *,
    proposal_path: Path | None = None,
) -> list[ProposalRecord]:
    proposal_path = proposal_path or (run_dir / "proposals" / "proposals.jsonl")
    proposals: list[ProposalRecord] = []
    with no_links(proposal_path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except JSONDecodeError as exc:
                raise ContractError(
                    f"Invalid JSON in {proposal_path} line {line_number}: {exc.msg}"
                ) from exc
            missing_fields = [
                field_name
                for field_name in ("row_id", "column_name", "cell_id")
                if not _required_text(payload.get(field_name))
            ]
            if missing_fields:
                raise ContractError(
                    "Proposal record is missing required stable join fields "
                    f"{', '.join(missing_fields)} in {proposal_path} line {line_number}."
                )
            run_id = _required_text(payload.get("run_id")) or default_run_id
            missing_semantic_fields = [
                field_name
                for field_name in ("proposal_status", "evidence_status", "review_bucket", "reason_codes")
                if payload.get(field_name) in (None, "")
            ]
            if missing_semantic_fields:
                raise ContractError(
                    "Proposal record is missing canonical semantic fields "
                    f"{', '.join(missing_semantic_fields)} in {proposal_path} line {line_number}."
                )
            proposals.append(
                ProposalRecord(
                    run_id=run_id,
                    row_id=_required_text(payload.get("row_id")),
                    column_name=_required_text(payload.get("column_name")),
                    cell_id=_required_text(payload.get("cell_id")),
                    proposed_value=payload.get("proposed_value"),
                    pdf_id=_required_text(payload.get("pdf_id")),
                    proposal_status=_required_text(payload.get("proposal_status")),
                    evidence_status=_required_text(payload.get("evidence_status")),
                    review_bucket=_required_text(payload.get("review_bucket")),
                    reason_codes=[str(item) for item in _normalize_optional_list(payload.get("reason_codes"))],
                    field_type=_required_text(payload.get("field_type")),
                    allowed_values=_normalize_optional_list(payload.get("allowed_values")),
                    numeric_value_form=_required_text(payload.get("numeric_value_form")),
                    scoring_policy=_required_text(payload.get("scoring_policy")),
                    aliases=_normalize_optional_dict(payload.get("aliases")),
                    evidence_items=_extract_evidence_items(payload, sidecar_evidence, parsed_page_text_by_pdf),
                    row_index=_optional_int(payload.get("row_index")),
                    extraction_lane=_required_text(payload.get("extraction_lane")),
                    failure_attribution=_required_text(payload.get("failure_attribution")),
                    fallback_reasons=[
                        str(item)
                        for item in _normalize_optional_list(payload.get("fallback_reasons"))
                        if str(item).strip()
                    ],
                    metadata_diagnostics=_normalize_optional_dict(payload.get("metadata_diagnostics")),
                    style_profile_mode=_required_text(payload.get("style_profile_mode")),
                    raw=payload,
                )
            )
    return proposals


def _build_run_metadata(
    *,
    run_dir: Path,
    run_payload: dict[str, Any],
    config_payload: dict[str, Any],
    input_summary_payload: dict[str, Any],
    run_summary_payload: dict[str, Any],
    reviewer_summary_payload: dict[str, Any],
) -> RunMetadata:
    run_id = (
        _required_text(run_payload.get("run_id"))
        or _required_text(run_summary_payload.get("run_id"))
        or run_dir.name
    )
    safe_id(run_id)
    eval_provenance = {
        field_name: _first_present(
            run_payload,
            config_payload,
            input_summary_payload,
            run_summary_payload,
            reviewer_summary_payload,
            keys=key_paths,
        )
        for field_name, key_paths in _EVAL_PROVENANCE_TEXT_FIELDS.items()
    }
    return RunMetadata(
        run_id=run_id,
        run_dir=run_dir,
        artifact_schema_version=_required_text(run_payload.get("artifact_schema_version")),
        run_mode=_first_present(
            run_payload,
            config_payload,
            keys=(("run_mode",), ("mode",)),
        ),
        provider_token=_first_present(
            run_payload,
            config_payload,
            keys=(("provider_token",), ("provider", "token")),
        ),
        text_model_id=_first_present(
            run_payload,
            config_payload,
            keys=(
                ("provider_text_model_id",),
                ("text_model_id",),
                ("model_id",),
                ("provider", "text_model_id"),
                ("provider", "model_id"),
                ("model", "id"),
            ),
        ),
        text_model_quantization=_first_present(
            run_payload,
            run_summary_payload,
            reviewer_summary_payload,
            config_payload,
            keys=(
                ("provider_text_model_quantization",),
                ("text_model_quantization",),
            ),
        ),
        text_model_file=_first_present(
            run_payload,
            run_summary_payload,
            reviewer_summary_payload,
            config_payload,
            keys=(
                ("provider_text_model_file",),
                ("text_model_file",),
            ),
        ),
        text_model_params=_first_present(
            run_payload,
            run_summary_payload,
            reviewer_summary_payload,
            config_payload,
            keys=(
                ("provider_text_model_params",),
                ("text_model_params",),
            ),
        ),
        text_model_size_bytes=_first_present_int(
            run_payload,
            run_summary_payload,
            reviewer_summary_payload,
            config_payload,
            keys=(
                ("provider_text_model_size_bytes",),
                ("text_model_size_bytes",),
            ),
        ),
        vision_model_id=_first_present(
            run_payload,
            config_payload,
            keys=(
                ("provider_vision_model_id",),
                ("vision_model_id",),
                ("provider", "vision_model_id"),
                ("vision_model", "id"),
            ),
        ),
        vision_model_quantization=_first_present(
            run_payload,
            run_summary_payload,
            reviewer_summary_payload,
            config_payload,
            keys=(
                ("provider_vision_model_quantization",),
                ("vision_model_quantization",),
            ),
        ),
        parser_identity=_first_present(
            run_payload,
            config_payload,
            keys=(("parser_identity",), ("parser", "identity"), ("parser", "name")),
        ),
        parser_version=_first_present(
            run_payload,
            config_payload,
            keys=(("parser_version",), ("parser", "version")),
        ),
        prompt_version=_first_present(
            run_payload,
            config_payload,
            keys=(("prompt_version",), ("prompt", "version"), ("prompt", "id")),
        ),
        prompt_hash=_first_present(
            run_payload,
            config_payload,
            keys=(("prompt_hash",), ("prompt", "hash")),
        ),
        schema_hash=_first_present(
            run_payload,
            config_payload,
            keys=(("schema_hash",), ("schema", "hash")),
        ),
        schema_version=_first_present(
            run_payload,
            config_payload,
            keys=(("schema_version",), ("schema", "version")),
        ),
        config_hash=_first_present(
            run_payload,
            config_payload,
            keys=(("config_hash",), ("config", "hash")),
        ),
        page_count=_first_present_int(
            run_payload,
            config_payload,
            input_summary_payload,
            run_summary_payload,
            reviewer_summary_payload,
            keys=(("page_count",), ("total_pages",), ("num_pages",), ("document", "page_count")),
        ),
        gold_source_ref=eval_provenance["gold_source_ref"],
        gold_table_hash=eval_provenance["gold_table_hash"],
        gold_table_snapshot_path=eval_provenance["gold_table_snapshot_path"],
        masked_table_hash=eval_provenance["masked_table_hash"],
        masked_table_snapshot_path=eval_provenance["masked_table_snapshot_path"],
        structured_output_mode=_first_present(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("structured_output_mode",),),
        ),
        structured_output_reason=_first_present(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("structured_output_reason",),),
        ),
        structured_output_fallback_used=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("structured_output_fallback_used",),),
        ),
        prompt_only_degraded_mode_used=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("prompt_only_degraded_mode_used",),),
        ),
        parse_repair_used=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("parse_repair_used",),),
        ),
        extraction_contract_valid=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("extraction_contract_valid",),),
        ),
        extraction_contract_warnings=_first_present_list(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("extraction_contract_warnings",),),
        ),
        retrieval_mode=_first_present(
            reviewer_summary_payload,
            run_payload,
            input_summary_payload,
            run_summary_payload,
            keys=(("retrieval_mode",),),
        ),
        retrieval_top_k=_first_present_int(
            reviewer_summary_payload,
            run_payload,
            input_summary_payload,
            run_summary_payload,
            keys=(("retrieval_top_k",), ("retrieval_provenance", "top_k")),
        ),
        recall_rescue_enabled=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            input_summary_payload,
            run_summary_payload,
            keys=(("recall_rescue_enabled",), ("retrieval_provenance", "recall_rescue_enabled")),
        ),
        whole_document_mode=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            input_summary_payload,
            run_summary_payload,
            keys=(("whole_document_mode",), ("retrieval_provenance", "whole_document_mode")),
        ),
        recall_rescue_used=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("recall_rescue_used",), ("retrieval_provenance", "recall_rescue_used")),
        ),
        whole_document_used=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("retrieval_provenance", "whole_document_used"),),
        ),
        style_profile_mode=_first_present(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("style_profile_mode",),),
        ),
        style_profile_source=_first_present(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("style_profile_source",),),
        ),
        style_profile_benchmark_safe=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("style_profile_benchmark_safe",),),
        ),
        parser_cache_enabled=_first_present_bool(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("parser_cache_enabled",),),
        ),
        parse_cache_hit_count=_first_present_int(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("parse_cache_hit_count",),),
        ),
        parse_cache_miss_count=_first_present_int(
            reviewer_summary_payload,
            run_payload,
            run_summary_payload,
            keys=(("parse_cache_miss_count",),),
        ),
        run_duration_seconds=_load_run_duration_seconds(
            run_dir=run_dir,
            run_payload=run_payload,
            run_summary_payload=run_summary_payload,
        ),
        extras={
            "run": run_payload,
            "config_snapshot": config_payload,
            "input_summary": input_summary_payload,
            "run_summary": run_summary_payload,
            "reviewer_summary": reviewer_summary_payload,
        },
    )


def _load_run_duration_seconds(
    *,
    run_dir: Path,
    run_payload: dict[str, Any],
    run_summary_payload: dict[str, Any],
) -> float | None:
    stats_payloads: list[dict[str, Any]] = []
    for rel_path in ("diagnostics/run_stats.json", "run_stats.json"):
        loaded = _load_optional_json(run_dir / rel_path)
        if isinstance(loaded, dict) and loaded:
            stats_payloads.append(loaded)
    for payload in (*stats_payloads, run_summary_payload, run_payload):
        if not isinstance(payload, dict):
            continue
        timings = payload.get("timings")
        if isinstance(timings, dict):
            total_ms = timings.get("total_ms")
            if isinstance(total_ms, (int, float)) and not isinstance(total_ms, bool) and total_ms > 0:
                return float(total_ms) / 1000.0
        for key in ("duration_seconds", "runtime_seconds", "total_runtime_seconds"):
            raw = payload.get(key)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
                return float(raw)
        total_ms = payload.get("total_ms")
        if isinstance(total_ms, (int, float)) and not isinstance(total_ms, bool) and total_ms > 0:
            return float(total_ms) / 1000.0
    return None


def _validate_eval_mode_provenance(*, metadata: RunMetadata, run_dir: Path) -> None:
    if _normalize_run_mode(metadata.run_mode) != _EVAL_MODE:
        return

    missing_fields = [
        field_name
        for field_name in _REQUIRED_EVAL_PROVENANCE_FIELDS
        if not _required_text(getattr(metadata, field_name))
    ]
    if missing_fields:
        raise ContractError(
            "Eval-mode run bundles must publish provenance fields for reproducibility. "
            f"Missing fields for run '{metadata.run_id}': {', '.join(missing_fields)}."
        )

    for field_name in ("gold_table_snapshot_path", "masked_table_snapshot_path"):
        path_text = _required_text(getattr(metadata, field_name))
        if path_text is None:
            continue
        path = owned_reference(run_dir,path_text)
        if not path.exists():
            raise ContractError(
                f"Eval-mode run '{metadata.run_id}' references missing provenance artifact "
                f"'{field_name}': {path_text}"
            )


def _first_present(*payloads: dict[str, Any], keys: tuple[tuple[str, ...], ...]) -> str | None:
    for payload in payloads:
        for key_path in keys:
            value = _required_text(_lookup(payload, key_path))
            if value:
                return value
    return None


def _first_present_int(*payloads: dict[str, Any], keys: tuple[tuple[str, ...], ...]) -> int | None:
    for payload in payloads:
        for key_path in keys:
            value = _lookup(payload, key_path)
            if value is None or value == "":
                continue
            return int(value)
    return None


def _first_present_bool(*payloads: dict[str, Any], keys: tuple[tuple[str, ...], ...]) -> bool | None:
    for payload in payloads:
        for key_path in keys:
            value = _lookup(payload, key_path)
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
                return value.strip().lower() == "true"
    return None


def _first_present_list(*payloads: dict[str, Any], keys: tuple[tuple[str, ...], ...]) -> list[str]:
    for payload in payloads:
        for key_path in keys:
            value = _lookup(payload, key_path)
            if isinstance(value, list):
                return [str(item) for item in value if str(item).strip()]
    return []


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(no_links(path).read_text(encoding="utf-8"))
    except JSONDecodeError as exc:
        raise ContractError(f"Invalid JSON in {path}: {exc.msg}") from exc


def _load_optional_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return _load_json(path)


def _load_sidecar_evidence(
    run_dir: Path,
    parsed_page_text_by_pdf: dict[str, dict[int, dict[str, str]]],
) -> dict[str, dict[str, Any]]:
    evidence_by_id = _load_evidence_records(run_dir)
    for payload in evidence_by_id.values():
        _validate_supported_schema_version(
            kind="evidence artifact",
            version=_required_text(payload.get("evidence_schema_version")),
            supported_versions=_SUPPORTED_EVIDENCE_SCHEMA_VERSIONS,
        )
        _enrich_evidence_payload_with_source_text(payload, parsed_page_text_by_pdf)
    return evidence_by_id


def _load_page_text_by_page(
    run_dir: Path,
    sidecar_evidence: dict[str, dict[str, Any]],
) -> dict[int, str]:
    for payload in sidecar_evidence.values():
        page = _optional_int(payload.get("page"))
        text = _required_text(payload.get("page_text") or payload.get("page_content") or payload.get("source_text"))
        if page is not None and text:
            page_text_by_page = {page: text}
            for evidence_payload in sidecar_evidence.values():
                evidence_page = _optional_int(evidence_payload.get("page"))
                evidence_text = _required_text(
                    evidence_payload.get("page_text")
                    or evidence_payload.get("page_content")
                    or evidence_payload.get("source_text")
                )
                if evidence_page is not None and evidence_text:
                    page_text_by_page[evidence_page] = evidence_text
            return page_text_by_page

    for relative_path in _PAGE_TEXT_FILES:
        path = run_dir / relative_path
        if not path.exists():
            continue
        if path.suffix == ".json":
            payload = _load_json(path)
            return _page_text_mapping_from_payload(payload)
    return {}


def _extract_evidence_items(
    payload: dict[str, Any],
    sidecar_evidence: dict[str, dict[str, Any]],
    parsed_page_text_by_pdf: dict[str, dict[int, dict[str, str]]],
) -> list[EvidenceItem]:
    records: list[dict[str, Any]] = []
    embedded = payload.get("evidence") or payload.get("evidence_items")
    if isinstance(embedded, list):
        for item in embedded:
            if not isinstance(item, dict):
                continue
            copied = dict(item)
            _enrich_evidence_payload_with_source_text(
                copied,
                parsed_page_text_by_pdf,
                proposal_pdf_id=_required_text(payload.get("pdf_id")),
            )
            records.append(copied)

    for evidence_id in _top_level_evidence_ids(payload):
        evidence_payload = sidecar_evidence.get(str(evidence_id))
        if evidence_payload and all(
            _required_text(record.get("evidence_id") or record.get("id")) != str(evidence_id)
            for record in records
        ):
            records.append(evidence_payload)

    evidence_items: list[EvidenceItem] = []
    for record in records:
        evidence_items.append(
            EvidenceItem(
                page=_optional_int(record.get("page") or record.get("page_number")),
                quote_text=_required_text(record.get("quote_text") or record.get("quote")),
                evidence_id=_required_text(record.get("evidence_id") or record.get("id")),
                raw=record,
            )
        )
    return evidence_items


def _top_level_evidence_ids(payload: dict[str, Any]) -> list[str]:
    ordered: list[str] = []
    for key in ("primary_evidence_id", "evidence_ids", "ordered_supporting_evidence_ids"):
        value = payload.get(key)
        if isinstance(value, str):
            candidates = [value]
        elif isinstance(value, list):
            candidates = [str(item) for item in value]
        else:
            candidates = []
        for candidate in candidates:
            candidate = candidate.strip()
            if candidate and candidate not in ordered:
                ordered.append(candidate)
    return ordered


def _load_evidence_records(run_dir: Path) -> dict[str, dict[str, Any]]:
    evidence_by_id: dict[str, dict[str, Any]] = {}
    for relative_path in _SIDE_CAR_EVIDENCE_FILES:
        path = run_dir / relative_path
        if not path.exists():
            continue
        if path.suffix == ".json":
            payload = _load_json(path)
            if isinstance(payload, list):
                for item in payload:
                    evidence_id = _required_text(item.get("evidence_id") or item.get("id"))
                    if evidence_id:
                        evidence_by_id[evidence_id] = item
        elif path.suffix == ".jsonl":
            with no_links(path).open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        payload = json.loads(line)
                    except JSONDecodeError as exc:
                        raise ContractError(f"Invalid JSON in {path}: {exc.msg}") from exc
                    evidence_id = _required_text(payload.get("evidence_id") or payload.get("id"))
                    if evidence_id:
                        evidence_by_id[evidence_id] = payload

    evidence_dir = run_dir / "evidence"
    if evidence_dir.exists():
        for path in sorted(evidence_dir.glob("*.json")):
            if path.name in {"evidence.json", "page_text.json", "page_texts.json", "pages.json"}:
                continue
            payload = _load_json(path)
            if not isinstance(payload, dict):
                continue
            evidence_id = _required_text(payload.get("evidence_id") or payload.get("id"))
            if evidence_id:
                evidence_by_id[evidence_id] = payload
    return evidence_by_id


def _load_parsed_page_text_by_pdf(run_dir: Path) -> dict[str, dict[int, dict[str, str]]]:
    parsed_root = run_dir / "parsed"
    page_text_by_pdf: dict[str, dict[int, dict[str, str]]] = {}
    if not parsed_root.exists():
        return page_text_by_pdf
    for pdf_dir in sorted(path for path in parsed_root.iterdir() if path.is_dir()):
        page_text: dict[int, dict[str, str]] = {}
        page_text_path = pdf_dir / "page_text.json"
        if page_text_path.exists():
            payload = _load_json(page_text_path)
            for key, value in payload.items():
                page_number = _optional_int(key)
                text = _required_text(value)
                if page_number is not None and text:
                    page_text[page_number] = {
                        "source_text": text,
                        "normalized_source_text": text,
                    }
        parsed_document_path = pdf_dir / "parsed_document.json"
        if parsed_document_path.exists():
            payload = _load_json(parsed_document_path)
            blocks = payload.get("blocks") if isinstance(payload, dict) else None
            if isinstance(blocks, list):
                for block in blocks:
                    if not isinstance(block, dict):
                        continue
                    page_number = _optional_int(block.get("page_number"))
                    raw_text = _required_text(block.get("text"))
                    normalized_text = _required_text(block.get("normalized_text"))
                    if page_number is None:
                        continue
                    page_entry = page_text.setdefault(page_number, {"source_text": "", "normalized_source_text": ""})
                    if raw_text:
                        page_entry["source_text"] = "\n".join(filter(None, [page_entry.get("source_text", ""), raw_text])).strip()
                    if normalized_text:
                        page_entry["normalized_source_text"] = " ".join(filter(None, [page_entry.get("normalized_source_text", ""), normalized_text])).strip()
        if page_text:
            page_text_by_pdf[pdf_dir.name] = page_text
    return page_text_by_pdf


def _enrich_evidence_payload_with_source_text(
    payload: dict[str, Any],
    parsed_page_text_by_pdf: dict[str, dict[int, dict[str, str]]],
    proposal_pdf_id: str | None = None,
) -> None:
    page_number = _optional_int(payload.get("page") or payload.get("page_number"))
    if page_number is None:
        return
    pdf_id = _required_text(payload.get("pdf_id")) or proposal_pdf_id
    if pdf_id is None:
        return
    if not _required_text(payload.get("pdf_id")):
        payload["pdf_id"] = pdf_id
    page_entry = parsed_page_text_by_pdf.get(pdf_id, {}).get(page_number)
    if not page_entry:
        return
    if not _required_text(payload.get("page_text")):
        payload["page_text"] = page_entry.get("source_text")
    if not _required_text(payload.get("source_text")):
        payload["source_text"] = page_entry.get("source_text")
    if not _required_text(payload.get("normalized_source_text")):
        payload["normalized_source_text"] = page_entry.get("normalized_source_text")


def _validate_supported_schema_version(
    *,
    kind: str,
    version: str | None,
    supported_versions: set[str | None],
) -> None:
    if version in supported_versions:
        return
    supported_values = sorted(item for item in supported_versions if item is not None)
    supported_text = ", ".join(supported_values)
    label = "version" if len(supported_values) == 1 else "versions"
    version_text = version if version is not None else "<missing>"
    raise ContractError(
        f"Unsupported {kind} version: {version_text}. Supported {label}: {supported_text}."
    )


def _page_text_mapping_from_payload(payload: Any) -> dict[int, str]:
    if isinstance(payload, dict):
        if all(_optional_int(key) is not None for key in payload.keys()):
            return {
                int(key): text
                for key, value in payload.items()
                if (text := _required_text(value)) is not None
            }
        if isinstance(payload.get("pages"), list):
            return _page_text_mapping_from_payload(payload["pages"])
    if isinstance(payload, list):
        mapping: dict[int, str] = {}
        for item in payload:
            if not isinstance(item, dict):
                continue
            page = _optional_int(item.get("page") or item.get("page_number"))
            text = _required_text(item.get("text") or item.get("page_text") or item.get("content"))
            if page is not None and text:
                mapping[page] = text
        return mapping
    return {}


def _lookup(payload: dict[str, Any], key_path: tuple[str, ...]) -> Any:
    current: Any = payload
    for key in key_path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _required_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _normalize_run_mode(value: Any) -> str:
    return _required_text(value).casefold() if _required_text(value) else ""
