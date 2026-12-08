import unittest

from paper_eval.compare_structured import compare_multi_value
from paper_eval.normalize import (
    is_empty_value,
    normalize_boolean,
    normalize_categorical,
    normalize_deterministic_text,
    normalize_numeric,
)


class NormalizeTests(unittest.TestCase):
    def test_boolean_normalization(self) -> None:
        self.assertTrue(normalize_boolean("Yes"))
        self.assertFalse(normalize_boolean("negative"))
        self.assertIsNone(normalize_boolean("maybe"))

    def test_categorical_normalization_uses_aliases(self) -> None:
        value = normalize_categorical(
            " Alpha-Beta ",
            aliases={"alpha beta": "canonical label"},
            allowed_values=["canonical label", "other"],
        )
        self.assertEqual(value, "canonical label")

    def test_numeric_normalization_supports_range_and_approximate(self) -> None:
        interval = normalize_numeric("1.0 - 2.5")
        approx = normalize_numeric("approx 3.4")
        self.assertEqual(interval.kind, "interval")
        self.assertEqual(interval.lower, 1.0)
        self.assertEqual(interval.upper, 2.5)
        self.assertTrue(approx.approx)
        self.assertEqual(approx.center, 3.4)

    def test_numeric_normalization_strips_schema_declared_unit(self) -> None:
        enthalpy = normalize_numeric("42.5 kJ/mol", unit="kJ/mol")
        cost = normalize_numeric("118 USD / MWh", unit="USD/MWh")
        self.assertIsNotNone(enthalpy)
        self.assertEqual(enthalpy.center, 42.5)
        self.assertIsNotNone(cost)
        self.assertEqual(cost.center, 118.0)

    def test_empty_detection_distinguishes_blank_from_na(self) -> None:
        self.assertTrue(is_empty_value("   "))
        self.assertTrue(is_empty_value(None))
        self.assertFalse(is_empty_value("NA"))

    def test_parenthetical_abbreviation_normalization(self) -> None:
        aliases = {
            "mouse embryonic stem cells": "mESC",
            "mESCs": "mESC",
            "ovarian somatic cells": "OSC",
            "OSCs": "OSC",
            "Drosophila S2 cells": "S2",
            "Homo sapiens": "human",
            "foo (bar)": "exact_override",
        }
        # Exact match against gold "mESC"
        self.assertEqual(
            normalize_deterministic_text("mouse embryonic stem cells (mESCs)", aliases=aliases),
            "mesc",
        )
        self.assertEqual(
            normalize_categorical(
                "mouse embryonic stem cells (mESCs)",
                aliases=aliases,
                allowed_values=["mESC", "OSC", "S2", "HEK293T", "HeLa"],
            ),
            "mesc",
        )
        # Works via Rule B even when only allowed_values has "mESC"
        self.assertEqual(
            normalize_categorical(
                "mouse embryonic stem cells (mESCs)",
                allowed_values=["mESC", "HEK293T"],
            ),
            "mesc",
        )
        # Rule A for taxonomic + common name
        self.assertEqual(
            normalize_categorical(
                "Homo sapiens (human)",
                aliases=aliases,
                allowed_values=["human", "mouse"],
            ),
            "human",
        )
        # Multi-value comparison collapses redundant parentheticals
        multi = compare_multi_value(
            "OSC, S2",
            "ovarian somatic cells (OSCs), Drosophila S2 cells (S2)",
            field_type="categorical",
            aliases=aliases,
            allowed_values=["OSC", "S2"],
        )
        self.assertTrue(multi.is_correct)
        self.assertEqual(multi.normalized_proposed, ["osc", "s2"])

        # Guard against false positives: unrelated entities must NOT collapse
        self.assertNotEqual(
            normalize_categorical(
                "HeLa (HEK293T)",
                aliases=aliases,
                allowed_values=["HeLa", "HEK293T"],
            ),
            "hek293t",
        )
        self.assertNotEqual(
            normalize_categorical(
                "HeLa (HEK293T)",
                allowed_values=["HEK293T"],
            ),
            "hek293t",
        )
        self.assertNotEqual(
            normalize_deterministic_text(
                "HeLa (HEK293T)",
                aliases={"HEK293T": "HEK293T"},
            ),
            "hek293t",
        )

        # Exact full-string alias with parentheses takes precedence
        self.assertEqual(
            normalize_deterministic_text("foo (bar)", aliases=aliases),
            "exact override",
        )
        self.assertEqual(
            normalize_categorical("foo (bar)", aliases=aliases),
            "exact override",
        )


if __name__ == "__main__":
    unittest.main()
