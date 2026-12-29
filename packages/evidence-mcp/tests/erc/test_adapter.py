"""五门适配器：按真实枚举逐字段映射，缺信息一律保守降级。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from evidence_mcp.completeness import (  # noqa: E402
    CompletenessCategory,
    FetchStatus,
    assess_completeness,
)
from evidence_mcp.erc import (  # noqa: E402
    ERCValidationError,
    EvidenceDeclaration,
    OverallStatus,
    QueryVerificationStatus,
    Repairability,
    TimeRange,
    VerificationStatus,
    adapt_completeness,
)

from .helpers import SNAPSHOT, judge, requirement  # noqa: E402


def query_range() -> TimeRange:
    return TimeRange("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")


def adapt(assessment, **kwargs):
    base = dict(
        snapshot_id=SNAPSHOT,
        query_range=query_range(),
        query_filters=(),
        pagination_exhausted=True,
        parse_errors=0,
        basis_refs=("scan://1",),
    )
    base.update(kwargs)
    return adapt_completeness(assessment, **base)


class AdapterTests(unittest.TestCase):
    def test_real_categories_are_mapped_without_upgrade(self) -> None:
        cases = (
            (
                "complete",
                assess_completeness(
                    source_exhausted=True,
                    record_errors=0,
                    scope_coverage_proven=True,
                    results_exhausted=True,
                    result_limit_reached=False,
                ),
                CompletenessCategory.COMPLETE,
                QueryVerificationStatus.COMPLETE,
            ),
            (
                "record_errors",
                assess_completeness(
                    source_exhausted=True,
                    record_errors=1,
                    scope_coverage_proven=True,
                    results_exhausted=True,
                    result_limit_reached=False,
                ),
                CompletenessCategory.RECORD_ERRORS,
                QueryVerificationStatus.TRUNCATED,
            ),
            (
                "source_scan",
                assess_completeness(
                    source_exhausted=False,
                    record_errors=0,
                    scope_coverage_proven=True,
                    results_exhausted=True,
                    result_limit_reached=False,
                ),
                CompletenessCategory.SOURCE_SCAN_INCOMPLETE,
                QueryVerificationStatus.TRUNCATED,
            ),
            (
                "scope_unproven",
                assess_completeness(
                    source_exhausted=True,
                    record_errors=0,
                    scope_coverage_proven=False,
                    results_exhausted=True,
                    result_limit_reached=False,
                ),
                CompletenessCategory.SCOPE_COVERAGE_UNPROVEN,
                QueryVerificationStatus.TRUNCATED,
            ),
            (
                "result_limit",
                assess_completeness(
                    source_exhausted=True,
                    record_errors=0,
                    scope_coverage_proven=True,
                    results_exhausted=True,
                    result_limit_reached=True,
                ),
                CompletenessCategory.RESULT_LIMIT_REACHED,
                QueryVerificationStatus.TRUNCATED,
            ),
            (
                "page_not_exhausted",
                assess_completeness(
                    source_exhausted=True,
                    record_errors=0,
                    scope_coverage_proven=True,
                    results_exhausted=False,
                    result_limit_reached=False,
                ),
                CompletenessCategory.RESULT_PAGE_NOT_EXHAUSTED,
                QueryVerificationStatus.TRUNCATED,
            ),
            (
                "failed",
                assess_completeness(
                    source_exhausted=True,
                    record_errors=0,
                    scope_coverage_proven=True,
                    results_exhausted=True,
                    result_limit_reached=False,
                    terminal_status=FetchStatus.FAILED,
                ),
                CompletenessCategory.FAILED,
                QueryVerificationStatus.UNKNOWN,
            ),
            (
                "denied",
                assess_completeness(
                    source_exhausted=True,
                    record_errors=0,
                    scope_coverage_proven=True,
                    results_exhausted=True,
                    result_limit_reached=False,
                    terminal_status=FetchStatus.DENIED,
                ),
                CompletenessCategory.DENIED,
                QueryVerificationStatus.UNKNOWN,
            ),
        )
        for name, report, category, query_status in cases:
            with self.subTest(name=name):
                result = adapt(report, basis_refs=(), verified_range=None)
                self.assertIs(report.completeness_category, category)
                self.assertIs(
                    result.declaration.query_verification.status, query_status
                )
                coverage = result.declaration.coverage_verification
                self.assertIs(coverage.status, VerificationStatus.DECLARED_ONLY)
                self.assertIsNone(coverage.verified_range)
                self.assertIs(result.source_report, report)
                if category is CompletenessCategory.COMPLETE:
                    self.assertEqual(result.declaration.gaps, ())
                else:
                    self.assertEqual(len(result.declaration.gaps), 1)
                    self.assertIs(
                        result.declaration.gaps[0].repairability,
                        Repairability.UNKNOWN,
                    )

    def test_complete_report_without_checkable_basis_is_not_verified(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(report, basis_refs=(), verified_range=query_range())
        self.assertIs(
            result.declaration.coverage_verification.status,
            VerificationStatus.DECLARED_ONLY,
        )
        self.assertIn("NO_CHECKABLE_BASIS_REFS", result.downgrade_reasons)

    def test_complete_with_checkable_basis_can_be_verified(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(report, verified_range=query_range())
        self.assertIs(
            result.declaration.coverage_verification.status, VerificationStatus.VERIFIED
        )
        self.assertEqual(
            result.declaration.coverage_verification.verified_range.to_dict(),
            query_range().to_dict(),
        )

    def test_verified_range_outside_query_range_downgrades(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(
            report,
            verified_range=TimeRange("2026-03-01T00:00:00Z", "2026-04-01T00:00:00Z"),
        )
        self.assertIs(
            result.declaration.coverage_verification.status,
            VerificationStatus.DECLARED_ONLY,
        )
        self.assertIn(
            "VERIFIED_RANGE_OUTSIDE_QUERY_RANGE", result.downgrade_reasons
        )

    def test_complete_report_but_unknown_parse_errors_never_verifies(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(report, parse_errors=None, verified_range=query_range())
        coverage = result.declaration.coverage_verification
        self.assertIs(coverage.status, VerificationStatus.DECLARED_ONLY)
        self.assertIn("PARSE_ERROR_COUNT_UNKNOWN", result.downgrade_reasons)
        self.assertIsNone(coverage.basis.parse_errors)
        self.assertIsNone(coverage.verified_range)

    def test_complete_report_but_unknown_pagination_never_verifies(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(
            report, pagination_exhausted=None, verified_range=query_range()
        )
        coverage = result.declaration.coverage_verification
        self.assertIs(coverage.status, VerificationStatus.DECLARED_ONLY)
        self.assertIn("PAGINATION_EXHAUSTION_UNKNOWN", result.downgrade_reasons)
        self.assertIsNone(coverage.basis.pagination_exhausted)
        self.assertIsNone(coverage.verified_range)

    def test_positive_parse_error_count_never_verifies(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(report, parse_errors=2, verified_range=query_range())
        self.assertIs(
            result.declaration.coverage_verification.status,
            VerificationStatus.DECLARED_ONLY,
        )

    def test_zero_parse_errors_still_verifies(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(report, parse_errors=0, verified_range=query_range())
        self.assertIs(
            result.declaration.coverage_verification.status,
            VerificationStatus.VERIFIED,
        )

    def test_old_api_shape_unchanged(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        # 0.1.1 起 to_dict() 有意新增 deficiencies（additive，见
        # test_p0_refinements.DeficienciesTests）；其余五键形状不得变化。
        self.assertEqual(
            set(report.to_dict()),
            {
                "fetch_status",
                "is_truncated",
                "complete_for_requested_scope",
                "completeness_category",
                "completeness_basis",
                "deficiencies",
            },
        )

    def test_adapter_rejects_structural_errors(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        with self.assertRaises(ERCValidationError):
            adapt(report, query_filters=[])

    def test_incomplete_report_never_satisfies_absent(self) -> None:
        report = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=False,
            results_exhausted=True,
            result_limit_reached=False,
        )
        result = adapt(report, basis_refs=(), verified_range=None)
        self.assertIsInstance(result.declaration, EvidenceDeclaration)
        overall, _ = judge(requirement("ABSENT"), result.declaration, ())
        self.assertIsNot(overall, OverallStatus.SATISFIED)


if __name__ == "__main__":
    unittest.main()
