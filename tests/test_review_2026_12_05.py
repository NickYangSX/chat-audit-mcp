"""Regression tests for the 2026-12-05 code review fixes.

Each test pins one fixed bug so it cannot silently regress. The point of these
is that the *original* suite could not see these bugs at all: CI can only run
the tests that exist, so "CI runs the tests" is not a substitute for writing
them.

Pinned here:
1. a skipped source does not degrade the posture;
2. commit-count cannot contradict a metadata-proven stale repository;
3. an unparseable pushed_at is reported, not silently skipped;
4. 404 is NO_DATA (not a source failure) and GitHub's 403 quota signal is a
   rate limit (not a denial);
5. a circuit-open rejection consumes no rate-limit quota;
6. every outbound decision is audited, and A-line failures feed the breaker;
7. an oversized response body raises instead of truncating silently.
"""

from __future__ import annotations

import json
import sys
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packages" / "evidence-mcp" / "src"))

from chat_audit_mcp.network import egress, policy  # noqa: E402
from chat_audit_mcp.network import gate as net_gate  # noqa: E402
from chat_audit_mcp.profile import Fact, FactType, SourceFetchStatus  # noqa: E402
from chat_audit_mcp.profile.fusion import fuse  # noqa: E402
from chat_audit_mcp.profile.github_fetcher import GitHubFetcher  # noqa: E402
from chat_audit_mcp.profile.osv_fetcher import OSVFetcher  # noqa: E402


class _Result:
    def __init__(self, status: int, obj: object, headers: dict | None = None):
        self.status = status
        self.body = json.dumps(obj).encode("utf-8")
        self.url = "https://example.invalid/x"
        self.headers = headers or {}
        self.redirects = 0


def _guard(*, max_failures: int = 10) -> policy.PolicyGuard:
    return policy.PolicyGuard(
        policy.RateLimiter(per_minute=100, per_day=200),
        policy.CircuitBreaker(max_failures=max_failures, cooldown_seconds=600.0),
    )


class _CapturingLogger:
    """AuditLogger stand-in capturing every event."""

    def __init__(self):
        self.events: list = []

    def log(self, event) -> None:
        self.events.append(event)


class FusionRegressionTests(unittest.TestCase):
    @staticmethod
    def _wrapped(payload: object) -> dict:
        return {"trusted": False, "payload": payload, "source": "test"}

    def test_skipped_source_does_not_degrade_posture(self) -> None:
        facts = [
            Fact(FactType.REPO_METADATA, "api.github.com", SourceFetchStatus.OK,
                 self._wrapped({"pushed_at": "2026-12-01T00:00:00Z"}), "t"),
            Fact(FactType.COMMIT_COUNT, "api.github.com", SourceFetchStatus.OK,
                 self._wrapped({"count_in_last_page": 5}), "t"),
            Fact(FactType.CVE_LIST, "api.osv.dev", SourceFetchStatus.SKIPPED,
                 None, "t", error="no package target supplied"),
        ]
        result = fuse(facts)
        self.assertEqual(result["posture"], "pass")
        self.assertEqual(result["skipped_sources"], ["cve_list"])
        self.assertNotIn(
            "insufficient_evidence",
            [i["inference_type"] for i in result["inferences"]],
        )

    def test_stale_metadata_suppresses_commit_activity_inference(self) -> None:
        facts = [
            Fact(FactType.REPO_METADATA, "api.github.com", SourceFetchStatus.OK,
                 self._wrapped({"pushed_at": "2025-01-01T00:00:00Z"}), "t"),
            Fact(FactType.COMMIT_COUNT, "api.github.com", SourceFetchStatus.OK,
                 self._wrapped({"count_in_last_page": 100}), "t"),
            Fact(FactType.CVE_LIST, "api.osv.dev", SourceFetchStatus.OK,
                 self._wrapped({"count": 0, "vulns": []}), "t"),
        ]
        types = [i["inference_type"] for i in fuse(facts)["inferences"]]
        self.assertIn("maintenance_stale", types)
        self.assertNotIn("maintenance_active", types)

    def test_unparseable_pushed_at_is_reported_not_skipped(self) -> None:
        facts = [
            Fact(FactType.REPO_METADATA, "api.github.com", SourceFetchStatus.OK,
                 self._wrapped({"pushed_at": "not-a-date"}), "t"),
            Fact(FactType.CVE_LIST, "api.osv.dev", SourceFetchStatus.OK,
                 self._wrapped({"count": 0, "vulns": []}), "t"),
        ]
        result = fuse(facts)
        self.assertEqual(result["posture"], "warn")
        insufficient = [
            i for i in result["inferences"]
            if i["inference_type"] == "insufficient_evidence"
        ]
        self.assertTrue(insufficient)
        self.assertIn("unparseable_pushed_at", insufficient[0]["statement"])


class FetcherClassificationTests(unittest.TestCase):
    def setUp(self) -> None:
        net_gate.open_gate(consent_by="test")
        self.addCleanup(net_gate.close_gate)
        self.guard = _guard()

    def test_404_is_no_data_not_source_failure(self) -> None:
        f = GitHubFetcher(
            guard=self.guard, fetcher=lambda req: _Result(404, {})
        ).metadata("a/b")
        self.assertEqual(f.fetch_status, SourceFetchStatus.NO_DATA)

    def test_osv_404_is_no_data(self) -> None:
        f = OSVFetcher(
            guard=self.guard, fetcher=lambda req: _Result(404, {})
        ).vulnerabilities("PyPI:pkg")
        self.assertEqual(f.fetch_status, SourceFetchStatus.NO_DATA)

    def test_github_403_quota_exhaustion_is_rate_limited(self) -> None:
        headers = {"x-ratelimit-remaining": "0"}
        f = GitHubFetcher(
            guard=self.guard, fetcher=lambda req: _Result(403, {}, headers)
        ).metadata("a/b")
        self.assertEqual(f.fetch_status, SourceFetchStatus.RATE_LIMITED)

    def test_403_without_quota_header_stays_denied(self) -> None:
        f = GitHubFetcher(
            guard=self.guard, fetcher=lambda req: _Result(403, {})
        ).metadata("a/b")
        self.assertEqual(f.fetch_status, SourceFetchStatus.DENIED)


class PolicyQuotaTests(unittest.TestCase):
    def test_open_circuit_does_not_consume_rate_limit(self) -> None:
        net_gate.open_gate(consent_by="test")
        self.addCleanup(net_gate.close_gate)
        limiter = policy.RateLimiter(per_minute=100, per_day=1000)
        breaker = policy.CircuitBreaker(max_failures=1, cooldown_seconds=600.0)
        guard = policy.PolicyGuard(limiter=limiter, breaker=breaker)
        now = time.monotonic()
        self.assertTrue(guard.allow(now).allowed)
        breaker.record_failure(now)
        before = limiter.usage(now)
        for i in range(5):
            decision = guard.allow(now + 1.0 + i)
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.reason, "circuit_open")
        self.assertEqual(
            limiter.usage(now + 6.0), before,
            "a circuit-open rejection consumed rate-limit quota",
        )


class FetcherAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        net_gate.open_gate(consent_by="test-audit")
        self.addCleanup(net_gate.close_gate)

    def test_successful_outbound_is_audited_once(self) -> None:
        logger = _CapturingLogger()
        fetcher = GitHubFetcher(
            guard=_guard(), logger=logger,
            fetcher=lambda req: _Result(200, {"full_name": "a/b"}),
        )
        fetcher.metadata("a/b")
        self.assertEqual(len(logger.events), 1)
        event = logger.events[0]
        self.assertEqual(event.result, "ok")
        self.assertEqual(event.consent_by, "test-audit")
        self.assertEqual(event.target, "a/b")

    def test_failed_source_is_audited_and_trips_breaker(self) -> None:
        logger = _CapturingLogger()
        guard = _guard(max_failures=1)

        def boom(req):
            raise RuntimeError("network down")

        f = GitHubFetcher(guard=guard, logger=logger, fetcher=boom).metadata("a/b")
        self.assertEqual(f.fetch_status, SourceFetchStatus.FAILED)
        self.assertEqual(len(logger.events), 1)
        self.assertEqual(logger.events[0].result, "outbound_error")
        self.assertEqual(guard.breaker.state(), "open")


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body
        self.status = 200
        self.headers: dict = {}
        self._url = "https://api.github.com/repos/a/b"

    def geturl(self) -> str:
        return self._url

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False


class _FakeOpener:
    def __init__(self, response: _FakeResponse):
        self._response = response

    def open(self, request, timeout=None):
        return self._response


class EgressTruncationTests(unittest.TestCase):
    def setUp(self) -> None:
        net_gate.open_gate(consent_by="test")
        self.addCleanup(net_gate.close_gate)

    def test_oversized_body_raises_instead_of_truncating(self) -> None:
        oversized = b"x" * (egress._MAX_BODY_BYTES + 1)
        opener = _FakeOpener(_FakeResponse(oversized))
        with mock.patch.object(
            urllib.request, "build_opener", return_value=opener
        ):
            with self.assertRaises(egress.OutboundError) as ctx:
                egress.fetch_url("github.repo", owner="a", repo="b")
        self.assertIn("limit", str(ctx.exception))

    def test_body_exactly_at_limit_is_returned_intact(self) -> None:
        exact = b"y" * egress._MAX_BODY_BYTES
        opener = _FakeOpener(_FakeResponse(exact))
        with mock.patch.object(
            urllib.request, "build_opener", return_value=opener
        ):
            result = egress.fetch_url("github.repo", owner="a", repo="b")
        self.assertEqual(len(result.body), egress._MAX_BODY_BYTES)


if __name__ == "__main__":
    unittest.main()
