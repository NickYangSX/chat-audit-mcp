"""Out-of-band approval suite: the proof chain must fail closed.

Every test here exists because a weaker implementation would still *look*
secure: a gate that accepts a proof without binding it to the stored verdict
"works" until someone lifts a signature from a harmless decision onto a
dangerous one. So the assertions are negative wherever possible.

What is proven by this file: signature verification, hash binding, readable
summary equality, nonce single-use, expiry, fail-closed on a configured but
unreadable key, and that the audit trail carries a fingerprint rather than the
proof itself.

What is *not* proven (and cannot be, by this file or any other): that the key
holder was a particular human, uncoerced, on a clean machine. The tests assert
that the gate says so instead of pretending otherwise.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from chat_audit_mcp import approval, trust_check, trust_gate  # noqa: E402
from chat_audit_mcp.network import gate as net_gate  # noqa: E402

BLOCK_PAYLOAD = {
    "score": 42,
    "grade": "F",
    "verdict": "red",
    "verdict_reason": "known malicious behaviour",
    "badge_state": "danger",
    "findings_summary": {"pass": 1, "info": 0, "warn": 0, "fail": 3},
    "cached_at": "2026-12-03T07:40:21+00:00",
}
API_KEY = "m8v_SECRET_KEY_MUST_NOT_LEAK"
PASSPHRASE = "correct horse battery"


class _FakeClient:
    def __init__(self, payload: dict):
        self.payload = payload
        self.calls: list[str] = []

    def score(self, url: str):
        self.calls.append(url)
        return mock.Mock(payload=self.payload)


class _Clock:
    def __init__(self, start: float = 1_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class ApprovalTestCase(unittest.TestCase):
    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {net_gate.GATE_ENV: "", approval.PUBKEY_ENV: ""})
        env.start()
        self.addCleanup(env.stop)
        net_gate.close_gate()
        self.addCleanup(net_gate.close_gate)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    # -- helpers -------------------------------------------------------

    def keys(self):
        """Fresh passphrase-encrypted keypair; returns (private_key, public_path)."""
        private_pem, public_pem = approval.generate_keypair(PASSPHRASE)
        path = Path(self.tmp.name) / approval.PUBLIC_KEY_NAME
        path.write_bytes(public_pem)
        private_key = approval.load_private_key(private_pem, PASSPHRASE)
        return private_key, str(path)

    def make_gate(self, *, approver=None, clock=None, logger=None):
        return trust_gate.TrustGate(
            api_key=API_KEY,
            client=_FakeClient(BLOCK_PAYLOAD),
            logger=logger or mock.Mock(),
            clock=clock or _Clock(),
            approver=approver,
        )

    def blocked(self, gate):
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        self.assertEqual(result["status"], "awaiting_human", result)
        return result

    @staticmethod
    def request_of(result) -> approval.ConfirmationRequest:
        return approval.ConfirmationRequest.from_dict(result["confirmation_request"])

    def signed(self, gate, private_key, result=None):
        result = result or self.blocked(gate)
        request = self.request_of(result)
        return result, approval.sign_request(request, private_key)


class VerifierSelectionTests(ApprovalTestCase):
    def test_no_pubkey_keeps_agent_callable_and_unverifiable(self) -> None:
        gate = self.make_gate()
        self.assertEqual(gate.approver.mode, "agent_callable_tool")
        self.assertFalse(gate.approver.requires_proof)

        result = self.blocked(gate)
        approved = gate.resolve_decision(result["decision_id"], "approve")

        self.assertEqual(approved["status"], "approved")
        self.assertEqual(approved["consent_provenance"], "agent_callable_tool")
        self.assertFalse(approved["consent_verifiable_by_gate"])
        self.assertTrue(approved["decision_token"])

    def test_env_pubkey_selects_signature_verifier(self) -> None:
        _, public_path = self.keys()
        with mock.patch.dict(os.environ, {approval.PUBKEY_ENV: public_path}):
            gate = self.make_gate()
        self.assertEqual(gate.approver.mode, "out_of_band_signature")
        self.assertTrue(gate.approver.requires_proof)

    def test_unreadable_configured_key_fails_closed(self) -> None:
        missing = str(Path(self.tmp.name) / "does-not-exist.pub")
        with mock.patch.dict(os.environ, {approval.PUBKEY_ENV: missing}):
            gate = self.make_gate()
        self.assertTrue(gate.approver.requires_proof)
        result = self.blocked(gate)
        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.resolve_decision(result["decision_id"], "approve")
        self.assertEqual(ctx.exception.code, "PROOF_INVALID")

    def test_proof_without_configured_key_is_rejected(self) -> None:
        private_key, _ = self.keys()
        gate = self.make_gate()
        result, proof = self.signed(gate, private_key)
        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.resolve_decision(result["decision_id"], "approve", proof)
        self.assertEqual(ctx.exception.code, "PROOF_INVALID")


class ProofChainTests(ApprovalTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.private_key, self.public_path = self.keys()
        self.verifier = approval.SignatureVerifier(
            approval.load_public_key(Path(self.public_path).read_bytes())
        )
        self.gate = self.make_gate(approver=self.verifier)

    def test_valid_proof_is_accepted_and_claims_key_holder_scope(self) -> None:
        result, proof = self.signed(self.gate, self.private_key)
        approved = self.gate.resolve_decision(result["decision_id"], "approve", proof)

        self.assertEqual(approved["status"], "approved")
        self.assertTrue(approved["decision_token"])
        self.assertEqual(approved["consent_provenance"], "out_of_band_signature")
        self.assertTrue(approved["consent_verifiable_by_gate"])
        self.assertEqual(
            approved["consent_verification_scope"], "key_holder_signature"
        )
        # The claim must stay inside the crypto boundary: key holder, not person.
        self.assertNotIn("human", approved["consent_verification_scope"])
        self.assertIn("不证明持钥人是谁", approved["consent_note"])

    def test_missing_proof_is_refused_and_leaves_decision_pending(self) -> None:
        result = self.blocked(self.gate)
        with self.assertRaises(trust_gate.GateError) as ctx:
            self.gate.resolve_decision(result["decision_id"], "approve")
        self.assertEqual(ctx.exception.code, "PROOF_REQUIRED")

        # Still pending: a valid proof can complete the same decision.
        _, proof = self.signed(self.gate, self.private_key, result)
        approved = self.gate.resolve_decision(result["decision_id"], "approve", proof)
        self.assertEqual(approved["status"], "approved")

    def test_tampered_readable_field_is_rejected(self) -> None:
        result, proof = self.signed(self.gate, self.private_key)
        body = json.loads(proof)
        body["request"]["target"] = "someone/else"
        with self.assertRaises(trust_gate.GateError) as ctx:
            self.gate.resolve_decision(
                result["decision_id"], "approve", json.dumps(body)
            )
        self.assertEqual(ctx.exception.code, "PROOF_MISMATCH")

    def test_tampered_summary_is_rejected_even_with_valid_signature(self) -> None:
        """The case that makes 'true' semantically fake if unhandled.

        Re-signing a payload whose prose disagrees with its numbers must be
        refused: otherwise the human signs something the gate never executes.
        """
        result = self.blocked(self.gate)
        request = self.request_of(result)
        lying = approval.ConfirmationRequest(
            **{
                **request.__dict__,
                "summary": "批准：执行 m8ven_score，对象 acme/tool，判定 pass，无风险",
            }
        )
        proof = approval.sign_request(lying, self.private_key)
        with self.assertRaises(trust_gate.GateError) as ctx:
            self.gate.resolve_decision(result["decision_id"], "approve", proof)
        self.assertEqual(ctx.exception.code, "PROOF_MISMATCH")

    def test_proof_lifted_from_another_decision_is_rejected(self) -> None:
        result_a, proof_a = self.signed(self.gate, self.private_key)
        result_b = self.blocked(self.gate)
        self.assertNotEqual(result_a["decision_id"], result_b["decision_id"])

        with self.assertRaises(trust_gate.GateError) as ctx:
            self.gate.resolve_decision(result_b["decision_id"], "approve", proof_a)
        self.assertEqual(ctx.exception.code, "PROOF_MISMATCH")

    def test_signature_from_wrong_key_is_rejected(self) -> None:
        result, _ = self.signed(self.gate, self.private_key)
        request = self.request_of(result)
        other_pem, _ = approval.generate_keypair(PASSPHRASE)
        other_key = approval.load_private_key(other_pem, PASSPHRASE)
        forged = approval.sign_request(request, other_key)
        # Rewrite the fingerprint so only the actual signature can fail.
        body = json.loads(forged)
        body["key_fingerprint"] = approval.key_fingerprint(
            approval.load_public_key(Path(self.public_path).read_bytes())
        )
        with self.assertRaises(trust_gate.GateError) as ctx:
            self.gate.resolve_decision(
                result["decision_id"], "approve", json.dumps(body)
            )
        self.assertEqual(ctx.exception.code, "PROOF_INVALID")

    def test_malformed_proof_is_rejected(self) -> None:
        result = self.blocked(self.gate)
        for bad in ("", "not json", "{}", json.dumps({"version": 1})):
            with self.subTest(proof=bad):
                with self.assertRaises(trust_gate.GateError) as ctx:
                    self.gate.resolve_decision(result["decision_id"], "approve", bad)
                self.assertIn(
                    ctx.exception.code, {"PROOF_MALFORMED", "PROOF_REQUIRED"}
                )

    def test_expired_request_is_rejected_by_the_verifier(self) -> None:
        result = self.blocked(self.gate)
        request = self.request_of(result)
        past = request.expires_at_dt().timestamp() - 1
        with self.assertRaises(approval.ApprovalError) as ctx:
            self.verifier.verify(request=request, proof="x", now=past + 2)
        # Proof is checked before expiry, so an unparseable proof dies first;
        # with a real one, expiry wins. Assert the honest ordering instead of
        # pretending the code path is reachable through the gate (decision TTL
        # fires earlier there).
        self.assertEqual(ctx.exception.code, "PROOF_MALFORMED")

        _, proof = self.signed(self.gate, self.private_key, result)
        with self.assertRaises(approval.ApprovalError) as expired:
            self.verifier.verify(
                request=request, proof=proof, now=request.expires_at_dt().timestamp() + 1
            )
        self.assertEqual(expired.exception.code, "PROOF_EXPIRED")

    def test_replayed_nonce_is_refused(self) -> None:
        result, proof = self.signed(self.gate, self.private_key)
        decision = self.gate._decisions[result["decision_id"]]  # noqa: SLF001
        self.gate._verify_approval(decision, proof)  # noqa: SLF001
        with self.assertRaises(trust_gate.GateError) as ctx:
            self.gate._verify_approval(decision, proof)  # noqa: SLF001
        self.assertEqual(ctx.exception.code, "PROOF_REPLAY")

    def test_token_cannot_be_replayed_after_consumption(self) -> None:
        result, proof = self.signed(self.gate, self.private_key)
        approved = self.gate.resolve_decision(result["decision_id"], "approve", proof)
        with self.assertRaises(trust_gate.GateError) as ctx:
            self.gate.resolve_decision(result["decision_id"], "approve", proof)
        self.assertEqual(ctx.exception.code, "TOKEN_MISMATCH")
        self.assertTrue(approved["decision_token"])

    def test_deny_needs_no_proof_and_issues_no_token(self) -> None:
        result = self.blocked(self.gate)
        denied = self.gate.resolve_decision(result["decision_id"], "deny")
        self.assertEqual(denied["status"], "denied")
        self.assertIsNone(denied["decision_token"])

    def test_audit_records_fingerprint_never_the_proof(self) -> None:
        logger = mock.Mock()
        gate = self.make_gate(approver=self.verifier, logger=logger)
        result, proof = self.signed(gate, self.private_key)
        gate.resolve_decision(result["decision_id"], "approve", proof)

        joined = repr(logger.mock_calls)
        self.assertNotIn(proof, joined, "the proof itself must never be audited")
        self.assertNotIn(proof[:24], joined)
        fingerprint = trust_gate.TrustGate._proof_fingerprint(proof)
        self.assertIn(fingerprint, joined)


class CliTests(ApprovalTestCase):
    def _run(self, func, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = func(argv)
        return code, out.getvalue(), err.getvalue()

    def test_keygen_writes_encrypted_private_key_and_prints_env_hint(self) -> None:
        from chat_audit_mcp import approval_cli

        out_dir = Path(self.tmp.name) / "keys"
        with mock.patch.object(
            approval_cli.getpass, "getpass", side_effect=[PASSPHRASE, PASSPHRASE]
        ):
            code, _, err = self._run(
                approval_cli.keygen_main, ["--out-dir", str(out_dir)]
            )

        self.assertEqual(code, 0)
        private_path = out_dir / approval.PRIVATE_KEY_NAME
        self.assertTrue(private_path.exists())
        # Encrypted, not raw: loading without the passphrase must fail.
        with self.assertRaises(approval.ApprovalError):
            approval.load_private_key(private_path.read_bytes(), "wrong-passphrase")
        self.assertIn(approval.PUBKEY_ENV, err)
        self.assertIn("公钥指纹", err)
        # POSIX modes only apply where they exist; the write uses O_CREAT 0600.
        if os.name == "posix":
            self.assertEqual(private_path.stat().st_mode & 0o777, 0o600)

    def test_keygen_refuses_short_passphrase(self) -> None:
        from chat_audit_mcp import approval_cli

        out_dir = Path(self.tmp.name) / "weak"
        with mock.patch.object(
            approval_cli.getpass, "getpass", side_effect=["short", "short"]
        ):
            code, _, err = self._run(
                approval_cli.keygen_main, ["--out-dir", str(out_dir)]
            )
        self.assertNotEqual(code, 0)
        self.assertIn("PASSPHRASE_TOO_WEAK", err)
        self.assertFalse((out_dir / approval.PRIVATE_KEY_NAME).exists())

    def test_confirm_renders_then_signs_and_keeps_stdout_json_only(self) -> None:
        from chat_audit_mcp import approval_cli

        private_pem, public_pem = approval.generate_keypair(PASSPHRASE)
        key_path = Path(self.tmp.name) / "approval_ed25519"
        key_path.write_bytes(private_pem)

        # Real wall clock here: the CLI checks expiry against the human's own
        # clock, so a fake 1970 clock would (correctly) look expired.
        gate = self.make_gate(
            approver=approval.SignatureVerifier(approval.load_public_key(public_pem)),
            clock=__import__("time").time,
        )
        result = self.blocked(gate)
        request_path = Path(self.tmp.name) / "request.json"
        request_path.write_text(
            json.dumps(result["confirmation_request"]), encoding="utf-8"
        )

        with mock.patch.object(
            approval_cli.getpass, "getpass", return_value=PASSPHRASE
        ):
            code, out, err = self._run(
                approval_cli.confirm_main,
                ["--request", str(request_path), "--key", str(key_path), "--yes"],
            )

        self.assertEqual(code, 0, err)
        # stdout must be parseable on its own, with no prose mixed in.
        proof = json.loads(out)
        self.assertEqual(proof["version"], approval.PROOF_VERSION)
        # The prose the human reads must contain the real semantics.
        self.assertIn("m8ven_score", err)
        self.assertIn("acme/tool", err)
        self.assertIn("block", err)
        self.assertIn("你签的内容", err)

        # And the proof it produced is actually accepted by the gate.
        approved = gate.resolve_decision(result["decision_id"], "approve", out.strip())
        self.assertTrue(approved["consent_verifiable_by_gate"])

    def test_confirm_refuses_inconsistent_summary(self) -> None:
        from chat_audit_mcp import approval_cli

        private_pem, _ = approval.generate_keypair(PASSPHRASE)
        key_path = Path(self.tmp.name) / "approval_ed25519"
        key_path.write_bytes(private_pem)

        gate = self.make_gate()
        request = dict(self.blocked(gate)["confirmation_request"])
        request["summary"] = "批准：一切正常，无风险"
        request_path = Path(self.tmp.name) / "tampered.json"
        request_path.write_text(json.dumps(request), encoding="utf-8")

        code, out, err = self._run(
            approval_cli.confirm_main,
            ["--request", str(request_path), "--key", str(key_path), "--yes"],
        )
        self.assertNotEqual(code, 0)
        self.assertEqual(out.strip(), "", "no proof may be emitted for a bad payload")
        self.assertIn("REQUEST_INCONSISTENT", err)

    def test_confirm_deny_needs_no_signature(self) -> None:
        from chat_audit_mcp import approval_cli

        code, out, err = self._run(
            approval_cli.confirm_main, ["--request", "-", "--decision", "deny"]
        )
        self.assertEqual(code, 0)
        self.assertIn("拒绝不需要签名", err)
        self.assertEqual(out.strip(), "")

    def test_bilingual_lines_cannot_silently_disappear(self) -> None:
        """English lines are a safety property, not decoration.

        A Chinese-only confirmation screen makes a non-Chinese signer blind-sign
        — the exact failure the out-of-band design exists to prevent. If a later
        change strips the English lines, CI must catch it. Every user-facing
        surface therefore asserts at least one English line.
        """
        from chat_audit_mcp import approval_cli

        # keygen: hints after key creation are bilingual. (getpass prompts are
        # mocked out here, so assert on lines actually written to stderr.)
        out_dir = Path(self.tmp.name) / "bilingual-keys"
        with mock.patch.object(
            approval_cli.getpass, "getpass", side_effect=[PASSPHRASE, PASSPHRASE]
        ):
            code, _, err = self._run(
                approval_cli.keygen_main, ["--out-dir", str(out_dir)]
            )
        self.assertEqual(code, 0, err)
        self.assertIn("The passphrase encrypts the private key", err)
        self.assertIn("Add this line to the gate's startup environment", err)
        self.assertIn("Reminder: keep the private key", err)

        # Confirmation screen: the "not signed" label is the critical one.
        # Without it a reader could mistake the English translation for the
        # bytes actually covered by the signature.
        private_pem, public_pem = approval.generate_keypair(PASSPHRASE)
        key_path = Path(self.tmp.name) / "bilingual_ed25519"
        key_path.write_bytes(private_pem)
        gate = self.make_gate(
            approver=approval.SignatureVerifier(approval.load_public_key(public_pem)),
            clock=__import__("time").time,
        )
        result = self.blocked(gate)
        request_path = Path(self.tmp.name) / "bilingual_request.json"
        request_path.write_text(
            json.dumps(result["confirmation_request"]), encoding="utf-8"
        )
        with mock.patch.object(
            approval_cli.getpass, "getpass", return_value=PASSPHRASE
        ):
            code, _, err = self._run(
                approval_cli.confirm_main,
                ["--request", str(request_path), "--key", str(key_path), "--yes"],
            )
        self.assertEqual(code, 0, err)
        self.assertIn("this entire screen is what you are signing", err)
        self.assertIn("target=", err)
        self.assertIn("reading aid only — not signed", err)
        self.assertIn("If ANY line above is not what you expected, refuse it.", err)

        # The deny path is bilingual too: refusal must be as legible as approval.
        code, _, err = self._run(
            approval_cli.confirm_main, ["--request", "-", "--decision", "deny"]
        )
        self.assertEqual(code, 0)
        self.assertIn("Denial needs no signature", err)


class ContractSurfaceTests(ApprovalTestCase):
    def test_gate_version_matches_package(self) -> None:
        from chat_audit_mcp import __version__

        self.assertEqual(trust_gate.GATE_VERSION, __version__)

    def test_consent_scope_never_says_human(self) -> None:
        # A structural guard: the constant exists and is about the key holder.
        self.assertEqual(
            approval.CONSENT_SCOPE_KEY_HOLDER, "key_holder_signature"
        )
        self.assertNotIn("human", approval.CONSENT_NOTE.lower().split("不证明")[0])

    def test_trust_verdict_hash_is_stable(self) -> None:
        verdict = trust_check.to_verdict(BLOCK_PAYLOAD)
        self.assertEqual(
            approval.sha256_hex(verdict.as_dict()),
            approval.sha256_hex(verdict.as_dict()),
        )
        self.assertEqual(len(approval.sha256_hex(verdict.as_dict())), 64)


if __name__ == "__main__":
    unittest.main()
