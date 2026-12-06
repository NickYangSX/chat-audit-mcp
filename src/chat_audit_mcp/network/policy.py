"""Rate limiting and circuit breaking for outbound requests.

Both are enforced BEFORE any socket work. A request that is rate-limited or
cut off by an open circuit never reaches the network, so the protections
cannot be bypassed by "the request was already sent".
"""

from __future__ import annotations

import dataclasses
import time

from chat_audit_mcp.network.gate import gate_state


class RateLimitExceeded(RuntimeError):
    """Raised when a local rate limit trips."""

    def __init__(self, message: str, retry_after_seconds: float):
        super().__init__(message)
        self.code = "RATE_LIMITED"
        self.retry_after_seconds = retry_after_seconds


class CircuitOpenError(RuntimeError):
    """Raised when the circuit breaker is open."""

    def __init__(self, message: str, retry_after_seconds: float):
        super().__init__(message)
        self.code = "CIRCUIT_OPEN"
        self.retry_after_seconds = retry_after_seconds


class FixedWindow:
    """Count requests inside a fixed sliding window."""

    def __init__(self, limit: int, window_seconds: float):
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self.limit = limit
        self.window_seconds = window_seconds
        self._stamps: list[float] = []

    def check(self, now: float) -> tuple[bool, float]:
        """Check availability without consuming a slot."""
        cutoff = now - self.window_seconds
        self._stamps = [stamp for stamp in self._stamps if stamp > cutoff]
        if len(self._stamps) >= self.limit:
            return False, max(self._stamps[0] + self.window_seconds - now, 0.0)
        return True, 0.0

    def commit(self, now: float) -> None:
        """Consume one slot. Call only after every window has been checked."""
        self._stamps.append(now)

    def try_acquire(self, now: float) -> tuple[bool, float]:
        """Return (allowed, retry_after_seconds)."""
        allowed, wait = self.check(now)
        if allowed:
            self.commit(now)
        return allowed, wait

    def used(self, now: float) -> int:
        cutoff = now - self.window_seconds
        self._stamps = [stamp for stamp in self._stamps if stamp > cutoff]
        return len(self._stamps)


class RateLimiter:
    """Two fixed windows: per-minute and per-day, both checked per request."""

    def __init__(
        self,
        per_minute: int = 3,
        per_day: int = 20,
    ):
        self.per_minute = FixedWindow(per_minute, 60.0)
        self.per_day = FixedWindow(per_day, 24 * 60 * 60.0)
        self._limits = {
            "per_minute": (per_minute, self.per_minute),
            "per_day": (per_day, self.per_day),
        }

    def try_acquire(self, now: float) -> tuple[bool, float]:
        """Return (allowed, retry_after_seconds) honoring both windows.

        Check every window first, then commit to all of them only when the
        whole request is allowed. A request rejected by the per-minute window
        must not silently consume a per-day slot.
        """
        retry_after = 0.0
        for name, (limit, window) in self._limits.items():
            allowed, wait = window.check(now)
            if not allowed:
                retry_after = max(retry_after, wait)
        if retry_after:
            return False, retry_after
        for name, (limit, window) in self._limits.items():
            window.commit(now)
        return True, 0.0

    def usage(self, now: float) -> dict[str, int]:
        return {
            name: window.used(now) for name, (_, window) in self._limits.items()
        }


class CircuitBreaker:
    """Open after N consecutive failures; auto half-open after a cooldown.

    States: closed -> (N failures) -> open -> (cooldown) -> half_open ->
    (one probe) -> closed on success / open on failure.
    """

    def __init__(self, max_failures: int = 3, cooldown_seconds: float = 60.0):
        if max_failures < 1:
            raise ValueError("max_failures must be >= 1")
        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be > 0")
        self.max_failures = max_failures
        self.cooldown_seconds = cooldown_seconds
        self._state = "closed"
        self._opened_at: float | None = None
        self._failure_count = 0

    def allow_request(self, now: float) -> tuple[bool, str]:
        """Return (allowed, phase) where phase in closed/open/half_open."""
        if self._state == "open":
            if now - (self._opened_at or 0.0) < self.cooldown_seconds:
                return False, "open"
            self._state = "half_open"
            return True, "half_open"
        return True, self._state

    def record_success(self) -> None:
        self._state = "closed"
        self._opened_at = None
        self._failure_count = 0

    def record_failure(self, now: float) -> None:
        if self._state == "half_open":
            # The probe failed: reopen immediately instead of forgiving N-1
            # more failures.
            self._state = "open"
            self._opened_at = now
            return
        self._failure_count += 1
        if self._failure_count >= self.max_failures:
            self._state = "open"
            self._opened_at = now
            self._failure_count = 0

    def state(self) -> str:
        return self._state

    def retry_after_seconds(self, now: float) -> float:
        if self._state != "open" or self._opened_at is None:
            return 0.0
        return max(self._opened_at + self.cooldown_seconds - now, 0.0)


@dataclasses.dataclass(frozen=True)
class PolicyDecision:
    """Outcome of the pre-flight policy check."""

    allowed: bool
    reason: str  # "ok" | "gate_closed" | "rate_limited" | "circuit_open"
    retry_after_seconds: float
    detail: str


class PolicyGuard:
    """Run the gate + rate limiter + circuit breaker in order."""

    def __init__(self, limiter: RateLimiter, breaker: CircuitBreaker):
        self.limiter = limiter
        self.breaker = breaker

    def allow(self, now: float) -> PolicyDecision:
        # Order matters for the "a rejected request consumes nothing" rule:
        # gate -> breaker -> limiter. The breaker check must come BEFORE the
        # limiter commits slots, otherwise every request rejected by an open
        # circuit silently burns rate-limit quota without reaching the network.
        gate = gate_state()
        if not gate.open:
            return PolicyDecision(
                False, "gate_closed", 0.0,
                "network gate is closed; open it with --allow-network or "
                "CHAT_AUDIT_NETWORK_GATE=open",
            )
        allowed, phase = self.breaker.allow_request(now)
        if not allowed:
            wait = self.breaker.retry_after_seconds(now)
            return PolicyDecision(
                False, "circuit_open", wait,
                f"circuit breaker open; retry in {wait:.0f}s",
            )
        allowed, wait = self.limiter.try_acquire(now)
        if not allowed:
            return PolicyDecision(
                False, "rate_limited", wait,
                f"local rate limit reached; retry in {wait:.0f}s",
            )
        return PolicyDecision(True, "ok", 0.0, f"phase={phase}")

    def snapshot(self, now: float) -> dict[str, object]:
        return {
            "gate": {"open": gate_state().open},
            "rate_limiter": self.limiter.usage(now),
            "circuit_breaker": self.breaker.state(),
        }


_default_guard: PolicyGuard | None = None


def default_guard() -> PolicyGuard:
    """Process-wide default guard (per-minute/per-day limits, breaker 3/60)."""
    global _default_guard
    if _default_guard is None:
        _default_guard = PolicyGuard(
            limiter=RateLimiter(per_minute=3, per_day=20),
            breaker=CircuitBreaker(max_failures=3, cooldown_seconds=60.0),
        )
    return _default_guard
