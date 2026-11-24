"""Tests for spreadsheet loading, schema loading, and cell eligibility."""
from __future__ import annotations

import csv
import io
import pathlib

import openpyxl
import pandas as pd
import pytest

from backend.app.ingest import (
    REQUIRED_METADATA_COLS,
    TRIVIAL_PLACEHOLDERS,
    build_eval_snapshot_dataframe,
    classify_cell_eligibility,
    get_eligible_cells,
    get_target_columns,
    is_trivial_placeholder,
    load_schema,
    load_table,
    validate_metadata_columns,
    validate_schema_columns,
    xlsx_data_start_row,
)

FIXTURE_TABLE = "../benchmark_datasets/massively_parallel_reporter_assays/table_template.csv"
FIXTURE_TABLE_CSV = "../benchmark_datasets/massively_parallel_reporter_assays/table_template.csv"
FIXTURE_SCHEMA = "../benchmark_datasets/massively_parallel_reporter_assays/schema.csv"


class TestLoadTable:
    def test_xlsx_has_required_columns(self):
        df = load_table(FIXTURE_TABLE)
        for col in ["Title", "Authors", "Publication Year"]:
            assert col in df.columns

    def test_xlsx_has_rows(self):
        df = load_table(FIXTURE_TABLE)
        assert len(df) > 0

    def test_csv_bom_safe(self):
        df = load_table(FIXTURE_TABLE_CSV)
        # BOM-safe loading: first column should not have BOM prefix
        assert "Authors" in df.columns
        assert "\ufeffAuthors" not in df.columns

    def test_csv_cp1252_fallback(self, tmp_path: pathlib.Path):
        table_path = tmp_path / "table.csv"
        table_path.write_bytes(
            "Title,Authors,Publication Year,Measurement\n"
            "Paper A,Smith,2025,10 \xb5g/mL\n".encode("cp1252")
        )

        df = load_table(str(table_path))

        assert df.loc[0, "Measurement"] == "10 \u00b5g/mL"

    def test_csv_has_rows(self):
        df = load_table(FIXTURE_TABLE_CSV)
        assert len(df) > 0

    def test_returns_dataframe(self):
        df = load_table(FIXTURE_TABLE)
        assert isinstance(df, pd.DataFrame)

    def test_all_cells_are_strings(self):
        df = load_table(FIXTURE_TABLE)
        for col in df.columns:
            for val in df[col]:
                assert isinstance(val, str), f"Non-string in column {col}: {val!r}"


class TestLoadSchema:
    def test_loads_from_csv(self):
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        assert len(schema) > 0

    def test_schema_entries_have_required_fields(self):
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        for entry in schema:
            assert "column_name" in entry
            assert "description" in entry

    def test_schema_has_metadata_columns(self):
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        col_names = {s["column_name"] for s in schema}
        assert "Title" in col_names
        assert "Authors" in col_names

    def test_schema_none_path_empty_list(self, tmp_path):
        # No schema_path and no Schema sheet in XLSX
        with pytest.raises(FileNotFoundError):
            load_schema(None, str(tmp_path / "nonexistent.xlsx"))

    def test_loads_improved_description_alias_from_csv(self, tmp_path: pathlib.Path):
        schema_path = tmp_path / "schema.csv"
        schema_path.write_text(
            "column_name,improved_description\n"
            "Species,Animal species used in the assay\n",
            encoding="utf-8",
        )

        schema = load_schema(str(schema_path), str(tmp_path / "table.xlsx"))

        assert schema == [
            {
                "column_name": "Species",
                "description": "Animal species used in the assay",
                "field_type": None,
                "allowed_values": None,
                "is_row_scope": False,
                "answer_mode": None,
            }
        ]

    def test_loads_and_validates_answer_mode_from_csv(self, tmp_path: pathlib.Path):
        schema_path = tmp_path / "schema_mode.csv"
        schema_path.write_text(
            "column_name,description,field_type,answer_mode\n"
            "Main improvement claim,Concise synthesis of mechanism,text,synthesis\n",
            encoding="utf-8",
        )
        schema = load_schema(str(schema_path), str(tmp_path / "table.csv"))
        assert schema[0]["answer_mode"] == "synthesis"

        bad_path = tmp_path / "schema_bad_mode.csv"
        bad_path.write_text(
            "column_name,description,field_type,answer_mode\n"
            "Species,Organism,text,bogus_mode\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="Unsupported schema answer_mode"):
            load_schema(str(bad_path), str(tmp_path / "table.csv"))

    def test_schema_csv_cp1252_fallback(self, tmp_path: pathlib.Path):
        schema_path = tmp_path / "schema.csv"
        schema_path.write_bytes(
            "column_name,description\nDose,Dose in \xb5g/mL\n".encode("cp1252")
        )

        schema = load_schema(str(schema_path), str(tmp_path / "table.csv"))

        assert schema[0]["description"] == "Dose in \u00b5g/mL"

    def test_loads_inline_schema_row_from_xlsx_when_no_schema_path(self, tmp_path: pathlib.Path):
        workbook_path = tmp_path / "inline.xlsx"
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        assert sheet is not None
        sheet.append(["Title", "Authors", "Publication Year", "Species", "Model system"])
        sheet.append([
            "Exact title of the publication",
            "Full author list of the paper",
            "4-digit year of publication",
            "Species of origin of the biological system being assayed",
            "Experimental system in which the assay was performed",
        ])
        sheet.append(["Paper A", "Smith", "2024", "human", "HEK293T"])
        workbook.save(workbook_path)

        schema = load_schema(None, str(workbook_path))

        assert xlsx_data_start_row(str(workbook_path)) == 3
        assert schema[0]["column_name"] == "Title"
        assert schema[0]["description"] == "Exact title of the publication"
        assert any(entry["column_name"] == "Species" for entry in schema)


class TestInlineSchemaTableLayout:
    def test_load_table_skips_inline_description_row(self, tmp_path: pathlib.Path):
        workbook_path = tmp_path / "inline.xlsx"
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        assert sheet is not None
        sheet.append(["Title", "Authors", "Publication Year", "Species"])
        sheet.append([
            "Exact title of the publication",
            "Full author list of the paper",
            "4-digit year of publication",
            "Species of origin of the biological system being assayed",
        ])
        sheet.append(["Paper A", "Smith", "2024", "human"])
        sheet.append(["Paper B", "Jones", "2023", "mouse"])
        workbook.save(workbook_path)

        df = load_table(str(workbook_path))

        assert list(df["Title"]) == ["Paper A", "Paper B"]
        assert xlsx_data_start_row(str(workbook_path)) == 3


class TestValidateMetadataColumns:
    def test_ok_with_fixture(self):
        df = load_table(FIXTURE_TABLE)
        errors = validate_metadata_columns(df)
        assert errors == []

    def test_missing_title(self):
        df = pd.DataFrame({"Authors": ["A"], "Publication Year": ["2020"]})
        errors = validate_metadata_columns(df)
        assert any("Title" in e for e in errors)

    def test_missing_authors(self):
        df = pd.DataFrame({"Title": ["T"], "Publication Year": ["2020"]})
        errors = validate_metadata_columns(df)
        assert any("Authors" in e for e in errors)

    def test_missing_publication_year(self):
        df = pd.DataFrame({"Title": ["T"], "Authors": ["A"]})
        errors = validate_metadata_columns(df)
        assert any("Publication Year" in e for e in errors)

    def test_all_missing(self):
        df = pd.DataFrame({"Other": ["x"]})
        errors = validate_metadata_columns(df)
        assert len(errors) == 3


class TestValidateSchemaColumns:
    def test_ok_with_valid_schema(self):
        schema = [
            {"column_name": "Title", "description": "Title of the paper"},
            {"column_name": "Abstract", "description": "Abstract text"},
        ]
        errors = validate_schema_columns(schema)
        assert errors == []

    def test_missing_column_name(self):
        schema = [{"column_name": "", "description": "Some description"}]
        errors = validate_schema_columns(schema)
        assert len(errors) > 0

    def test_missing_description(self):
        schema = [{"column_name": "Col", "description": ""}]
        errors = validate_schema_columns(schema)
        assert len(errors) > 0


class TestIsTrivialPlaceholder:
    def test_trivial_values(self):
        for val in ["n/a", "N/A", "tbd", "TBD", "-", "--", "unknown", "none", "?"]:
            assert is_trivial_placeholder(val), f"Expected trivial: {val!r}"

    def test_non_trivial_values(self):
        for val in ["Some value", "HEK293T", "2020", "Yes", "No"]:
            assert not is_trivial_placeholder(val), f"Expected non-trivial: {val!r}"

    def test_empty_string_not_trivial(self):
        # empty string is handled by classify_cell_eligibility separately
        assert not is_trivial_placeholder("")


class TestClassifyCellEligibility:
    def test_empty_string_eligible(self):
        assert classify_cell_eligibility("") == "eligible"

    def test_whitespace_eligible(self):
        assert classify_cell_eligibility("   ") == "eligible"

    def test_trivial_placeholder(self):
        assert classify_cell_eligibility("n/a") == "placeholder"
        assert classify_cell_eligibility("TBD") == "placeholder"

    def test_filled_not_verify_mode(self):
        assert classify_cell_eligibility("HEK293T") == "already_filled"

    def test_filled_with_verify_mode(self):
        assert classify_cell_eligibility("HEK293T", verify_mode=True) == "eligible"

    def test_placeholder_with_verify_mode(self):
        assert classify_cell_eligibility("n/a", verify_mode=True) == "placeholder"


class TestGetEligibleCells:
    def test_returns_list(self):
        df = load_table(FIXTURE_TABLE)
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        cells = get_eligible_cells(df, schema, verify_mode=False)
        assert isinstance(cells, list)

    def test_cell_structure(self):
        df = load_table(FIXTURE_TABLE)
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        cells = get_eligible_cells(df, schema, verify_mode=False)
        assert len(cells) > 0
        for cell in cells[:5]:  # check a sample
            assert "row_id" in cell
            assert "row_index" in cell
            assert "column_name" in cell
            assert "current_value" in cell
            assert "eligibility" in cell

    def test_metadata_cols_excluded(self):
        df = load_table(FIXTURE_TABLE)
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        cells = get_eligible_cells(df, schema, verify_mode=False)
        for cell in cells:
            assert cell["column_name"] not in {"Title", "Authors", "Publication Year"}

    def test_eval_mode_includes_required_metadata_columns_for_proposal_generation(self):
        df = load_table(FIXTURE_TABLE)
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)

        normal_targets = get_target_columns(df, schema, include_required_metadata=False)
        eval_targets = get_target_columns(df, schema, include_required_metadata=True)
        eval_cells = get_eligible_cells(df, schema, eval_mode=True)
        eval_cell_columns = {cell["column_name"] for cell in eval_cells}

        assert set(REQUIRED_METADATA_COLS).isdisjoint(normal_targets)
        assert set(REQUIRED_METADATA_COLS).issubset(eval_targets)
        assert set(REQUIRED_METADATA_COLS).issubset(eval_cell_columns)

    def test_verify_mode_includes_more_cells(self):
        df = load_table(FIXTURE_TABLE)
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        normal = get_eligible_cells(df, schema, verify_mode=False)
        verify = get_eligible_cells(df, schema, verify_mode=True)
        assert len(verify) >= len(normal)

    def test_row_ids_deterministic(self):
        df = load_table(FIXTURE_TABLE)
        schema = load_schema(FIXTURE_SCHEMA, FIXTURE_TABLE)
        cells1 = get_eligible_cells(df, schema, verify_mode=False)
        cells2 = get_eligible_cells(df, schema, verify_mode=False)
        ids1 = {c["row_id"] for c in cells1}
        ids2 = {c["row_id"] for c in cells2}
        assert ids1 == ids2


class TestBuildEvalSnapshotDataFrame:
    def test_regenerates_existing_join_columns(self):
        df = pd.DataFrame(
            {
                "row_id": ["stale-row-id"],
                "row_index": ["99"],
                "Title": ["Paper A"],
                "Authors": ["Smith"],
            }
        )

        snapshot = build_eval_snapshot_dataframe(df)

        assert list(snapshot.columns[:2]) == ["row_id", "row_index"]
        assert snapshot["row_id"].tolist() != ["stale-row-id"]
        assert snapshot["row_index"].tolist() == [0]
        assert snapshot.columns.tolist().count("row_id") == 1
        assert snapshot.columns.tolist().count("row_index") == 1

