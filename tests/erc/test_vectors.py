"""ERC 12 条验收向量：语义 8 + 证据专项 2 + 适配/收据专项 2。

契约 docs/erc-p0-plan.md §7.5。三组测试名称反映各自验证的东西，不混装。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from evidence_mcp.erc import (  # noqa: E402
    COVERAGE_VERIFIED,
    QUERY_COMPLETE,
    ERCValidationError,
    ObligationStatus,
    OverallStatus,
    ReplayStatus,
    build_receipt,
    verify_receipt,
)
from evidence_mcp.erc.adapter import adapt_completeness  # noqa: E402
from evidence_mcp.completeness import (  # noqa: E402
    CompletenessCategory,
    FetchStatus,
    IntegrityAssessment,
)

from .helpers import SNAPSHOT, declaration, evidence, judge, requirement  # noqa: E402


class SemanticVectorTests(unittest.TestCase):
    """A 组：命题语义，8 条。"""

    def test_vector_01_exists_witness_on_incomplete_data_passes(self) -> None:
        overall, _ = judge(requirement(), declaration("declared_only"), (evidence(),))
        self.assertIs(overall, OverallStatus.SATISFIED)

    def test_vector_02_exists_no_witness_in_verified_scope_fails(self) -> None:
        overall, _ = judge(requirement(), declaration(), ())
        self.assertIs(overall, OverallStatus.UNSATISFIED)

    def test_vector_03_exists_no_witness_outside_scope_unknown(self) -> None:
        overall, _ = judge(requirement(), declaration("declared_only"), ())
        self.assertIs(overall, OverallStatus.INDETERMINATE)

    def test_vector_04_absent_counterexample_fails(self) -> None:
        overall, _ = judge(requirement("ABSENT"), declaration(), (evidence(),))
        self.assertIs(overall, OverallStatus.UNSATISFIED)

    def test_vector_05_absent_passes_only_with_both_hard_preconditions(self) -> None:
        overall, results = judge(requirement("ABSENT"), declaration(), ())
        self.assertIs(overall, OverallStatus.SATISFIED)
        by_id = {item.id: item for item in results}
        self.assertIs(by_id[COVERAGE_VERIFIED].status, ObligationStatus.PASS)
        self.assertIs(by_id[QUERY_COMPLETE].status, ObligationStatus.PASS)

    def test_vector_06_absent_declared_only_is_unknown(self) -> None:
        overall, _ = judge(requirement("ABSENT"), declaration("declared_only"), ())
        self.assertIs(overall, OverallStatus.INDETERMINATE)

    def test_vector_07_absent_unverified_range_is_unknown(self) -> None:
        overall, _ = judge(
            requirement("ABSENT"), declaration("verified", "complete", covers=False), ()
        )
        self.assertIs(overall, OverallStatus.INDETERMINATE)

    def test_vector_08_same_incomplete_data_asymmetry(self) -> None:
        exists_overall, _ = judge(
            requirement(), declaration("declared_only"), (evidence(),)
        )
        absent_overall, _ = judge(
            requirement("ABSENT"), declaration("declared_only"), ()
        )
        self.assertIs(exists_overall, OverallStatus.SATISFIED)
        self.assertIs(absent_overall, OverallStatus.INDETERMINATE)


class EvidenceValidationTests(unittest.TestCase):
    """B 组：证据专项 2 条。结构非法与证据不足不是一回事。"""

    def test_span_outside_quote_is_insufficient_not_structural_error(self) -> None:
        prop = requirement().proposition
        from evidence_mcp.erc import validate_evidence

        screen = validate_evidence([evidence(quote="hi", span=(0, 100))], prop, SNAPSHOT)
        self.assertEqual(screen.witnesses, ())
        self.assertEqual(screen.candidates, ())
        overall, _ = judge(
            requirement("ABSENT"), declaration(), (evidence(quote="hi", span=(0, 100)),)
        )
        self.assertIs(overall, OverallStatus.SATISFIED)

    def test_unverified_claim_is_unknown_but_bad_kind_raises(self) -> None:
        overall, results = judge(
            requirement("ABSENT"), declaration(), (evidence(claim_verified=False),)
        )
        self.assertIs(overall, OverallStatus.INDETERMINATE)
        self.assertTrue(any(item.status is ObligationStatus.UNKNOWN for item in results))
        with self.assertRaises(ERCValidationError):
            evidence(kind="regex")


class AdapterReceiptTests(unittest.TestCase):
    """C 组：适配与收据专项 2 条。"""

    def _partial_report(self) -> IntegrityAssessment:
        return IntegrityAssessment(
            FetchStatus.PARTIAL,
            True,
            False,
            CompletenessCategory.RESULT_LIMIT_REACHED,
            "result limit reached",
        )

    def test_adapter_insufficient_report_stays_conservative(self) -> None:
        report = self._partial_report()
        result = adapt_completeness(
            report,
            snapshot_id=SNAPSHOT,
            query_range=requirement().proposition.range,
            query_filters=(),
        )
        self.assertIs(
            result.declaration.coverage_verification.status.value, "declared_only"
        )
        self.assertIs(result.declaration.query_verification.status.value, "truncated")
        self.assertIs(result.source_report, report)
        overall, _ = judge(requirement("ABSENT"), result.declaration, ())
        self.assertIsNot(overall, OverallStatus.SATISFIED)

    def test_data_change_and_version_change_are_distinguishable(self) -> None:
        req = requirement()
        decl = declaration()
        overall, results = judge(req, decl, ())
        receipt = build_receipt(
            req,
            decl,
            (),
            results,
            overall,
            snapshot_id=SNAPSHOT,
            input_snapshot_ref="snap://1",
        )
        changed_data = build_receipt(
            requirement("EXISTS", "world"),
            decl,
            (),
            results,
            overall,
            snapshot_id=SNAPSHOT,
            input_snapshot_ref="snap://2",
        )
        changed_rules = build_receipt(
            req,
            decl,
            (),
            results,
            overall,
            snapshot_id=SNAPSHOT,
            input_snapshot_ref="snap://1",
            rules_version="rules-0.2.0",
        )
        self.assertNotEqual(receipt.input_digest, changed_data.input_digest)
        self.assertNotEqual(receipt.execution_fingerprint, changed_rules.execution_fingerprint)
        self.assertTrue(verify_receipt(receipt).valid)
        from evidence_mcp.erc import replay_judgment

        replay = replay_judgment(receipt)
        self.assertIs(replay.status, ReplayStatus.NOT_REPLAYABLE)


if __name__ == "__main__":
    unittest.main()
