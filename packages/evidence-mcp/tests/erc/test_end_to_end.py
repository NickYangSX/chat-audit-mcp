"""端到端垂直切片（``docs/erc-p0-plan.md`` §5 / §7.7）。

同一份不完整五门报告 + 同一条证据，串起完整链路：
``assess_completeness -> adapt_completeness -> run_judgment``
``-> build_receipt -> verify_receipt -> replay_judgment``。

只换命题：EXISTS 能出确定结论，ABSENT 必须停在 indeterminate。
这不是新的语义向量，而是把协议各段接起来后的验收锁。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from evidence_mcp.completeness import assess_completeness  # noqa: E402
from evidence_mcp.erc import (  # noqa: E402
    COUNTEREXAMPLE_ABSENT,
    COVERAGE_VERIFIED,
    EXISTENCE_WITNESS,
    QUERY_COMPLETE,
    ObligationStatus,
    OverallStatus,
    QueryVerificationStatus,
    ReplayReasonCode,
    ReplayStatus,
    TimeRange,
    VerificationStatus,
    adapt_completeness,
    build_receipt,
    replay_judgment,
    run_judgment,
    snapshot_payload,
    verify_receipt,
)

from .helpers import SNAPSHOT, evidence, requirement  # noqa: E402

RANGE = ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")


def incomplete_scene():
    """ONE incomplete data set: scope coverage unproven, fetch PARTIAL.

    ``pagination_exhausted`` / ``parse_errors`` 故意留空（未知），适配器
    必须原样保留并降级——这是上一轮审查修复的端到端回归守护。
    """
    report = assess_completeness(
        source_exhausted=True,
        record_errors=0,
        scope_coverage_proven=False,
        results_exhausted=True,
        result_limit_reached=False,
    )
    adaptation = adapt_completeness(
        report,
        snapshot_id=SNAPSHOT,
        query_range=TimeRange(*RANGE),
        query_filters=(),
        pagination_exhausted=None,
        parse_errors=None,
        basis_refs=("scan://snap-1",),
        verified_range=TimeRange(*RANGE),
    )
    return adaptation, (evidence(),)


def receipt_branch(req, declaration, items):
    overall, results = run_judgment(req, declaration, items, SNAPSHOT)
    receipt = build_receipt(
        req,
        declaration,
        items,
        results,
        overall,
        snapshot_id=SNAPSHOT,
        input_snapshot_ref="snapshot://erc-e2e",
    )
    return overall, results, receipt


class VerticalSliceTests(unittest.TestCase):
    def test_same_incomplete_data_exists_satisfied_absent_indeterminate(self):
        adaptation, items = incomplete_scene()
        decl = adaptation.declaration
        self.assertIs(
            decl.coverage_verification.status, VerificationStatus.DECLARED_ONLY
        )
        self.assertIs(
            decl.query_verification.status, QueryVerificationStatus.TRUNCATED
        )

        exists_overall, exists_results, _ = receipt_branch(
            requirement("EXISTS", "hello"), decl, items
        )
        absent_overall, absent_results, _ = receipt_branch(
            requirement("ABSENT", "world"), decl, items
        )
        self.assertIs(exists_overall, OverallStatus.SATISFIED)
        self.assertIs(absent_overall, OverallStatus.INDETERMINATE)

        # 同一条证据对 EXISTS 是见证，对 ABSENT('world') 连反例都不是。
        exists_by_id = {item.id: item for item in exists_results}
        self.assertIs(
            exists_by_id[EXISTENCE_WITNESS].status, ObligationStatus.PASS
        )
        absent_by_id = {item.id: item for item in absent_results}
        self.assertIs(
            absent_by_id[COUNTEREXAMPLE_ABSENT].status, ObligationStatus.PASS
        )
        # 但 ABSENT 的两个硬前提都 unknown，整体绝不能升格为 satisfied。
        self.assertIs(
            absent_by_id[COVERAGE_VERIFIED].status, ObligationStatus.UNKNOWN
        )
        self.assertIs(
            absent_by_id[QUERY_COMPLETE].status, ObligationStatus.UNKNOWN
        )

    def test_both_branches_verify_and_replay(self):
        adaptation, items = incomplete_scene()
        decl = adaptation.declaration
        for prop_type, value in (("EXISTS", "hello"), ("ABSENT", "world")):
            with self.subTest(proposition=prop_type):
                req = requirement(prop_type, value)
                _, _, receipt = receipt_branch(req, decl, items)
                verification = verify_receipt(receipt)
                self.assertTrue(verification.valid, verification.reason_codes)
                replay = replay_judgment(
                    receipt, lambda: snapshot_payload(req, decl, items)
                )
                self.assertIs(
                    replay.status, ReplayStatus.MATCH, replay.reason_codes
                )
                self.assertIsNotNone(replay.rebuilt_receipt)

        exists_receipt = receipt_branch(
            requirement("EXISTS", "hello"), decl, items
        )[2]
        absent_receipt = receipt_branch(
            requirement("ABSENT", "world"), decl, items
        )[2]
        # requirement 是输入的一部分：命题不同，两个摘要都应不同。
        self.assertNotEqual(
            exists_receipt.input_digest, absent_receipt.input_digest
        )
        self.assertNotEqual(
            exists_receipt.execution_fingerprint,
            absent_receipt.execution_fingerprint,
        )

    def test_unknown_gate_inputs_are_preserved_end_to_end(self):
        adaptation, _ = incomplete_scene()
        basis = adaptation.declaration.coverage_verification.basis
        self.assertIsNone(basis.pagination_exhausted)
        self.assertIsNone(basis.parse_errors)
        reasons = adaptation.downgrade_reasons
        for code in (
            "PAGINATION_EXHAUSTION_UNKNOWN",
            "PARSE_ERROR_COUNT_UNKNOWN",
            "QUERY_TRUNCATED",
            "COVERAGE_NOT_PROVEN",
        ):
            with self.subTest(code=code):
                self.assertIn(code, reasons)

    def test_tampered_snapshot_is_not_replayable(self):
        adaptation, items = incomplete_scene()
        decl = adaptation.declaration
        req = requirement("EXISTS", "hello")
        _, _, receipt = receipt_branch(req, decl, items)
        # 快照内容被换掉 → 内容摘要不符 → fail-closed，不得说成重放成功。
        tampered = (evidence(value="world"),)
        result = replay_judgment(
            receipt, lambda: snapshot_payload(req, decl, tampered)
        )
        self.assertIs(result.status, ReplayStatus.NOT_REPLAYABLE)
        self.assertIn(
            ReplayReasonCode.INPUT_DIGEST_MISMATCH, result.reason_codes
        )


if __name__ == "__main__":
    unittest.main()
