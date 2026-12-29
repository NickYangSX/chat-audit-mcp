"""P0 修正的回归锁定：

1. ``no_witness_in_complete_scope``：覆盖与查询均已证实的范围内无见证，
   使用专门原因码，不再误用 ``scope_unproven``（erc-p0-plan §ReasonCode）。
2. ``deficiencies``：单一 ``completeness_category`` 之外，列出全部未满足门，
   顺序固定，complete 当且仅当为空；terminal 路径列出终态失败。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from evidence_mcp import (  # noqa: E402
    CompletenessCategory,
    FetchStatus,
    IntegrityAssessment,
    assess_completeness,
)
from evidence_mcp.erc import (  # noqa: E402
    EXISTENCE_WITNESS,
    ObligationStatus,
    OverallStatus,
    ReasonCode,
    ReceiptCheckCode,
    build_receipt,
    verify_receipt,
)

from .helpers import SNAPSHOT, declaration, evidence, judge, requirement  # noqa: E402


class NoWitnessReasonCodeTests(unittest.TestCase):
    def test_complete_scope_without_witness_uses_dedicated_code(self) -> None:
        _, results = judge(requirement("EXISTS"), declaration(), ())
        by_id = {item.id: item for item in results}
        witness = by_id[EXISTENCE_WITNESS]
        self.assertIs(witness.status, ObligationStatus.FAIL)
        self.assertIs(witness.reason_code, ReasonCode.NO_WITNESS_IN_COMPLETE_SCOPE)

    def test_unproven_scope_still_uses_scope_unproven(self) -> None:
        # 覆盖未证实（declared_only）：旧行为保留，不产生硬结论。
        _, results = judge(requirement("EXISTS"), declaration(coverage="declared_only"), ())
        by_id = {item.id: item for item in results}
        witness = by_id[EXISTENCE_WITNESS]
        self.assertIs(witness.status, ObligationStatus.UNKNOWN)
        self.assertIs(witness.reason_code, ReasonCode.SCOPE_UNPROVEN)

    def test_verified_but_narrower_range_still_uses_scope_unproven(self) -> None:
        # 覆盖 verified 但 verified_range 未罩住命题范围。
        _, results = judge(requirement("EXISTS"), declaration(covers=False), ())
        by_id = {item.id: item for item in results}
        self.assertIs(by_id[EXISTENCE_WITNESS].reason_code, ReasonCode.SCOPE_UNPROVEN)

    def test_unverified_candidate_still_blocks_hard_conclusion(self) -> None:
        candidate = evidence(claim_verified=False)
        _, results = judge(requirement("EXISTS"), declaration(), (candidate,))
        by_id = {item.id: item for item in results}
        witness = by_id[EXISTENCE_WITNESS]
        self.assertIs(witness.status, ObligationStatus.UNKNOWN)
        self.assertIs(witness.reason_code, ReasonCode.CANDIDATE_UNVERIFIED)

    def test_overall_still_unsatisfied_for_proven_absence(self) -> None:
        overall, _ = judge(requirement("EXISTS"), declaration(), ())
        self.assertIs(overall, OverallStatus.UNSATISFIED)

    def test_receipt_roundtrip_carries_new_code(self) -> None:
        req = requirement("EXISTS")
        overall, results = judge(req, declaration(), ())
        receipt = build_receipt(
            req,
            declaration(),
            (),
            results,
            overall,
            snapshot_id=SNAPSHOT,
            input_snapshot_ref="snap://p0",
        )
        check = verify_receipt(receipt)
        self.assertTrue(check.valid, msg=str(check.reason_codes))
        codes = {entry["reason_code"] for entry in receipt.trace}
        self.assertIn(ReasonCode.NO_WITNESS_IN_COMPLETE_SCOPE.value, codes)
        self.assertNotIn(ReceiptCheckCode.TRACE_MISMATCH, check.reason_codes)


class DeficienciesTests(unittest.TestCase):
    def test_all_gates_listed_in_fixed_order(self) -> None:
        assessment = assess_completeness(
            source_exhausted=False,
            record_errors=2,
            scope_coverage_proven=False,
            results_exhausted=False,
            result_limit_reached=None,
        )
        self.assertEqual(
            assessment.deficiencies,
            (
                "source_scan_incomplete",
                "record_errors",
                "scope_coverage_unproven",
                "result_page_not_exhausted",
                "result_limit_unknown",
            ),
        )
        # 单一 category 保留原有优先级：record_errors 优先。
        self.assertIs(assessment.completeness_category, CompletenessCategory.RECORD_ERRORS)

    def test_empty_iff_complete(self) -> None:
        assessment = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        self.assertIs(assessment.completeness_category, CompletenessCategory.COMPLETE)
        self.assertEqual(assessment.deficiencies, ())
        self.assertTrue(assessment.complete_for_requested_scope)

    def test_cap_states_are_distinguished(self) -> None:
        unknown = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=None,
        )
        self.assertIn("result_limit_unknown", unknown.deficiencies)
        confirmed = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=True,
        )
        self.assertIn("result_limit_reached", confirmed.deficiencies)
        self.assertNotIn("result_limit_unknown", confirmed.deficiencies)

    def test_terminal_status_lists_terminal_failure(self) -> None:
        failed = assess_completeness(
            source_exhausted=False,
            record_errors=0,
            scope_coverage_proven=False,
            results_exhausted=False,
            result_limit_reached=None,
            terminal_status=FetchStatus.FAILED,
        )
        self.assertEqual(failed.deficiencies, ("failed",))
        partial = assess_completeness(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=None,
            terminal_status=FetchStatus.PARTIAL,
        )
        self.assertEqual(partial.deficiencies, ("result_limit_unknown",))

    def test_to_dict_exposes_deficiencies(self) -> None:
        assessment = assess_completeness(
            source_exhausted=True,
            record_errors=1,
            scope_coverage_proven=True,
            results_exhausted=True,
            result_limit_reached=False,
        )
        as_dict = assessment.to_dict()
        self.assertEqual(as_dict["deficiencies"], ["record_errors"])
        self.assertEqual(as_dict["completeness_category"], "record_errors")

    def test_backward_compatible_construction(self) -> None:
        # 旧调用方只传五个位置字段：仍可构造，deficiencies 为空。
        legacy = IntegrityAssessment(
            FetchStatus.PARTIAL,
            True,
            False,
            CompletenessCategory.RECORD_ERRORS,
            "parse_error_before_file_end",
        )
        self.assertEqual(legacy.deficiencies, ())
        self.assertEqual(legacy.to_dict()["deficiencies"], [])


if __name__ == "__main__":
    unittest.main()
