"""Regression tests for the 2026-12-04 audit findings.

Each class pins one fix so it cannot silently regress:

1. consent provenance survives an out-of-band approved resume;
2. malformed external findings fail closed instead of raising;
3. target URLs are redacted in the gate audit log;
4. call-scoped consent is thread-local (no cross-worker leak);
5. a rejected rate-limit request does not consume the other window;
6. gate evaluator exceptions become a structured block;
7. proof findings with non-integer values raise PROOF_MALFORMED.

All assertions are negative wherever possible: they fail if the gate ever
reports *more* trust than the evidence supports, or leaks a credential.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from chat_audit_mcp import approval, trust_check, trust_gate  # noqa: E402
from chat_audit_mcp.network import gate as net_gate  # noqa: E402
from chat_audit_mcp.network import policy  # noqa: E402

BLOCK_PAYLOAD = {
    "score": 42,
    "grade": "F",
    "verdict": "red",
    "verdict_reason": "known malicious behaviour",
    "badge_state": "danger",
    "findings_summary": {"pass": 1, "info": 0, "warn": 0, "fail": 3},
    "cached_at": "2026-12-03T07:40:21+00:00",
}
PASSPHRASE = "correct horse battery"


class _FakeClient:
    def __init__(self, payload: dict):
        self.payload = payload

    def score(self, url: str):
        return mock.Mock(payload=self.payload)


class _Clock:
    def __init__(self, start: float = 1_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _Log:
    """Minimal logger capturing every _audit call."""

    def __init__(self):
        self.lines: list[str] = []

    def info(self, msg: str) -> None:
        self.lines.append(msg)

    def records(self) -> list[dict]:
        return [json.loads(line) for line in self.lines]


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        env = mock.patch.dict(
            os.environ, {net_gate.GATE_ENV: "", approval.PUBKEY_ENV: ""}
        )
        env.start()
        self.addCleanup(env.stop)
        net_gate.close_gate()
        self.addCleanup(net_gate.close_gate)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def gate(self, *, approver=None, logger=None, payload=None):
        return trust_gate.TrustGate(
            api_key="m8v_TEST",
            client=_FakeClient(payload or BLOCK_PAYLOAD),
            logger=logger or mock.Mock(),
            clock=_Clock(),
            approver=approver,
            elicitation_mode="off",
        )

    def signed_verifier(self, logger=None):
        private_pem, public_pem = approval.generate_keypair(PASSPHRASE)
        path = Path(self.tmp.name) / "approval_ed25519.pub"
        path.write_bytes(public_pem)
        private_key = approval.load_private_key(private_pem, PASSPHRASE)
        public_key = approval.load_public_key(public_pem)
        verifier = approval.SignatureVerifier(public_key=public_key)
        return private_key, verifier


class ConsentResumeTests(_Base):
    """Fix 1: out-of-band approval stays visible on the resume result."""

    def test_out_of_band_consent_survives_resume(self) -> None:
        private_key, verifier = self.signed_verifier()
        gate = self.gate(approver=verifier)

        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        request = approval.ConfirmationRequest.from_dict(
            blocked["confirmation_request"]
        )
        proof = approval.sign_request(request, private_key)
        approved = gate.resolve_decision(blocked["decision_id"], "approve", proof)
        self.assertTrue(approved["consent_verifiable_by_gate"])

        resumed = gate.evaluate(
            "m8ven_score", "acme/tool",
            decision_token=approved["decision_token"], allow_network=True,
        )
        self.assertEqual(resumed["status"], "ok")
        self.assertEqual(resumed["consent_provenance"], "out_of_band_signature")
        self.assertTrue(resumed["consent_verifiable_by_gate"])
        self.assertEqual(
            resumed["consent_verification_scope"], "key_holder_signature"
        )
        self.assertIn("consent_note", resumed)
        # Never claim a verified human.
        self.assertNotIn("human", resumed["consent_verification_scope"])

    def test_agent_callable_resume_stays_unverifiable(self) -> None:
        gate = self.gate()
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        token = gate.resolve_decision(blocked["decision_id"], "approve")[
            "decision_token"
        ]
        resumed = gate.evaluate(
            "m8ven_score", "acme/tool", decision_token=token, allow_network=True
        )
        self.assertEqual(resumed["consent_provenance"], "agent_callable_tool")
        self.assertFalse(resumed["consent_verifiable_by_gate"])


class MalformedFindingsTests(_Base):
    """Fix 2/6: untrusted numeric fields never raise."""

    def test_trust_check_malformed_findings_fail_closed(self) -> None:
        for bad in ([1], {"x": 1}, "abc", True, object()):
            with self.subTest(bad=bad):
                verdict = trust_check.to_verdict(
                    {"score": 89, "findings_summary": {"fail": bad}}
                )
                self.assertEqual(verdict.verdict, trust_check.VERDICT_BLOCK)
                self.assertEqual(verdict.findings["fail"], 0)

    def test_trust_check_non_dict_findings_fail_closed(self) -> None:
        verdict = trust_check.to_verdict(
            {"score": 89, "findings_summary": [1, 2, 3]}
        )
        self.assertEqual(verdict.verdict, trust_check.VERDICT_BLOCK)

    def test_gate_evaluator_exception_becomes_structured_block(self) -> None:
        def bad_evaluator(payload):
            raise TypeError("provider returned garbage")

        gate = self.gate()
        gate.evaluator = bad_evaluator
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        self.assertEqual(result["status"], "awaiting_human")
        self.assertEqual(result["verdict"]["verdict"], trust_check.VERDICT_BLOCK)

    def test_proof_malformed_findings_raise_structured_error(self) -> None:
        base = dict(
            version=1, decision_id="d", operation="m8ven_score", target="x",
            verdict="block", summary="s", grade="B", score=89, risks=[],
            params_hash="h", verdict_hash="v", nonce="n",
            expires_at="2030-01-01T00:00:00Z",
        )
        for bad in ("not-an-int", [1], {"x": 1}, True):
            with self.subTest(bad=bad):
                with self.assertRaises(approval.ApprovalError) as ctx:
                    approval.ConfirmationRequest.from_dict(
                        dict(base, findings={"fail": bad})
                    )
                self.assertEqual(ctx.exception.code, "PROOF_MALFORMED")


class AuditRedactionTests(_Base):
    """Fix 3: credentials in a target URL never land in the audit log."""

    def test_target_query_string_is_redacted(self) -> None:
        logger = _Log()
        gate = self.gate(logger=logger)
        target = "https://github.com/acme/tool?token=TOPSECRET123&sig=abc"
        gate.evaluate("m8ven_score", target, allow_network=True)
        dumped = "\n".join(logger.lines)
        self.assertNotIn("TOPSECRET123", dumped)
        self.assertNotIn("sig=abc", dumped)

    def test_plain_repo_target_is_untouched(self) -> None:
        logger = _Log()
        gate = self.gate(logger=logger)
        gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        records = logger.records()
        self.assertTrue(
            any(r.get("target") == "acme/tool" for r in records)
        )


class ThreadLocalConsentTests(_Base):
    """Fix 4: one thread's call grant cannot leak into another thread."""

    def test_non_lifo_exit_does_not_leak_consent(self) -> None:
        started = threading.Event()
        release = threading.Event()
        measured: dict[str, bool] = {}

        def worker_a():
            with net_gate.call_scoped_grant(consent_by="call-A"):
                started.set()
                release.wait(timeout=5)  # hold longer than worker B

        def worker_b():
            started.wait(timeout=5)
            with net_gate.call_scoped_grant(consent_by="call-B"):
                measured["inside_b"] = net_gate.gate_state().open
            # B exits first; A still open. B's thread must be closed now.
            measured["after_b"] = net_gate.gate_state().open

        ta = threading.Thread(target=worker_a)
        tb = threading.Thread(target=worker_b)
        ta.start()
        tb.start()
        release.set()
        ta.join(timeout=5)
        tb.join(timeout=5)

        self.assertFalse(measured.get("after_b"), "worker B leaked worker A's grant")
        self.assertTrue(measured.get("inside_b"))

    def test_grant_is_thread_isolated(self) -> None:
        observed: dict[str, bool] = {}

        def with_grant():
            with net_gate.call_scoped_grant(consent_by="inside"):
                observed["granted"] = net_gate.gate_state().open

        t = threading.Thread(target=with_grant)
        t.start()
        t.join(timeout=5)
        # Main thread never entered a grant.
        self.assertFalse(net_gate.gate_state().open)
        self.assertTrue(observed["granted"])


class RateLimiterTests(unittest.TestCase):
    """Fix 5: a rejected request consumes nothing."""

    def test_rejected_request_does_not_consume_other_window(self) -> None:
        limiter = policy.RateLimiter(per_minute=1, per_day=5)
        allowed, _ = limiter.try_acquire(1_000.0)
        self.assertTrue(allowed)
        usage_before = limiter.usage(1_000.0)
        allowed, _ = limiter.try_acquire(1_001.0)
        self.assertFalse(allowed)
        usage_after = limiter.usage(1_001.0)
        self.assertEqual(
            usage_after["per_day"], usage_before["per_day"],
            "a per-minute rejection consumed a per-day slot",
        )


class ProofReplayAuditTests(_Base):
    """Fix: PROOF_REPLAY writes a trust_proof_rejected audit event."""

    def test_replay_is_audited(self) -> None:
        private_key, verifier = self.signed_verifier()
        logger = _Log()
        gate = self.gate(approver=verifier, logger=logger)

        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        request = approval.ConfirmationRequest.from_dict(
            blocked["confirmation_request"]
        )
        proof = approval.sign_request(request, private_key)
        gate.resolve_decision(blocked["decision_id"], "approve", proof)

        # A second decision with the same request nonce via direct verifier
        # replay: prime _used_nonces, then call the private check again.
        decision = gate._decisions[blocked["decision_id"]]
        with self.assertRaises(trust_gate.GateError) as ctx:
            gate._verify_approval(decision, proof)
        self.assertEqual(ctx.exception.code, "PROOF_REPLAY")
        rejections = [
            r for r in logger.records() if r.get("event") == "trust_proof_rejected"
        ]
        self.assertTrue(
            any(r.get("code") == "PROOF_REPLAY" for r in rejections),
            "PROOF_REPLAY rejection was not audited",
        )


if __name__ == "__main__":
    unittest.main()
