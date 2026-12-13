"""Stage 3.5: determinism and replay properties (review priorities 2 & 4).

Names the reviewer's exact properties so they are executable, not folklore:

* canonical digests ignore field order and evidence order;
* the same input always rebuilds the same receipt (same input -> same result);
* version changes alter the execution fingerprint but not the input digest;
* a receipt proves judgment/record consistency, NOT that source data is true;
* verify and replay stay separate operations.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evidence_mcp.erc import (  # noqa: E402
    ReplayStatus,
    build_receipt,
    input_digest_payload,
    replay_judgment,
    snapshot_payload,
    verify_receipt,
)

# Reuse the ERC test helpers via their package path.
sys.path.insert(0, str(ROOT / "tests"))
from erc.helpers import SNAPSHOT, declaration, evidence, judge, requirement  # noqa: E402


def _receipt(req=None, decl=None, items=(), **kwargs):
    req = req or requirement()
    decl = decl or declaration()
    overall, results = judge(req, decl, tuple(items))
    return build_receipt(
        req, decl, tuple(items), results, overall,
        snapshot_id=SNAPSHOT, input_snapshot_ref="snap://determinism",
        **kwargs,
    )


class TestCanonicalDigests:
    def test_input_digest_ignores_evidence_order(self):
        items = (
            evidence(value="a", quote="aaa", span=(0, 3)),
            evidence(value="b", quote="bbb", span=(0, 3), field="text2"),
        )
        req, decl = requirement(), declaration()
        # The payload helper sorts evidence canonically, so both input orders
        # collapse to the same payload -- that is the determinism property.
        p1 = input_digest_payload(req, decl, items, SNAPSHOT)
        p2 = input_digest_payload(req, decl, tuple(reversed(items)), SNAPSHOT)
        assert p1 == p2
        r1 = _receipt(req, decl, items)
        r2 = _receipt(req, decl, tuple(reversed(items)))
        assert r1.input_digest == r2.input_digest
        assert r1.receipt_digest == r2.receipt_digest

    def test_field_order_does_not_change_digest(self):
        # json.dumps(sort_keys=True) must neutralize dict insertion order.
        from evidence_mcp.erc.receipt import _digest

        assert _digest({"a": 1, "b": 2}) == _digest({"b": 2, "a": 1})


class TestSameInputSameResult:
    def test_rebuild_receipt_is_byte_identical(self):
        r1 = _receipt()
        r2 = _receipt()
        assert r1.receipt_digest == r2.receipt_digest
        assert r1.to_dict() == r2.to_dict()

    def test_replay_roundtrip_matches(self):
        receipt = _receipt()
        snap = snapshot_payload(requirement(), declaration(), ())
        result = replay_judgment(receipt, lambda: snap)
        assert result.status is ReplayStatus.MATCH
        assert result.rebuilt_receipt is not None
        assert result.rebuilt_receipt.receipt_digest == receipt.receipt_digest

    def test_version_change_alters_fingerprint_not_input_digest(self):
        r1 = _receipt()
        r2 = _receipt(judge_version="judge-9.9.9")
        assert r1.input_digest == r2.input_digest
        assert r1.execution_fingerprint != r2.execution_fingerprint


class TestReceiptBoundary:
    def test_verify_does_not_need_snapshot(self):
        # verify is internal consistency; replay needs the fixed snapshot.
        receipt = _receipt()
        assert verify_receipt(receipt).valid
        no_snapshot = replay_judgment(receipt)
        assert no_snapshot.status is ReplayStatus.NOT_REPLAYABLE

    def test_tampered_receipt_fails_verify(self):
        receipt = _receipt()
        tampered = replace(receipt, overall=type(receipt.overall)(  # type: ignore[call-arg]
            "satisfied" if receipt.overall.value != "satisfied" else "unsatisfied"
        ))
        assert not verify_receipt(tampered).valid
