"""Trust-gate tests: verdict rules, barrier ordering, CLI exit codes.

No real network traffic: the M8ven client is exercised against a mocked
egress transport, and the CLI is exercised against a mocked client.
"""

import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp import m8ven, trust_check  # noqa: E402
from chat_audit_mcp.network import audit, gate, policy, untrusted  # noqa: E402


def _payload(**overrides):
    base = {
        "score": 89,
        "grade": "B",
        "verdict": "yellow",
        "verdict_reason": "Code clean but no adoption track record yet",
        "badge_state": "caution",
        "findings_summary": {"pass": 17, "info": 4, "warn": 0, "fail": 0},
        "cached_at": "2026-12-03T07:40:21+00:00",
    }
    base.update(overrides)
    return base


class ToVerdictTests(unittest.TestCase):
    def test_high_score_without_warnings_passes(self):
        verdict = trust_check.to_verdict(_payload(verdict="green"))
        self.assertEqual(verdict.verdict, "pass")
        self.assertEqual(verdict.exit_code(), 0)
        self.assertEqual(verdict.score, 89)

    def test_fail_findings_block(self):
        verdict = trust_check.to_verdict(
            _payload(findings_summary={"pass": 10, "warn": 0, "fail": 1})
        )
        self.assertEqual(verdict.verdict, "block")

    def test_grade_d_blocks(self):
        self.assertEqual(
            trust_check.to_verdict(_payload(grade="D")).verdict, "block"
        )

    def test_low_score_blocks(self):
        self.assertEqual(
            trust_check.to_verdict(_payload(score=55, grade="D")).verdict,
            "block",
        )

    def test_mid_score_warns(self):
        verdict = trust_check.to_verdict(
            _payload(score=72, grade="C", verdict="green")
        )
        self.assertEqual(verdict.verdict, "warn")
        self.assertEqual(verdict.exit_code(), 1)

    def test_yellow_warns_even_with_high_score(self):
        # M8ven: 89/B but yellow (no adoption) — project rules stay
        # conservative and demote to warn.
        verdict = trust_check.to_verdict(_payload())
        self.assertEqual(verdict.verdict, "warn")
        self.assertIn("人工审查", verdict.reason)

    def test_warn_findings_warn(self):
        verdict = trust_check.to_verdict(
            _payload(
                verdict="green",
                findings_summary={"pass": 10, "warn": 2, "fail": 0},
            )
        )
        self.assertEqual(verdict.verdict, "warn")

    def test_missing_score_blocks(self):
        verdict = trust_check.to_verdict({"foo": "bar"})
        self.assertEqual(verdict.verdict, "block")
        self.assertIsNone(verdict.score)

    def test_non_dict_payload_blocks(self):
        self.assertEqual(trust_check.to_verdict(["list"]).verdict, "block")

    def test_thresholds_are_configurable(self):
        verdict = trust_check.to_verdict(
            _payload(score=85, verdict="green"),
            pass_threshold=90, warn_threshold=70,
        )
        self.assertEqual(verdict.verdict, "warn")
        self.assertEqual(verdict.exit_code(), 1)

    def test_block_exit_code_is_2(self):
        verdict = trust_check.to_verdict(_payload(score=20, grade="F"))
        self.assertEqual(verdict.exit_code(), 2)


class NormalizeRepoTests(unittest.TestCase):
    def test_url_passthrough(self):
        self.assertEqual(
            trust_check.normalize_repo("https://github.com/a/b/"),
            "https://github.com/a/b",
        )

    def test_owner_repo_form(self):
        self.assertEqual(
            trust_check.normalize_repo("a/b"), "https://github.com/a/b"
        )


class M8venClientBarrierTests(unittest.TestCase):
    def setUp(self):
        gate.close_gate()

    def tearDown(self):
        gate.close_gate()

    def _http(self, status, body=b"{}"):
        return m8ven.egress.HttpResult(
            url="https://m8ven.ai/api/mcp/score?url=x",
            status=status, headers={}, body=body, redirects=0,
        )

    def test_closed_gate_blocks_before_any_network_call(self):
        client = m8ven.M8venClient()
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url"
        ) as fetch_mock:
            with self.assertRaises(gate.GateClosedError):
                client.score("https://github.com/a/b")
        fetch_mock.assert_not_called()

    def test_ok_response_is_wrapped_untrusted(self):
        gate.open_gate(consent_by="test")
        client = m8ven.M8venClient()
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url",
            return_value=self._http(200, b'{"score": 89, "grade": "B"}'),
        ):
            data = client.score("https://github.com/a/b")
        self.assertIsInstance(data, untrusted.UntrustedData)
        self.assertEqual(data.payload["score"], 89)
        self.assertFalse(data.as_dict()["trusted"])

    def test_429_trips_the_breaker(self):
        gate.open_gate(consent_by="test")
        guard = policy.PolicyGuard(
            limiter=policy.RateLimiter(per_minute=100, per_day=1000),
            breaker=policy.CircuitBreaker(max_failures=1, cooldown_seconds=60),
        )
        client = m8ven.M8venClient(guard=guard)
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url",
            return_value=self._http(429),
        ):
            with self.assertRaises(m8ven.M8venError) as ctx:
                client.score("https://github.com/a/b")
            self.assertEqual(ctx.exception.code, "RATE_LIMITED_BY_PROVIDER")
        self.assertEqual(guard.breaker.state(), "open")

    def test_404_is_not_a_breaker_failure(self):
        gate.open_gate(consent_by="test")
        guard = policy.PolicyGuard(
            limiter=policy.RateLimiter(per_minute=100, per_day=1000),
            breaker=policy.CircuitBreaker(max_failures=1, cooldown_seconds=60),
        )
        client = m8ven.M8venClient(guard=guard)
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url",
            return_value=self._http(404),
        ):
            with self.assertRaises(m8ven.M8venError) as ctx:
                client.score("https://github.com/a/b")
            self.assertEqual(ctx.exception.code, "NOT_FOUND")
        self.assertEqual(guard.breaker.state(), "closed")

    def test_401_does_not_trip_the_breaker(self):
        gate.open_gate(consent_by="test")
        guard = policy.PolicyGuard(
            limiter=policy.RateLimiter(per_minute=100, per_day=1000),
            breaker=policy.CircuitBreaker(max_failures=1, cooldown_seconds=60),
        )
        client = m8ven.M8venClient(api_key="m8v_wrong", guard=guard)
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url",
            return_value=self._http(401),
        ):
            with self.assertRaises(m8ven.M8venError) as ctx:
                client.score("https://github.com/a/b")
            self.assertEqual(ctx.exception.code, "AUTH_REQUIRED")
        self.assertEqual(guard.breaker.state(), "closed")

    def test_audit_log_never_contains_the_api_key(self):
        gate.open_gate(consent_by="test")
        stream = io.StringIO()
        logger = audit.AuditLogger(stream=stream)
        client = m8ven.M8venClient(api_key="m8v_supersecret", logger=logger)
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url",
            return_value=self._http(200, b'{"score": 89}'),
        ):
            client.score("https://github.com/a/b")
        text = stream.getvalue()
        self.assertNotIn("m8v_supersecret", text)
        self.assertNotIn("Bearer", text)
        self.assertIn("m8ven.ai", text)
        # consent provenance is recorded
        self.assertIn("test", text)

    def test_outbound_error_trips_breaker(self):
        gate.open_gate(consent_by="test")
        guard = policy.PolicyGuard(
            limiter=policy.RateLimiter(per_minute=100, per_day=1000),
            breaker=policy.CircuitBreaker(max_failures=1, cooldown_seconds=60),
        )
        client = m8ven.M8venClient(guard=guard)
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url",
            side_effect=m8ven.egress.OutboundError("dns failure"),
        ):
            with self.assertRaises(m8ven.M8venError) as ctx:
                client.score("https://github.com/a/b")
            self.assertEqual(ctx.exception.code, "OUTBOUND_ERROR")
        self.assertEqual(guard.breaker.state(), "open")


class CliExitCodeTests(unittest.TestCase):
    def setUp(self):
        gate.close_gate()

    def tearDown(self):
        gate.close_gate()

    def _run_main(self, argv, *, patch_score=None):
        def fake_score(self, repo_url):
            return untrusted.wrap_untrusted(
                patch_score, source="m8ven.score", source_url="u",
                retrieved_at_utc="2026-12-03T10:00:00Z",
            )

        def fake_history(self, repo_url, days=30):
            return untrusted.wrap_untrusted(
                [], source="m8ven.history", source_url="u",
                retrieved_at_utc="2026-12-03T10:00:00Z",
            )

        with mock.patch.object(m8ven.M8venClient, "score", fake_score), \
                mock.patch.object(m8ven.M8venClient, "history", fake_history):
            return trust_check.main(argv)

    def test_pass_exit_code_0(self):
        code = self._run_main(
            ["https://github.com/a/b", "--allow-network", "--days", "0"],
            patch_score=_payload(verdict="green"),
        )
        self.assertEqual(code, 0)

    def test_warn_exit_code_1(self):
        code = self._run_main(
            ["https://github.com/a/b", "--allow-network", "--days", "0"],
            patch_score=_payload(),
        )
        self.assertEqual(code, 1)

    def test_block_exit_code_2(self):
        code = self._run_main(
            ["https://github.com/a/b", "--allow-network", "--days", "0"],
            patch_score=_payload(score=20, grade="F"),
        )
        self.assertEqual(code, 2)

    def test_closed_gate_exit_code_3(self):
        # No --allow-network and no mocks: the real client must hit the
        # closed gate before any network call and main returns 3.
        with mock.patch(
            "chat_audit_mcp.network.egress.fetch_url"
        ) as fetch_mock:
            code = trust_check.main(["https://github.com/a/b", "--days", "0"])
        self.assertEqual(code, 3)
        fetch_mock.assert_not_called()

    def test_json_output_is_machine_readable_and_honest(self):
        buf = io.StringIO()
        with mock.patch.object(sys, "stdout", buf):
            code = self._run_main(
                ["https://github.com/a/b", "--allow-network",
                 "--json", "--days", "0"],
                patch_score=_payload(verdict="green"),
            )
        self.assertEqual(code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["verdict"]["verdict"], "pass")
        self.assertEqual(
            parsed["rules"]["rule_source"],
            "chat-audit-mcp project-defined rules, not an M8ven official verdict",
        )
        self.assertEqual(len(parsed["honesty"]), 3)
        self.assertEqual(parsed["network_requests"], 1)

    def test_threshold_argument_validation(self):
        code = self._run_main(
            ["https://github.com/a/b", "--pass-threshold", "50",
             "--warn-threshold", "80"],
        )
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main()
