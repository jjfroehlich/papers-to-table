"""Chunk-type count helpers and unmatched-PDF row materialization."""

from __future__ import annotations

from typing import Optional

import pandas as pd

from ..ids import generate_row_id, row_id_for_run
from ..matching import MatchResult
from ..schemas import MatchOutcome

_RETRIEVAL_CHUNK_TYPES = (
    "paragraph",
    "section",
    "caption",
    "figure",
    "table_region",
    "abstract",
    "list_item",
)


def _empty_chunk_type_counts() -> dict[str, int]:
    return {chunk_type: 0 for chunk_type in _RETRIEVAL_CHUNK_TYPES}


def _normalized_chunk_type_counts(raw_counts: Optional[dict[str, object]]) -> dict[str, int]:
    counts = _empty_chunk_type_counts()
    if not isinstance(raw_counts, dict):
        return counts
    for key, value in raw_counts.items():
        counts[str(key)] = int(value or 0)
    return counts


def _accumulate_chunk_type_counts(total: dict[str, int], counts: dict[str, int]) -> dict[str, int]:
    merged = dict(total)
    for key, value in counts.items():
        merged[key] = int(merged.get(key, 0) or 0) + int(value or 0)
    return merged




def _metadata_value(metadata: dict[str, object], key: str) -> str:
    value = metadata.get(key)
    if value is None:
        return ""
    if key == "authors" and isinstance(value, list):
        return "; ".join(str(item).strip() for item in value if str(item).strip())
    return str(value).strip()


def _row_from_paper_metadata(df: pd.DataFrame, result: MatchResult) -> dict[str, str]:
    metadata = result.extracted_metadata if isinstance(result.extracted_metadata, dict) else {}
    row = {str(column): "" for column in df.columns}
    if "Title" in row:
        row["Title"] = _metadata_value(metadata, "title") or result.pdf_id
    if "Authors" in row:
        row["Authors"] = _metadata_value(metadata, "authors")
    if "Publication Year" in row:
        row["Publication Year"] = _metadata_value(metadata, "year")
    if "DOI" in row:
        row["DOI"] = _metadata_value(metadata, "doi")
    return row


def _materialize_unmatched_pdf_rows(
    df: pd.DataFrame,
    eligible: list[dict],
    match_results: list[MatchResult],
    schema: list[dict],
) -> tuple[pd.DataFrame, list[dict], list[MatchResult], list[str], list[tuple[int, dict[str, str]]]]:
    augmented_df = df.copy(deep=True)
    augmented_eligible = list(eligible)
    augmented_matches: list[MatchResult] = []
    added_pdf_ids: list[str] = []
    added_rows: list[tuple[int, dict[str, str]]] = []
    target_columns = [
        column.get("column_name")
        for column in schema
        if column.get("column_name") in augmented_df.columns
        and column.get("column_name") not in {"Title", "Authors", "Publication Year"}
    ]

    for result in match_results:
        if result.outcome != MatchOutcome.unmatched:
            augmented_matches.append(result)
            continue

        new_index = len(augmented_df.index)
        row = _row_from_paper_metadata(augmented_df, result)
        augmented_df.loc[new_index] = row
        added_pdf_ids.append(result.pdf_id)
        added_rows.append((new_index, row))
        for column_name in target_columns:
            augmented_eligible.append(
                {
                    "row_index": int(new_index),
                    "column_name": column_name,
                    "current_value": "",
                    "eligibility": "eligible",
                }
            )
        augmented_matches.append(
            result.model_copy(
                update={
                    "outcome": MatchOutcome.matched,
                    "matched_row_index": int(new_index),
                    "matched_row_title": row.get("Title") or result.pdf_id,
                    "blocked": False,
                    "blocked_reason": None,
                    "staged_new_row": True,
                    "reasoning": (
                        result.reasoning
                        + " A new table row was created from extracted paper metadata for proposal generation."
                    ),
                }
            )
        )

    return augmented_df, augmented_eligible, augmented_matches, added_pdf_ids, added_rows


