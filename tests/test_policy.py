"""Rate limiter and circuit breaker tests, plus the policy-guard ordering."""

import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chat_audit_mcp.network import gate, policy  # noqa: E402


class FixedWindowTests(unittest.TestCase):
    def test_within_limit(self):
        window = policy.FixedWindow(limit=2, window_seconds=60)
        self.assertEqual(window.try_acquire(100.0), (True, 0.0))
        self.assertEqual(window.try_acquire(101.0), (True, 0.0))

    def test_over_limit_with_retry_after(self):
        window = policy.FixedWindow(limit=1, window_seconds=60)
        self.assertEqual(window.try_acquire(100.0), (True, 0.0))
        allowed, wait = window.try_acquire(110.0)
        self.assertFalse(allowed)
        self.assertAlmostEqual(wait, 50.0, places=3)  # 100 + 60 - 110

    def test_window_slides(self):
        window = policy.FixedWindow(limit=1, window_seconds=60)
        self.assertTrue(window.try_acquire(100.0)[0])
        self.assertFalse(window.try_acquire(110.0)[0])
        self.assertTrue(window.try_acquire(160.01)[0])

    def test_invalid_construction(self):
        with self.assertRaises(ValueError):
            policy.FixedWindow(limit=0, window_seconds=60)
        with self.assertRaises(ValueError):
            policy.FixedWindow(limit=1, window_seconds=0)


class RateLimiterTests(unittest.TestCase):
    def test_per_day_window_also_limits(self):
        limiter = policy.RateLimiter(per_minute=100, per_day=2)
        now = time.monotonic()
        self.assertTrue(limiter.try_acquire(now)[0])
        self.assertTrue(limiter.try_acquire(now + 1.0)[0])
        allowed, wait = limiter.try_acquire(now + 2.0)
        self.assertFalse(allowed)
        self.assertGreater(wait, 0.0)

    def test_usage_reports_both_windows(self):
        limiter = policy.RateLimiter(per_minute=5, per_day=10)
        now = time.monotonic()
        limiter.try_acquire(now)
        usage = limiter.usage(now)
        self.assertEqual(usage, {"per_minute": 1, "per_day": 1})


class CircuitBreakerTests(unittest.TestCase):
    def test_opens_after_consecutive_failures(self):
        breaker = policy.CircuitBreaker(max_failures=2, cooldown_seconds=60)
        self.assertEqual(breaker.allow_request(0.0), (True, "closed"))
        breaker.record_failure(1.0)
        self.assertEqual(breaker.allow_request(2.0), (True, "closed"))
        breaker.record_failure(3.0)
        allowed, phase = breaker.allow_request(4.0)
        self.assertFalse(allowed)
        self.assertEqual(phase, "open")

    def test_success_resets_failure_count(self):
        breaker = policy.CircuitBreaker(max_failures=2, cooldown_seconds=60)
        breaker.record_failure(1.0)
        breaker.record_success()
        breaker.record_failure(2.0)
        self.assertEqual(breaker.allow_request(3.0), (True, "closed"))

    def test_half_open_probe_success_closes(self):
        breaker = policy.CircuitBreaker(max_failures=1, cooldown_seconds=10)
        breaker.record_failure(0.0)
        self.assertEqual(breaker.allow_request(1.0), (False, "open"))
        self.assertEqual(breaker.allow_request(11.0), (True, "half_open"))
        breaker.record_success()
        self.assertEqual(breaker.state(), "closed")

    def test_half_open_probe_failure_reopens_immediately(self):
        breaker = policy.CircuitBreaker(max_failures=1, cooldown_seconds=10)
        breaker.record_failure(0.0)
        self.assertEqual(breaker.allow_request(11.0), (True, "half_open"))
        breaker.record_failure(12.0)
        self.assertEqual(breaker.allow_request(13.0), (False, "open"))

    def test_retry_after_seconds(self):
        breaker = policy.CircuitBreaker(max_failures=1, cooldown_seconds=10)
        breaker.record_failure(0.0)
        self.assertAlmostEqual(breaker.retry_after_seconds(1.0), 9.0, places=3)


class PolicyGuardOrderTests(unittest.TestCase):
    def setUp(self):
        gate.close_gate()
        self._saved_env = os.environ.pop(gate.GATE_ENV, None)

    def tearDown(self):
        gate.close_gate()
        if self._saved_env is None:
            os.environ.pop(gate.GATE_ENV, None)
        else:
            os.environ[gate.GATE_ENV] = self._saved_env

    def test_gate_closed_wins_first(self):
        guard = policy.PolicyGuard(
            limiter=policy.RateLimiter(per_minute=100, per_day=1000),
            breaker=policy.CircuitBreaker(),
        )
        decision = guard.allow(time.monotonic())
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "gate_closed")

    def test_rate_limit_checked_after_gate(self):
        gate.open_gate(consent_by="test")
        limiter = policy.RateLimiter(per_minute=1, per_day=1000)
        guard = policy.PolicyGuard(limiter=limiter, breaker=policy.CircuitBreaker())
        now = time.monotonic()
        self.assertTrue(guard.allow(now).allowed)
        decision = guard.allow(now + 1.0)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "rate_limited")
        self.assertGreater(decision.retry_after_seconds, 0.0)

    def test_circuit_breaker_checked_after_rate(self):
        gate.open_gate(consent_by="test")
        limiter = policy.RateLimiter(per_minute=100, per_day=1000)
        breaker = policy.CircuitBreaker(max_failures=1, cooldown_seconds=60)
        guard = policy.PolicyGuard(limiter=limiter, breaker=breaker)
        now = time.monotonic()
        self.assertTrue(guard.allow(now).allowed)
        breaker.record_failure(now)
        decision = guard.allow(now + 1.0)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "circuit_open")

    def test_all_clear_when_everything_open(self):
        gate.open_gate(consent_by="test")
        guard = policy.default_guard()
        decision = guard.allow(time.monotonic())
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "ok")


if __name__ == "__main__":
    unittest.main()
