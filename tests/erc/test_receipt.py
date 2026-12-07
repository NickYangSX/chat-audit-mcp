"""收据：三摘要分离、verify_receipt 与 replay_judgment 是两个操作。"""

from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from evidence_mcp.erc import (  # noqa: E402
    ObligationStatus,
    OverallStatus,
    ReceiptCheckCode,
    ReplayReasonCode,
    ReplayStatus,
    build_receipt,
    replay_judgment,
    snapshot_payload,
    verify_receipt,
)

from .helpers import SNAPSHOT, declaration, evidence, judge, requirement  # noqa: E402


class ReceiptTests(unittest.TestCase):
    def _receipt(self, req=None, decl=None, items=(), **kwargs):
        req = req or requirement()
        decl = decl or declaration()
        overall, results = judge(req, decl, tuple(items))
        return build_receipt(
            req,
            decl,
            tuple(items),
            results,
            overall,
            snapshot_id=SNAPSHOT,
            input_snapshot_ref="snap://1",
            **kwargs,
        )

    def test_three_digests_are_distinct(self) -> None:
        receipt = self._receipt()
        self.assertEqual(len(receipt.input_digest), 64)
        self.assertEqual(len(receipt.execution_fingerprint), 64)
        self.assertEqual(len(receipt.receipt_digest), 64)
        self.assertNotEqual(receipt.input_digest, receipt.execution_fingerprint)
        self.assertNotEqual(receipt.execution_fingerprint, receipt.receipt_digest)
        self.assertTrue(verify_receipt(receipt).valid)

    def test_data_change_vs_version_change(self) -> None:
        original = self._receipt()
        changed_data = self._receipt(req=requirement("EXISTS", "world"))
        changed_rules = self._receipt(rules_version="rules-0.2.0")
        self.assertNotEqual(original.input_digest, changed_data.input_digest)
        self.assertNotEqual(
            original.execution_fingerprint, changed_rules.execution_fingerprint
        )
        self.assertEqual(original.input_digest, changed_rules.input_digest)

    def test_receipt_only_output_change_keeps_input_digest(self) -> None:
        receipt = self._receipt()
        tampered = replace(receipt, receipt_digest="0" * 64)
        check = verify_receipt(tampered)
        self.assertFalse(check.valid)
        self.assertIn(ReceiptCheckCode.RECEIPT_DIGEST_MISMATCH, check.reason_codes)
        self.assertEqual(tampered.input_digest, receipt.input_digest)

    def test_execution_fingerprint_tamper_is_detected(self) -> None:
        receipt = self._receipt()
        tampered = replace(receipt, execution_fingerprint="0" * 64)
        check = verify_receipt(tampered)
        self.assertFalse(check.valid)
        self.assertIn(
            ReceiptCheckCode.EXECUTION_FINGERPRINT_MISMATCH, check.reason_codes
        )

    def test_trace_uses_reason_codes_not_free_text(self) -> None:
        receipt = self._receipt()
        for entry in receipt.trace:
            self.assertEqual(
                set(entry),
                {"obligation_id", "status", "fatality", "reason_code"},
            )
            self.assertNotIn("reason", entry)

    def test_verify_is_not_replay(self) -> None:
        receipt = self._receipt()
        self.assertTrue(verify_receipt(receipt).valid)
        result = replay_judgment(receipt)
        self.assertIs(result.status, ReplayStatus.NOT_REPLAYABLE)
        self.assertIn(
            ReplayReasonCode.SNAPSHOT_LOADER_MISSING, result.reason_codes
        )

    def test_replay_matches_with_fixed_snapshot(self) -> None:
        req, decl, items = requirement(), declaration(), (evidence(),)
        receipt = self._receipt(req, decl, items)
        snapshot = snapshot_payload(req, decl, items)
        result = replay_judgment(receipt, lambda: snapshot)
        self.assertIs(result.status, ReplayStatus.MATCH)
        self.assertIsNotNone(result.rebuilt_receipt)

    def test_replay_rejects_changed_snapshot_content(self) -> None:
        req, decl, items = requirement(), declaration(), (evidence(),)
        receipt = self._receipt(req, decl, items)
        changed = snapshot_payload(req, decl, (evidence(value="world"),))
        result = replay_judgment(receipt, lambda: changed)
        self.assertIs(result.status, ReplayStatus.NOT_REPLAYABLE)
        self.assertIn(ReplayReasonCode.INPUT_DIGEST_MISMATCH, result.reason_codes)

    def test_replay_rejects_unavailable_judge_version(self) -> None:
        receipt = self._receipt(judge_version="judge-9.9.9")
        req, decl, items = requirement(), declaration(), ()
        result = replay_judgment(receipt, lambda: snapshot_payload(req, decl, items))
        self.assertIs(result.status, ReplayStatus.NOT_REPLAYABLE)
        self.assertIn(
            ReplayReasonCode.JUDGE_VERSION_UNAVAILABLE, result.reason_codes
        )

    def test_replay_detects_changed_judge_result(self) -> None:
        req, decl, items = requirement(), declaration(), (evidence(),)
        receipt = self._receipt(req, decl, items)

        def wrong_judge(req, decl, items, snapshot_id):
            from evidence_mcp.erc import OverallStatus

            overall, results = judge(req, decl, items)
            return OverallStatus.UNSATISFIED, results

        result = replay_judgment(
            receipt,
            lambda: snapshot_payload(req, decl, items),
            lambda judge_version, rules_version: wrong_judge,
        )
        self.assertIs(result.status, ReplayStatus.MISMATCH)


    def test_overall_mismatch_rejected_even_with_self_consistent_digest(self) -> None:
        req, decl, items = requirement(), declaration(), (evidence(),)
        _, results = judge(req, decl, items)
        self.assertTrue(all(r.status is ObligationStatus.PASS for r in results))
        # Build with a forged overall. build_receipt hashes the forged value,
        # so receipt_digest is internally consistent; only the derive_overall
        # check can expose the contradiction.
        forged = build_receipt(
            req,
            decl,
            items,
            results,
            OverallStatus.UNSATISFIED,
            snapshot_id=SNAPSHOT,
            input_snapshot_ref="snap://1",
        )
        check = verify_receipt(forged)
        self.assertFalse(check.valid)
        self.assertEqual(check.reason_codes, (ReceiptCheckCode.OVERALL_MISMATCH,))
        self.assertNotIn(ReceiptCheckCode.RECEIPT_DIGEST_MISMATCH, check.reason_codes)


if __name__ == "__main__":
    unittest.main()
