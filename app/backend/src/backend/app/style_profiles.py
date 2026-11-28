"""Batch 3: Style profiles — per-column output-shape guidance for extraction.

T041 – StyleProfile JSON schema
T042 – Per-column preprocessing LLM step
T043 – Persist style profiles under style_profiles/
T044 – No-leakage baseline

Style profiles guide OUTPUT FORM only (length, tone, format, units).
They do NOT inject raw filled cells as semantic exemplars.
Proposal content must remain grounded in the current PDF evidence.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import re
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel

_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')
_WINDOWS_PATH_BUDGET = 240


def _safe_filename(name: str, max_len: int = 32) -> str:
    """Return a filename-safe version of *name* for all platforms."""
    safe = _INVALID_FILENAME_CHARS.sub("_", name)
    safe = safe.replace(" ", "_")
    safe = re.sub(r"_+", "_", safe).strip("._")
    if not safe:
        safe = "column"
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]
    if max_len <= len(digest) + 2:
        short_digest = digest[: max(4, max_len - 2)]
        return f"c_{short_digest}"[:max_len]
    if len(safe) <= max_len:
        return safe
    prefix_budget = max_len - len(digest) - 1
    truncated = safe[:prefix_budget].rstrip("._") or "column"
    return f"{truncated}_{digest}"


def _style_profile_filename_budget(profiles_dir: pathlib.Path) -> int:
    if os.name != "nt":
        return 32
    base_length = len(str(profiles_dir.resolve())) + len("\\") + len(".json")
    available = _WINDOWS_PATH_BUDGET - base_length
    return max(12, min(32, available))

from .artifacts import write_json
from .prompts import load_prompt_text


# ---------------------------------------------------------------------------
# StyleProfile schema (T041)
# ---------------------------------------------------------------------------

class StyleProfile(BaseModel):
    """Output-shape guidance derived from existing filled cells for a schema column.

    All fields guide format and presentation only.
    Raw cell values are NOT stored here (no-leakage baseline, T044).
    """

    column_name: str

    # Core shape signals
    field_type_guess: str
    """Best guess at the field type: 'numeric', 'text', 'categorical', 'boolean',
    'range', 'date', 'percentage', 'mixed', 'unknown'."""

    expected_length: str
    """Typical output length: 'single_value', 'short' (<10 words),
    'medium' (10-50 words), 'long' (>50 words)."""

    tone: str
    """Register: 'technical', 'formal', 'neutral', 'informal'."""

    detail_level: str
    """Granularity: 'high', 'medium', 'low'."""

    value_shape: str
    """Structural pattern, e.g. 'single number with unit', 'year (YYYY)',
    'percentage with symbol', 'free text', 'comma-separated list', 'range X–Y'."""

    unit_style: Optional[str] = None
    """Unit convention if applicable, e.g. 'SI units', 'imperial', '%'."""

    format_notes: Optional[str] = None
    """Any additional format observations, e.g. '2 decimal places', 'abbreviated author names'."""

    example_risk: str = "none"
    """Risk level if raw values were used as exemplars.
    'none' | 'low' | 'medium' | 'high'.
    Logged for diagnostics; raw values are NOT included."""

    generated_at: str
    source_column_count: int
    """Number of non-empty cells analyzed when producing this profile."""

    provider_mode: str = "unavailable"
    """How the profile was produced: 'live_llm', 'heuristic', 'unavailable'."""


# ---------------------------------------------------------------------------
# Default / heuristic profile (used when LLM is unavailable)
# ---------------------------------------------------------------------------

def _heuristic_profile(column_name: str, filled_values: list[str]) -> Optional[StyleProfile]:
    """Build a safe heuristic profile without LLM calls.

    Returns None when the column has no pre-filled values so empty template
    columns do not inject misleading default length/shape instructions.
    """
    n = len(filled_values)
    if n == 0:
        return None
    now = datetime.now(timezone.utc).isoformat()

    # Basic heuristic type detection
    numeric_count = sum(
        1 for v in filled_values
        if v.strip().lstrip("-+").replace(".", "", 1).replace(",", "", 1).isdigit()
    )
    is_mostly_numeric = numeric_count / n >= 0.6

    avg_len = sum(len(v) for v in filled_values) / n
    if avg_len < 20:
        expected_length = "single_value"
    elif avg_len < 100:
        expected_length = "short"
    elif avg_len < 300:
        expected_length = "medium"
    else:
        expected_length = "long"

    field_type_guess = "numeric" if is_mostly_numeric else "text"

    return StyleProfile(
        column_name=column_name,
        field_type_guess=field_type_guess,
        expected_length=expected_length,
        tone="technical",
        detail_level="medium",
        value_shape="single value" if is_mostly_numeric else "free text",
        unit_style=None,
        format_notes=None,
        example_risk="none",
        generated_at=now,
        source_column_count=n,
        provider_mode="heuristic",
    )


async def generate_style_profile(
    column_name: str,
    description: str,
    filled_values: list[str],
    provider: Optional[object] = None,
    model_id: Optional[str] = None,
    prompt_bundle_name: Optional[str] = None,
    prompt_bundle_path: Optional[str] = None,
) -> Optional[StyleProfile]:
    """Generate a deterministic zero-LLM heuristic style profile for a column.

    Returns None when no non-empty pre-filled values exist for the column.
    Raw filled_values are never persisted in StyleProfile (no-leakage).
    """
    del description, provider, model_id, prompt_bundle_name, prompt_bundle_path
    nonempty = [v.strip() for v in filled_values if v.strip()]
    return _heuristic_profile(column_name, nonempty)


# ---------------------------------------------------------------------------
# Persistence helpers (T043)
# ---------------------------------------------------------------------------

def get_style_profiles_dir(run_dir: pathlib.Path) -> pathlib.Path:
    return run_dir / "style_profiles"


def persist_style_profile(run_dir: pathlib.Path, profile: StyleProfile) -> pathlib.Path:
    """Persist a style profile as JSON under style_profiles/<column>.json.

    T043: Stored profiles contain ONLY shape/format signals, no raw cell values.
    """
    profiles_dir = get_style_profiles_dir(run_dir)
    profiles_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_filename(profile.column_name, max_len=_style_profile_filename_budget(profiles_dir))
    path = profiles_dir / f"{safe_name}.json"
    write_json(path, profile.model_dump())
    return path


def load_style_profile(run_dir: pathlib.Path, column_name: str) -> Optional[StyleProfile]:
    """Load a persisted style profile for a column."""
    safe_name = _safe_filename(column_name, max_len=_style_profile_filename_budget(get_style_profiles_dir(run_dir)))
    path = get_style_profiles_dir(run_dir) / f"{safe_name}.json"
    if path.exists():
        from .artifacts import read_json
        try:
            data = read_json(path)
            return StyleProfile.model_validate(data)
        except Exception:
            return None
    return None


def load_all_style_profiles(run_dir: pathlib.Path) -> dict[str, StyleProfile]:
    """Load all persisted style profiles for a run."""
    profiles_dir = get_style_profiles_dir(run_dir)
    if not profiles_dir.exists():
        return {}
    result = {}
    from .artifacts import read_json
    for p in profiles_dir.glob("*.json"):
        try:
            data = read_json(p)
            sp = StyleProfile.model_validate(data)
            result[sp.column_name] = sp
        except Exception:
            pass
    return result


# ---------------------------------------------------------------------------
# Run-level style-profile generation (T042)
# ---------------------------------------------------------------------------

async def run_style_profiles_stage(
    run_dir: pathlib.Path,
    df,   # pd.DataFrame
    schema: list[dict],
    provider: Optional[object] = None,
    model_id: Optional[str] = None,
    prompt_bundle_name: Optional[str] = None,
    prompt_bundle_path: Optional[str] = None,
) -> dict[str, StyleProfile]:
    """Generate and persist style profiles for all schema columns.

    Returns a mapping of column_name -> StyleProfile.
    Called from the runner before extraction.
    """
    profiles: dict[str, StyleProfile] = {}
    for col_def in schema:
        col_name = col_def.get("column_name", "")
        description = col_def.get("description", "")
        if not col_name:
            continue

        # Gather existing filled values for this column (T044: format analysis only)
        if col_name in df.columns:
            filled = [
                str(v).strip()
                for v in df[col_name].tolist()
                if str(v).strip() and str(v).strip().lower() not in {"nan", "none", ""}
            ]
        else:
            filled = []

        profile = await generate_style_profile(
            col_name,
            description,
            filled,
            provider,
            model_id,
            prompt_bundle_name=prompt_bundle_name,
            prompt_bundle_path=prompt_bundle_path,
        )
        if profile is not None:
            persist_style_profile(run_dir, profile)
            profiles[col_name] = profile

    return profiles
