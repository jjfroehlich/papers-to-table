"""Parse-cache fingerprinting, bundle asset validation, and cache load/store."""

from __future__ import annotations

import os
import pathlib
import platform
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version as package_version

from ..artifacts import hash_file, hash_json_data, read_json, write_json
from ..config import RunConfig
from ..parsing import (
    PARSED_DOCUMENT_CONTRACT_VERSION,
    PARSER_DIAGNOSTICS_CONTRACT_VERSION,
    ParsedDocument,
    ParserDiagnostics,
    get_parsed_dir,
    get_parsed_dir_from_base,
)

_PARSE_CACHE_FORMAT_VERSION = "parse_cache.v3"


def _relative_run_path(run_dir: pathlib.Path, artifact_path: pathlib.Path) -> str:
    return str(artifact_path.resolve().relative_to(run_dir.resolve())).replace("\\", "/")


def _default_parse_cache_dir(config: RunConfig) -> pathlib.Path:
    explicit = config.parser.cache_dir
    if isinstance(explicit, str) and explicit.strip():
        return pathlib.Path(explicit).resolve()
    default_dir = pathlib.Path(config.pdf_dir).resolve() / ".extract_structured_parse_cache"
    if os.name == "nt" and len(str(default_dir)) > 140:
        return pathlib.Path(tempfile.gettempdir()).resolve() / "p2t_parse_cache"
    return default_dir




def _installed_package_version(package_name: str) -> str | None:
    try:
        return package_version(package_name)
    except PackageNotFoundError:
        return None


def _parse_runtime_fingerprint(config: RunConfig) -> dict[str, object]:
    package_names = {"pypdfium2"}
    if config.parser.backend == "docling" or bool(config.parser.allow_basic_fallback):
        package_names.add("docling")
    if bool(config.parser.ocr_enabled):
        package_names.add("ocrmypdf")
    return {
        "python_version": platform.python_version(),
        "package_versions": {
            package_name: _installed_package_version(package_name)
            for package_name in sorted(package_names)
        },
    }


def _parse_cache_key(config: RunConfig, pdf_path: str) -> str:
    facade = sys.modules.get("backend.app.runner")
    _hash_file = getattr(facade, "hash_file", hash_file) if facade is not None else hash_file
    _cache_format_version = (
        getattr(facade, "_PARSE_CACHE_FORMAT_VERSION", _PARSE_CACHE_FORMAT_VERSION)
        if facade is not None
        else _PARSE_CACHE_FORMAT_VERSION
    )
    _parsed_doc_version = (
        getattr(facade, "PARSED_DOCUMENT_CONTRACT_VERSION", PARSED_DOCUMENT_CONTRACT_VERSION)
        if facade is not None
        else PARSED_DOCUMENT_CONTRACT_VERSION
    )
    _runtime_fp = (
        getattr(facade, "_parse_runtime_fingerprint", _parse_runtime_fingerprint)
        if facade is not None
        else _parse_runtime_fingerprint
    )
    payload = {
        "pdf_hash": _hash_file(pdf_path),
        "parse_cache_format_version": _cache_format_version,
        "parsed_document_contract_version": _parsed_doc_version,
        "parser_diagnostics_contract_version": PARSER_DIAGNOSTICS_CONTRACT_VERSION,
        "parse_runtime_fingerprint": _runtime_fp(config),
        "parser_backend": config.parser.backend,
        "allow_basic_fallback": bool(config.parser.allow_basic_fallback),
        "ocr_enabled": bool(config.parser.ocr_enabled),
        "ocr_language": config.parser.ocr_language,
        "page_render_scale": 1.0,
    }
    return hash_json_data(payload)


def _parse_cache_paths(cache_root: pathlib.Path, cache_key: str) -> tuple[pathlib.Path, pathlib.Path]:
    entry_dir = cache_root / cache_key
    parsed_dir = entry_dir / "parsed"
    return entry_dir, parsed_dir


def _cached_artifact_exists(run_dir: pathlib.Path, artifact_path: object) -> bool:
    if not isinstance(artifact_path, str) or not artifact_path:
        return False
    from .._security import owned_reference
    return owned_reference(run_dir,artifact_path).exists()


def _validate_cached_parse_bundle_assets(doc: dict, run_dir: pathlib.Path) -> str | None:
    for figure in doc.get("figures", []) if isinstance(doc.get("figures"), list) else []:
        if not isinstance(figure, dict):
            continue
        crop_path = figure.get("crop_path")
        full_page_path = figure.get("full_page_path")
        if crop_path and not _cached_artifact_exists(run_dir, crop_path) and not _cached_artifact_exists(run_dir, full_page_path):
            return "missing_figure_assets"
    return None


def _copy_parse_tree(source, target):
    """Validate a complete cache tree before copying; never erase an existing run."""
    from .._security import no_links, check_output_write, _atomic_bytes, open_read, output_budget, check_limit, ResourceLimits
    source=no_links(source);target=no_links(target)
    if target.exists():raise ValueError('Existing parsed/cache output preserved; use a new destination')
    files=[];total=0
    policy=output_budget.get();limits=policy[1] if policy else ResourceLimits()
    for item in source.rglob('*'):
        item=no_links(item)
        if item.is_file():
            total+=item.stat().st_size;check_limit(limits,'output_bytes',total)
            files.append((item,item.relative_to(source)))
    if policy and target.is_relative_to(no_links(policy[0])):check_output_write(target,total)
    target.mkdir(parents=True,exist_ok=False)
    token=output_budget.set((target,limits))
    try:
        for item,relative in files:
            from .._security import copy_file
            copy_file(item,target/relative)
    except BaseException:
        shutil.rmtree(target)  # Only the destination created by this call.
        raise
    finally:output_budget.reset(token)


def _load_cached_parse_bundle(
    *,
    cache_root: pathlib.Path,
    cache_key: str,
    run_dir: pathlib.Path,
    pdf_id: str,
) -> tuple[dict | None, dict | None, list[str], str | None] | None:
    entry_dir, parsed_dir = _parse_cache_paths(cache_root, cache_key)
    source_dir = get_parsed_dir_from_base(parsed_dir, pdf_id)
    parsed_document_path = source_dir / "parsed_document.json"
    diagnostics_path = source_dir / "diagnostics.json"
    if not parsed_document_path.exists() or not diagnostics_path.exists():
        return None
    target_dir = get_parsed_dir(run_dir, pdf_id)
    _copy_parse_tree(source_dir, target_dir)
    doc = read_json(target_dir / "parsed_document.json")
    diagnostics = read_json(target_dir / "diagnostics.json")
    rejection_reason = _validate_cached_parse_bundle_assets(doc, run_dir)
    if rejection_reason is not None:
        shutil.rmtree(target_dir, ignore_errors=True)
        return None, None, [], rejection_reason
    pages_dir = target_dir / "pages"
    page_paths = [
        _relative_run_path(run_dir, path)
        for path in sorted(pages_dir.glob("page_*.png"))
    ]
    return doc, diagnostics, page_paths, None


def _store_parse_bundle_in_cache(
    *,
    cache_root: pathlib.Path,
    cache_key: str,
    run_dir: pathlib.Path,
    pdf_id: str,
) -> None:
    entry_dir, parsed_dir = _parse_cache_paths(cache_root, cache_key)
    source_dir = get_parsed_dir(run_dir, pdf_id)
    if not source_dir.exists():
        return
    parsed_dir.mkdir(parents=True, exist_ok=True)
    target_dir = get_parsed_dir_from_base(parsed_dir, pdf_id)
    _copy_parse_tree(source_dir, target_dir)


