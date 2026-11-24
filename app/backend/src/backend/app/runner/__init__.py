"""Staged pipeline runner package with compatibility facade and monkeypatch seams."""

from __future__ import annotations

from ..artifacts import hash_file
from ..config import check_readiness
from ..extraction import extract_cell
from ..ingest import (
    get_eligible_cells,
    load_schema,
    load_table,
    validate_metadata_columns,
    validate_schema_columns,
)
from ..matching import persist_match_artifacts, run_matching
from ..parsing import PARSED_DOCUMENT_CONTRACT_VERSION, parse_pdf
from ..provider import initialize_provider
from ..retrieval import run_retrieval_for_cell
from ..style_profiles import run_style_profiles_stage
from .cache import (
    _PARSE_CACHE_FORMAT_VERSION,
    _copy_parse_tree,
    _load_cached_parse_bundle,
    _parse_cache_key,
    _parse_runtime_fingerprint,
)
from .orchestrator import abort_run, launch_run, run_pipeline
from .state import get_initial_run_data

__all__ = [
    "abort_run",
    "check_readiness",
    "extract_cell",
    "get_eligible_cells",
    "get_initial_run_data",
    "initialize_provider",
    "launch_run",
    "load_schema",
    "load_table",
    "parse_pdf",
    "persist_match_artifacts",
    "run_matching",
    "run_pipeline",
    "run_retrieval_for_cell",
    "run_style_profiles_stage",
    "validate_metadata_columns",
    "validate_schema_columns",
]
