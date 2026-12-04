"""Honesty negative-regression suite for the trust gate.

These tests exist to catch the failure mode that a "trust" product must never
have: reporting *more* confidence than the evidence supports. Each class maps
to an invariant in ``docs/trust-gate-contract.md`` (I1-I7). They are written as
negative assertions — they fail if the gate ever forwards without a human, if a
token survives a context mismatch, or if a degraded relay is dressed up as a
hard guarantee.

No real network traffic: the M8ven client is a fake, and the process network
gate is force-closed before every test.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from chat_audit_mcp import trust_check, trust_gate  # noqa: E402
from chat_audit_mcp.m8ven import M8venError  # noqa: E402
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
WARN_PAYLOAD = {
    "score": 72,
    "grade": "C",
    "verdict": "yellow",
    "verdict_reason": "no adoption track record yet",
    "badge_state": "caution",
    "findings_summary": {"pass": 9, "info": 2, "warn": 2, "fail": 0},
    "cached_at": "2026-12-03T07:40:21+00:00",
}
PASS_PAYLOAD = {
    "score": 93,
    "grade": "A",
    "verdict": "green",
    "verdict_reason": "clean",
    "badge_state": "trusted",
    "findings_summary": {"pass": 20, "info": 1, "warn": 0, "fail": 0},
    "cached_at": "2026-12-03T07:40:21+00:00",
}
API_KEY = "m8v_SECRET_KEY_MUST_NOT_LEAK"


class _FakeClient:
    def __init__(self, payload: dict, *, error: Exception | None = None):
        self.payload = payload
        self.error = error
        self.calls: list[str] = []

    def score(self, url: str):
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        return mock.Mock(payload=self.payload)


class _Clock:
    def __init__(self, start: float = 1_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class GateTestCase(unittest.TestCase):
    """Closes the process network gate so no test inherits an open one."""

    def setUp(self) -> None:
        self._env = mock.patch.dict(os.environ, {net_gate.GATE_ENV: ""})
        self._env.start()
        self.addCleanup(self._env.stop)
        net_gate.close_gate()
        self.addCleanup(net_gate.close_gate)

    def make_gate(self, payload: dict = BLOCK_PAYLOAD, **kwargs):
        logger = mock.Mock()
        client = _FakeClient(payload, error=kwargs.pop("error", None))
        gate = trust_gate.TrustGate(
            api_key=API_KEY,
            client=client,
            logger=logger,
            clock=kwargs.pop("clock", _Clock()),
            **kwargs,
        )
        return gate, client, logger


class NoCredentialBeforeApprovalTests(GateTestCase):
    """I1: a blocked verdict exposes no forwarding credential."""

    def test_block_returns_awaiting_human_with_null_token(self) -> None:
        gate, client, _ = self.make_gate()
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        self.assertEqual(result["status"], "awaiting_human")
        self.assertIsNone(result["decision_token"])
        self.assertEqual(len(client.calls), 1)

    def test_block_does_not_return_the_source_payload(self) -> None:
        gate, _, _ = self.make_gate()
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        # The Agent must not receive the untrusted payload that motivated the
        # block; only the reviewed risk summary.
        self.assertNotIn("result", result)
        self.assertNotIn("verdict_reason", json.dumps(result))

    def test_unapproved_decision_cannot_be_verified(self) -> None:
        gate, _, _ = self.make_gate()
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.verify_token(None, "m8ven_score", result["params_hash"])
        self.assertEqual(ctx.exception.code, "TOKEN_MISSING")

        # A decision that exists but was never approved must not yield a token.
        self.assertIsNone(result["decision_token"])
        self.assertEqual(result["status"], "awaiting_human")


class TokenBindingTests(GateTestCase):
    """I2: a token is bound to (decision_id, operation, params_hash)."""

    def _approved_token(self, gate) -> tuple[str, dict]:
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        approved = gate.resolve_decision(blocked["decision_id"], "approve")
        return approved["decision_token"], blocked

    def test_approved_token_resumes_the_same_request(self) -> None:
        gate, _, _ = self.make_gate()
        token, blocked = self._approved_token(gate)

        resumed = gate.evaluate(
            "m8ven_score", "acme/tool", decision_token=token, allow_network=True
        )
        self.assertEqual(resumed["status"], "ok")
        self.assertTrue(resumed["human_approved"])
        self.assertEqual(resumed["decision_id"], blocked["decision_id"])
        self.assertTrue(resumed["trust_label"]["require_warning_prefix"])

    def test_token_cannot_be_reused_for_another_target(self) -> None:
        gate, _, _ = self.make_gate()
        token, _ = self._approved_token(gate)

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "other/tool", decision_token=token, allow_network=True
            )
        self.assertEqual(ctx.exception.code, "TOKEN_MISMATCH")

    def test_token_is_single_use(self) -> None:
        gate, _, _ = self.make_gate()
        token, _ = self._approved_token(gate)
        gate.evaluate("m8ven_score", "acme/tool", decision_token=token, allow_network=True)

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool", decision_token=token, allow_network=True
            )
        self.assertEqual(ctx.exception.code, "TOKEN_MISMATCH")

    def test_tampered_signature_is_rejected(self) -> None:
        gate, _, _ = self.make_gate()
        token, _ = self._approved_token(gate)
        payload_part, signature_part = token.split(".", 1)
        forged = payload_part + "." + ("A" if signature_part[0] != "A" else "B") + signature_part[1:]

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool", decision_token=forged, allow_network=True
            )
        self.assertEqual(ctx.exception.code, "TOKEN_MISMATCH")

    def test_tampered_params_hash_is_rejected(self) -> None:
        gate, _, _ = self.make_gate()
        token, _ = self._approved_token(gate)
        body_part, signature_part = token.split(".", 1)
        body = json.loads(trust_gate._unb64(body_part).decode("utf-8"))
        body["params_hash"] = "0" * 64
        payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        forged = trust_gate._b64(payload) + "." + signature_part

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool", decision_token=forged, allow_network=True
            )
        self.assertEqual(ctx.exception.code, "TOKEN_MISMATCH")

    def test_expired_token_is_rejected(self) -> None:
        clock = _Clock()
        gate, _, _ = self.make_gate(clock=clock, ttl_seconds=60)
        token, _ = self._approved_token(gate)
        clock.advance(61)

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool", decision_token=token, allow_network=True
            )
        self.assertEqual(ctx.exception.code, "TOKEN_EXPIRED")

    def test_missing_decision_is_rejected(self) -> None:
        gate, _, _ = self.make_gate()
        token, blocked = self._approved_token(gate)
        gate._decisions.pop(blocked["decision_id"])

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool", decision_token=token, allow_network=True
            )
        self.assertEqual(ctx.exception.code, "DECISION_NOT_FOUND")

    def test_denied_decision_never_issues_a_token(self) -> None:
        gate, _, _ = self.make_gate()
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        denied = gate.resolve_decision(blocked["decision_id"], "deny")
        self.assertEqual(denied["status"], "denied")
        self.assertIsNone(denied["decision_token"])

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.resolve_decision(blocked["decision_id"], "approve")
        self.assertEqual(ctx.exception.code, "TOKEN_MISMATCH")


class FailClosedTests(GateTestCase):
    """I7: every token anomaly denies; none degrades into a pass."""

    def test_garbage_tokens_are_rejected(self) -> None:
        gate, _, _ = self.make_gate()

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.verify_token("", "m8ven_score", "h")
        self.assertEqual(ctx.exception.code, "TOKEN_MISSING")

        for token in ("not-a-token", "a.b.c", "....", "%%%%.%%%%"):
            with self.subTest(token=token):
                with self.assertRaises(trust_gate.GateError) as ctx:
                    gate.evaluate(
                        "m8ven_score", "acme/tool", decision_token=token,
                        allow_network=True,
                    )
                self.assertEqual(ctx.exception.code, "TOKEN_MISMATCH")

    def test_human_timeout_blocks_approval(self) -> None:
        clock = _Clock()
        gate, _, _ = self.make_gate(clock=clock, ttl_seconds=30)
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        clock.advance(31)

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.resolve_decision(blocked["decision_id"], "approve")
        self.assertEqual(ctx.exception.code, "HUMAN_TIMEOUT")

    def test_unknown_decisions_are_rejected(self) -> None:
        gate, _, _ = self.make_gate()
        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.resolve_decision("d_does_not_exist", "approve")
        self.assertEqual(ctx.exception.code, "DECISION_NOT_FOUND")


class ProxyAndCredentialIsolationTests(GateTestCase):
    """I3: nothing is forwarded without consent, and the key never escapes."""

    def test_closed_gate_forwards_nothing(self) -> None:
        gate, client, _ = self.make_gate()

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate("m8ven_score", "acme/tool", allow_network=False)
        self.assertEqual(ctx.exception.code, "NETWORK_GATE_CLOSED")
        self.assertEqual(client.calls, [])

    def test_explicit_consent_opens_the_gate_for_one_call(self) -> None:
        gate, client, _ = self.make_gate()
        gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0], "https://github.com/acme/tool")
        # the call-scoped grant must be revoked when the proxy call ends
        self.assertFalse(net_gate.gate_state().open)

    def test_per_call_consent_never_leaks_to_the_next_call(self) -> None:
        """L1 regression: allow_network=true is call-scoped, not process-scoped.

        The old implementation opened the process-level gate, so the second
        evaluate() below silently went outbound even with allow_network=False.
        Consent for one call must not consent for the next.
        """
        gate, client, _ = self.make_gate()
        gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        self.assertEqual(len(client.calls), 1)

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate("m8ven_score", "acme/tool", allow_network=False)
        self.assertEqual(ctx.exception.code, "NETWORK_GATE_CLOSED")
        # still exactly one outbound attempt
        self.assertEqual(len(client.calls), 1)

    def test_failed_proxy_call_still_closes_the_gate(self) -> None:
        """A grant revoked on exception: a failed call never leaves the gate open."""
        gate, client, _ = self.make_gate(
            error=M8venError("OUTBOUND_ERROR", "provider exploded mid-call")
        )
        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        self.assertEqual(ctx.exception.code, "OUTBOUND_ERROR")
        self.assertFalse(net_gate.gate_state().open)

    def test_unsupported_operation_is_a_bypass_attempt(self) -> None:
        gate, client, logger = self.make_gate()

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate("raw_http_get", "acme/tool", allow_network=True)
        self.assertEqual(ctx.exception.code, "GATE_BYPASS_ATTEMPT")
        self.assertEqual(client.calls, [])

        events = [json.loads(call.args[0]) for call in logger.info.call_args_list]
        self.assertTrue(any(e["event"] == "gate_bypass_attempt" for e in events))

    def test_api_key_never_appears_in_results_or_audit(self) -> None:
        gate, _, logger = self.make_gate()
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        approved = gate.resolve_decision(blocked["decision_id"], "approve")
        resumed = gate.evaluate(
            "m8ven_score", "acme/tool",
            decision_token=approved["decision_token"], allow_network=True,
        )
        audit_text = "\n".join(call.args[0] for call in logger.info.call_args_list)

        self.assertNotIn(API_KEY, json.dumps(blocked, ensure_ascii=False))
        self.assertNotIn(API_KEY, json.dumps(resumed, ensure_ascii=False))
        self.assertNotIn(API_KEY, audit_text)

    def test_audit_records_fingerprint_not_token_plaintext(self) -> None:
        gate, _, logger = self.make_gate()
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        approved = gate.resolve_decision(blocked["decision_id"], "approve")
        token = approved["decision_token"]
        audit_text = "\n".join(call.args[0] for call in logger.info.call_args_list)

        self.assertNotIn(token, audit_text)
        self.assertIn("token_fingerprint", audit_text)


class HumanBriefHonestyTests(GateTestCase):
    """I4/I5: the hard path is hard, the soft path says it is soft."""

    def test_degraded_relay_is_labelled_as_degraded(self) -> None:
        gate, _, _ = self.make_gate(elicitation_mode="off")
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        brief = result["human_brief"]

        self.assertEqual(brief["delivery"], "agent_relay")
        self.assertFalse(brief["verbatim_present"])
        self.assertIn("relay_disclaimer", brief)
        self.assertTrue(brief["risk_items"])
        self.assertEqual(result["mono"], "agent_relay")

    def test_elicitation_path_is_verbatim_and_agent_gets_no_token(self) -> None:
        seen: list[dict] = []

        def handler(brief: dict) -> str:
            seen.append(brief)
            return "approve"

        gate, _, _ = self.make_gate(
            elicitation_mode="auto", elicitation_handler=handler
        )
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["human_approved"])
        self.assertEqual(result["mono"], "elicitation")
        self.assertIsNone(result["decision_token"])
        self.assertTrue(seen and seen[0]["delivery"] == "elicitation")
        self.assertTrue(seen[0]["verbatim_present"])

    def test_elicitation_denial_stops_the_forward(self) -> None:
        gate, client, _ = self.make_gate(
            elicitation_mode="auto", elicitation_handler=lambda brief: "deny"
        )
        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        self.assertEqual(ctx.exception.code, "HUMAN_DENIED")
        # The evaluation request happened, but no result is handed back.
        self.assertEqual(len(client.calls), 1)

    def test_human_brief_carries_the_actual_risk_items(self) -> None:
        gate, _, _ = self.make_gate(elicitation_mode="off")
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        codes = {item["code"] for item in result["human_brief"]["risk_items"]}

        self.assertIn("FAIL_FINDINGS", codes)
        self.assertIn("GRADE_F", codes)
        self.assertIn("PROVIDER_RED", codes)


class TrustLabelTests(GateTestCase):
    """I6: non-pass labels demand a warning prefix downstream."""

    def test_pass_label_does_not_require_a_prefix(self) -> None:
        gate, _, _ = self.make_gate(PASS_PAYLOAD)
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["trust_label"]["level"], "pass")
        self.assertFalse(result["trust_label"]["require_warning_prefix"])

    def test_warn_label_requires_a_prefix_and_says_why(self) -> None:
        gate, _, _ = self.make_gate(WARN_PAYLOAD)
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        label = result["trust_label"]
        self.assertEqual(label["level"], "warn")
        self.assertTrue(label["require_warning_prefix"])
        self.assertIn("warn", label["label_text"])
        self.assertEqual(label["score"], 72)

    def test_approved_block_label_is_marked_human_approved(self) -> None:
        gate, _, _ = self.make_gate()
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        token = gate.resolve_decision(blocked["decision_id"], "approve")["decision_token"]
        resumed = gate.evaluate(
            "m8ven_score", "acme/tool", decision_token=token, allow_network=True
        )

        self.assertTrue(resumed["trust_label"]["require_warning_prefix"])
        self.assertTrue(resumed["trust_label"]["human_approved"])
        self.assertIn("人类已明确批准", resumed["trust_label"]["label_text"])

    def test_summarize_prompt_encodes_the_prefix_rule(self) -> None:
        from chat_audit_mcp import server

        prompt = server.summarize_chat_range("c", "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")
        self.assertIn("trust_label", prompt)
        self.assertIn("require_warning_prefix", prompt)
        self.assertIn("awaiting_human", prompt)
        self.assertIn("decision_token", prompt)


class WarnPolicyTests(GateTestCase):
    """The warn policy is configuration, not a hard-coded product choice."""

    def test_warn_passes_by_default(self) -> None:
        gate, _, _ = self.make_gate(WARN_PAYLOAD)
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["trust_label"]["level"], "warn")

    def test_warn_can_be_escalated_to_a_human_stop(self) -> None:
        gate, _, _ = self.make_gate(WARN_PAYLOAD, warn_policy="block", elicitation_mode="off")
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        self.assertEqual(result["status"], "awaiting_human")
        self.assertIsNone(result["decision_token"])

    def test_invalid_warn_policy_is_rejected_at_construction(self) -> None:
        with self.assertRaises(ValueError):
            trust_gate.TrustGate(api_key=API_KEY, client=_FakeClient(WARN_PAYLOAD), warn_policy="maybe")


class ServerSurfaceTests(GateTestCase):
    """The gate must actually be on the MCP surface, not only a CLI."""

    def test_trust_tools_are_registered(self) -> None:
        import asyncio

        from chat_audit_mcp import server

        tools = {tool.name: tool for tool in asyncio.run(server.mcp.list_tools())}
        self.assertIn("trust_gate", tools)
        self.assertIn("resolve_decision", tools)
        self.assertFalse(tools["trust_gate"].annotations.read_only_hint)
        self.assertTrue(tools["trust_gate"].annotations.open_world_hint)
        self.assertFalse(tools["resolve_decision"].annotations.open_world_hint)

    def test_gate_error_becomes_a_branchable_result_not_an_exception(self) -> None:
        from chat_audit_mcp import server

        with mock.patch.object(
            server, "_trust_gate_instance",
            trust_gate.TrustGate(
                api_key=API_KEY, client=_FakeClient(BLOCK_PAYLOAD), logger=mock.Mock(),
                elicitation_mode="off",
            ),
        ):
            result = server.trust_gate("not_a_real_operation", "acme/tool")

        self.assertEqual(result["status"], "denied")
        self.assertEqual(result["code"], "GATE_BYPASS_ATTEMPT")
        self.assertFalse(result["proxy_forwarded"])
        self.assertIsNone(result["decision_token"])

    def test_resolve_decision_is_reachable_from_the_mcp_surface(self) -> None:
        from chat_audit_mcp import server

        with mock.patch.object(
            server, "_trust_gate_instance",
            trust_gate.TrustGate(
                api_key=API_KEY, client=_FakeClient(BLOCK_PAYLOAD), logger=mock.Mock(),
                elicitation_mode="off",
            ),
        ):
            blocked = server.trust_gate("m8ven_score", "acme/tool", allow_network=True)
            self.assertEqual(blocked["status"], "awaiting_human")
            approved = server.resolve_decision(blocked["decision_id"], "approve")
            self.assertEqual(approved["status"], "approved")
            self.assertTrue(approved["decision_token"])


class ResumeReplaysTheApprovedVerdictTests(GateTestCase):
    """A human approved *that* block verdict; resume must not dilute it.

    These are the regression tests for the bug where resume re-queried the
    source and handed back a fresher — potentially looser — verdict than the
    one the human actually saw.
    """

    def _blocked_and_token(self, gate):
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        token = gate.resolve_decision(blocked["decision_id"], "approve")["decision_token"]
        return blocked, token

    def test_looser_source_cannot_overwrite_the_approved_verdict(self) -> None:
        gate, client, _ = self.make_gate(BLOCK_PAYLOAD)
        blocked, token = self._blocked_and_token(gate)
        # The source is re-scored as clean between approval and resume.
        client.payload = PASS_PAYLOAD

        resumed = gate.evaluate(
            "m8ven_score", "acme/tool", decision_token=token, allow_network=True
        )

        self.assertEqual(resumed["status"], "ok")
        self.assertEqual(resumed["verdict"]["verdict"], "block")
        self.assertEqual(resumed["verdict_source"], "decision_snapshot")
        self.assertTrue(resumed["trust_label"]["require_warning_prefix"])
        self.assertEqual(resumed["trust_label"]["level"], blocked["verdict"]["verdict"])

    def test_resume_does_not_issue_a_second_outbound_request(self) -> None:
        gate, client, _ = self.make_gate(BLOCK_PAYLOAD)
        _, token = self._blocked_and_token(gate)
        calls_after_approval = len(client.calls)

        gate.evaluate("m8ven_score", "acme/tool", decision_token=token, allow_network=True)

        # One request total: the first call already fetched the data the
        # resume merely releases, so no extra exposure is created.
        self.assertEqual(len(client.calls), calls_after_approval)

    def test_resume_without_a_verdict_snapshot_fails_closed(self) -> None:
        gate, _, _ = self.make_gate(BLOCK_PAYLOAD)
        blocked, token = self._blocked_and_token(gate)
        gate._decisions[blocked["decision_id"]].verdict_obj = None

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool", decision_token=token, allow_network=True
            )
        self.assertEqual(ctx.exception.code, "DECISION_NOT_FOUND")


class ConsentProvenanceHonestyTests(GateTestCase):
    """The gate must not imply 'a human approved' when it cannot know that."""

    def test_degraded_block_marks_consent_as_agent_callable(self) -> None:
        gate, _, _ = self.make_gate(elicitation_mode="off")
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        self.assertEqual(result["consent_provenance"], "agent_callable_tool")
        self.assertFalse(result["consent_verifiable_by_gate"])

    def test_approval_result_states_it_is_not_proof_of_a_human(self) -> None:
        gate, _, _ = self.make_gate(elicitation_mode="off")
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        approved = gate.resolve_decision(blocked["decision_id"], "approve")

        self.assertEqual(approved["consent_provenance"], "agent_callable_tool")
        self.assertFalse(approved["consent_verifiable_by_gate"])
        self.assertIn("不证明真人", approved["consent_note"])

    def test_resume_reports_agent_callable_consent(self) -> None:
        gate, _, _ = self.make_gate(elicitation_mode="off")
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        token = gate.resolve_decision(blocked["decision_id"], "approve")["decision_token"]

        resumed = gate.evaluate(
            "m8ven_score", "acme/tool", decision_token=token, allow_network=True
        )
        self.assertEqual(resumed["consent_provenance"], "agent_callable_tool")
        self.assertFalse(resumed["consent_verifiable_by_gate"])

    def test_elicitation_consent_is_labelled_as_host_handler(self) -> None:
        gate, _, _ = self.make_gate(
            elicitation_mode="auto", elicitation_handler=lambda brief: "approve"
        )
        result = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        self.assertEqual(result["consent_provenance"], "host_elicitation_handler")
        # Still not a proof: the handler is supplied by the host.
        self.assertFalse(result["consent_verifiable_by_gate"])

    def test_results_never_claim_a_verified_human_signature(self) -> None:
        gate, _, logger = self.make_gate(elicitation_mode="off")
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)
        approved = gate.resolve_decision(blocked["decision_id"], "approve")
        resumed = gate.evaluate(
            "m8ven_score", "acme/tool",
            decision_token=approved["decision_token"], allow_network=True,
        )
        blob = json.dumps([blocked, approved, resumed], ensure_ascii=False)

        # The old, misleading provenance string must be gone everywhere,
        # audit log included.
        self.assertNotIn("mcp:resolve_decision", blob)
        self.assertNotIn("mcp:resolve_decision", "\n".join(
            call.args[0] for call in logger.info.call_args_list
        ))


class DegradedFallbackIsAuditedTests(GateTestCase):
    """A silent drop into the soft path is itself a finding, so log it."""

    def _events(self, logger, name: str) -> list[dict]:
        return [
            event for event in (json.loads(call.args[0]) for call in logger.info.call_args_list)
            if event["event"] == name
        ]

    def test_missing_handler_is_recorded_as_unsupported(self) -> None:
        gate, _, logger = self.make_gate(elicitation_mode="auto")
        gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        events = self._events(logger, "elicitation_degraded")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["reason"], "handler_not_injected")
        self.assertEqual(events[0]["code"], "ELICITATION_UNSUPPORTED")
        self.assertFalse(events[0]["handler_injected"])
        self.assertFalse(events[0]["consent_verifiable_by_gate"])

    def test_disabled_mode_is_recorded_with_its_own_reason(self) -> None:
        gate, _, logger = self.make_gate(elicitation_mode="off")
        gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        events = self._events(logger, "elicitation_degraded")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["reason"], "mode_off")
        self.assertEqual(events[0]["code"], "ELICITATION_DISABLED")

    def test_elicitation_success_is_not_logged_as_degraded(self) -> None:
        gate, _, logger = self.make_gate(
            elicitation_mode="auto", elicitation_handler=lambda brief: "approve"
        )
        gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        self.assertEqual(self._events(logger, "elicitation_degraded"), [])


class DecisionInputValidationTests(GateTestCase):
    """Bad input is a caller error, not a human denial."""

    def test_unknown_action_is_not_reported_as_human_denial(self) -> None:
        gate, _, _ = self.make_gate(elicitation_mode="off")
        blocked = gate.evaluate("m8ven_score", "acme/tool", allow_network=True)

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.resolve_decision(blocked["decision_id"], "maybe")
        self.assertEqual(ctx.exception.code, "INVALID_DECISION_ACTION")

    def test_params_cannot_shadow_the_real_target(self) -> None:
        gate, client, _ = self.make_gate(elicitation_mode="off")

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool",
                params={"target": "evil/other"}, allow_network=True,
            )
        self.assertEqual(ctx.exception.code, "PARAMS_RESERVED_KEY")
        self.assertEqual(client.calls, [])

    def test_params_cannot_shadow_the_operation(self) -> None:
        gate, _, _ = self.make_gate(elicitation_mode="off")

        with self.assertRaises(trust_gate.GateError) as ctx:
            gate.evaluate(
                "m8ven_score", "acme/tool",
                params={"operation": "raw_http_get"}, allow_network=True,
            )
        self.assertEqual(ctx.exception.code, "PARAMS_RESERVED_KEY")


if __name__ == "__main__":
    unittest.main()
