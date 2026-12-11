from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evidence_mcp import BasisLabels, CompletenessCategory, FetchStatus, assess_completeness


class CompletenessProtocolTests(unittest.TestCase):
    def assess(self, **overrides):
        values = {
            "source_exhausted": True,
            "record_errors": 0,
            "scope_coverage_proven": True,
            "results_exhausted": True,
            "result_limit_reached": False,
        }
        values.update(overrides)
        return assess_completeness(**values)

    def test_all_five_gates_are_required_for_complete(self) -> None:
        result = self.assess()
        self.assertEqual(result.fetch_status, FetchStatus.COMPLETE)
        self.assertFalse(result.is_truncated)
        self.assertTrue(result.complete_for_requested_scope)
        self.assertEqual(result.completeness_category, CompletenessCategory.COMPLETE)

    def test_each_incomplete_gate_maps_to_a_stable_category(self) -> None:
        cases = [
            ({"record_errors": 1}, CompletenessCategory.RECORD_ERRORS),
            ({"source_exhausted": False}, CompletenessCategory.SOURCE_SCAN_INCOMPLETE),
            ({"scope_coverage_proven": False}, CompletenessCategory.SCOPE_COVERAGE_UNPROVEN),
            ({"result_limit_reached": True}, CompletenessCategory.RESULT_LIMIT_REACHED),
            ({"results_exhausted": False}, CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED),
        ]
        for values, expected in cases:
            with self.subTest(expected=expected):
                result = self.assess(**values)
                self.assertEqual(result.completeness_category, expected)
                self.assertEqual(result.fetch_status, FetchStatus.PARTIAL)
                self.assertTrue(result.is_truncated)
                self.assertFalse(result.complete_for_requested_scope)

    def test_source_adapter_can_map_detail_without_changing_portable_category(self) -> None:
        result = self.assess(
            scope_coverage_proven=False,
            basis_labels=BasisLabels(scope_coverage_unproven="file_time_coverage_partial"),
        )
        self.assertEqual(
            result.to_dict()["completeness_category"],
            "scope_coverage_unproven",
        )
        self.assertEqual(result.completeness_basis, "file_time_coverage_partial")

    def test_result_limit_requires_proven_false_not_unknown(self) -> None:
        # Only an explicit False proves the cap gate passed. None (unknown) and
        # True (confirmed omission) both fail, so neither may claim completeness.
        for value in (None, True):
            with self.subTest(result_limit_reached=value):
                result = self.assess(result_limit_reached=value)
                self.assertFalse(result.complete_for_requested_scope)
                self.assertEqual(result.fetch_status, FetchStatus.PARTIAL)
                self.assertEqual(
                    result.completeness_category,
                    CompletenessCategory.RESULT_LIMIT_REACHED,
                )
                self.assertTrue(result.is_truncated)

        proven_absent = self.assess(result_limit_reached=False)
        self.assertTrue(proven_absent.complete_for_requested_scope)
        self.assertEqual(proven_absent.fetch_status, FetchStatus.COMPLETE)

    def test_result_limit_unknown_is_distinguishable_from_confirmed_cap(self) -> None:
        unknown = self.assess(result_limit_reached=None)
        confirmed = self.assess(result_limit_reached=True)
        self.assertEqual(unknown.completeness_basis, "result_limit_unknown")
        self.assertEqual(confirmed.completeness_basis, "result_limit_reached")
        # Portable category stays stable across both states.
        self.assertEqual(
            unknown.completeness_category, confirmed.completeness_category
        )

    def test_result_limit_default_does_not_accidentally_claim_completeness(self) -> None:
        # A caller that omits the cap argument must not get a complete result:
        # the default is None (unknown), not False (proven absent).
        result = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
        )
        self.assertFalse(result.complete_for_requested_scope)
        self.assertEqual(result.completeness_basis, "result_limit_unknown")

    def test_terminal_failure_and_denial_never_claim_completeness(self) -> None:
        for status, category in [
            (FetchStatus.FAILED, CompletenessCategory.FAILED),
            (FetchStatus.DENIED, CompletenessCategory.DENIED),
        ]:
            with self.subTest(status=status):
                result = self.assess(terminal_status=status)
                self.assertEqual(result.fetch_status, status)
                self.assertEqual(result.completeness_category, category)
                self.assertFalse(result.complete_for_requested_scope)


if __name__ == "__main__":
    unittest.main()
