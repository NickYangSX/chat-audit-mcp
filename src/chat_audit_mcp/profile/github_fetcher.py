"""GitHub source fetcher for repository profiling (reviewer line A).

Designed to mirror ``M8venClient``'s discipline: the network gate + policy
guard are consulted, the request goes through the ``OutboundRequest`` intent
abstraction (chat content is structurally absent), and the response is wrapped
as untrusted data before it becomes a fact.

The fetcher never lets a source failure escape. Every outcome — success, rate
limit, denial, transport error, or unexpected shape — becomes a :class:`Fact`
with an explicit :class:`SourceFetchStatus` so one broken source cannot take
down the whole profile.
"""

from __future__ import annotations

import json
import time
from typing import Any

from ..network import audit, egress, policy, untrusted
from ..network.gate import gate_state
from .evidence import Fact, FactType, SourceFetchStatus

_SOURCE = "api.github.com"


def _utc_now() -> str:
    return audit.utc_now_iso()


def _error_fact(
    fact_type: FactType, status: SourceFetchStatus, reason: str
) -> Fact:
    return Fact(
        fact_type=fact_type,
        source=_SOURCE,
        fetch_status=status,
        value=None,
        retrieved_at_utc=_utc_now(),
        error=reason,
    )


class GitHubFetcher:
    """Fetch repository metadata and recent commit count from GitHub.

    Both calls use anonymous access (no API key), so there is no credential
    in the gate process to isolate. The anonymous rate limit is surfaced as
    ``RATE_LIMITED`` rather than crash.
    """

    def __init__(
        self,
        *,
        guard: policy.PolicyGuard | None = None,
        logger: audit.AuditLogger | None = None,
        fetcher: Any = None,   # injectable for tests (callable(req) -> HttpResult)
    ):
        self.guard = guard or policy.default_guard()
        self.logger = logger or audit.default_logger()
        self._fetch = fetcher or egress.execute_outbound

    def _log(
        self,
        action: str,
        target: str,
        result: str,
        *,
        http_status: int | None,
        bytes_received: int,
        duration_ms: int,
        detail: str,
    ) -> None:
        # One structured audit line per outbound decision, mirroring
        # M8venClient's discipline. The target is format-validated
        # (owner/repo), so it carries no query string and needs no redaction.
        self.logger.log(
            audit.AuditEvent(
                action=action,
                endpoint_key=action,
                target=target,
                consent_by=gate_state().consent_by,
                result=result,
                http_status=http_status,
                bytes_received=bytes_received,
                duration_ms=duration_ms,
                detail=detail,
            )
        )

    def _run(self, action: str, target: str) -> tuple[SourceFetchStatus, Any, str]:
        """Return (status, payload, error). All source errors are contained.

        Mirrors :class:`M8venClient`: every outcome is audited, and
        provider-health failures (transport error / 5xx / 429 / bad payload)
        feed the circuit breaker; credential denials do not.
        """
        # Build the request BEFORE consuming quota: a target that fails format
        # validation must not burn a rate-limit slot.
        try:
            req = egress.build_outbound_request(action, target)
        except egress.EgressBlockedError as exc:
            self._log(action, target, "egress_blocked",
                      http_status=None, bytes_received=0, duration_ms=0,
                      detail=str(exc))
            return SourceFetchStatus.FAILED, None, str(exc)

        decision = self.guard.allow(time.monotonic())
        if not decision.allowed:
            self._log(action, target, decision.reason,
                      http_status=None, bytes_received=0, duration_ms=0,
                      detail=decision.detail)
            if decision.reason == "gate_closed":
                return SourceFetchStatus.DENIED, None, "network gate closed"
            return SourceFetchStatus.RATE_LIMITED, None, decision.detail

        started = time.monotonic()
        try:
            result = self._fetch(req)
        except Exception as exc:  # source isolation: never let one source crash A
            self.guard.breaker.record_failure(time.monotonic())
            self._log(action, target, "outbound_error",
                      http_status=None, bytes_received=0,
                      duration_ms=int((time.monotonic() - started) * 1000),
                      detail=f"{type(exc).__name__}: {exc}")
            return SourceFetchStatus.FAILED, None, f"{type(exc).__name__}: {exc}"

        duration_ms = int((time.monotonic() - started) * 1000)
        status_code: int = result.status
        body: bytes = result.body

        def _finish(
            fetch_status: SourceFetchStatus,
            error: str,
            *,
            audit_result: str,
            trip_breaker: bool,
        ) -> tuple[SourceFetchStatus, Any, str]:
            if trip_breaker:
                self.guard.breaker.record_failure(time.monotonic())
            self._log(action, target, audit_result,
                      http_status=status_code, bytes_received=len(body),
                      duration_ms=duration_ms, detail=error)
            return fetch_status, None, error

        if status_code == 429:
            return _finish(SourceFetchStatus.RATE_LIMITED, "provider rate-limited",
                           audit_result="rate_limited", trip_breaker=True)
        if status_code in (401, 403):
            # GitHub signals anonymous quota exhaustion with 403 plus
            # X-RateLimit-Remaining: 0 — that is a rate limit, not a denial.
            remaining = result.headers.get("x-ratelimit-remaining", "")
            if status_code == 403 and remaining == "0":
                return _finish(
                    SourceFetchStatus.RATE_LIMITED,
                    "provider rate-limited (403, quota exhausted)",
                    audit_result="rate_limited", trip_breaker=True,
                )
            return _finish(SourceFetchStatus.DENIED, "provider denied request",
                           audit_result="provider_denied", trip_breaker=False)
        if status_code == 404:
            # No record for the target — materially different from the source
            # being down.
            return _finish(SourceFetchStatus.NO_DATA,
                           "source has no record for this target",
                           audit_result="no_data", trip_breaker=False)
        if status_code >= 500:
            return _finish(SourceFetchStatus.FAILED, f"provider HTTP {status_code}",
                           audit_result="http_error", trip_breaker=True)
        if status_code != 200:
            return _finish(SourceFetchStatus.FAILED, f"unexpected HTTP {status_code}",
                           audit_result="http_error", trip_breaker=False)

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return _finish(SourceFetchStatus.FAILED, f"non-JSON response: {exc}",
                           audit_result="http_error", trip_breaker=True)
        self.guard.breaker.record_success()
        self._log(action, target, "ok",
                  http_status=status_code, bytes_received=len(body),
                  duration_ms=duration_ms, detail="ok")
        return SourceFetchStatus.OK, payload, ""

    def metadata(self, repo: str) -> Fact:
        """Fetch objective repository metadata (stars/forks/pushed_at/age)."""
        status, payload, error = self._run("github_repo_metadata", repo)
        if status is not SourceFetchStatus.OK:
            return _error_fact(FactType.REPO_METADATA, status, error)

        # Only scalar metadata. Never copy description/readme text into facts:
        # that is untrusted prose and could carry injected instructions.
        # Every field is type-checked: an untrusted payload must not smuggle
        # nested objects into a "scalar" slot, and bool("false") would flip
        # the meaning of `archived`.
        safe = {
            "full_name": _as_str(payload, "full_name") or None,
            "stargazers_count": _as_int(payload, "stargazers_count"),
            "forks_count": _as_int(payload, "forks_count"),
            "open_issues_count": _as_int(payload, "open_issues_count"),
            "pushed_at": _as_str(payload, "pushed_at"),
            "created_at": _as_str(payload, "created_at"),
            "archived": _as_bool(payload, "archived"),
        }
        # Wrap with untrusted provenance marker before it becomes a fact value.
        wrapped = untrusted.wrap_untrusted(
            safe, source="github.repo", source_url="https://api.github.com/repos/...",
            retrieved_at_utc=_utc_now(),
        ).as_dict()
        return Fact(
            fact_type=FactType.REPO_METADATA,
            source=_SOURCE,
            fetch_status=SourceFetchStatus.OK,
            value=wrapped,
            retrieved_at_utc=_utc_now(),
        )

    def commit_count(self, repo: str) -> Fact:
        """Fetch recent commit count (array length only; messages discarded)."""
        status, payload, error = self._run("github_commits", repo)
        if status is not SourceFetchStatus.OK:
            return _error_fact(FactType.COMMIT_COUNT, status, error)
        if not isinstance(payload, list):
            return _error_fact(
                FactType.COMMIT_COUNT, SourceFetchStatus.FAILED,
                "commits endpoint did not return a list",
            )
        # Count only. Commit messages/authors are untrusted prose — drop them.
        safe = {"count_in_last_page": len(payload), "window": "most_recent_page"}
        wrapped = untrusted.wrap_untrusted(
            safe, source="github.commits", source_url="https://api.github.com/repos/.../commits",
            retrieved_at_utc=_utc_now(),
        ).as_dict()
        return Fact(
            fact_type=FactType.COMMIT_COUNT,
            source=_SOURCE,
            fetch_status=SourceFetchStatus.OK,
            value=wrapped,
            retrieved_at_utc=_utc_now(),
        )


def _as_int(payload: Any, key: str) -> int | None:
    if not isinstance(payload, dict):
        return None
    value = payload.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _as_str(payload: Any, key: str) -> str:
    if not isinstance(payload, dict):
        return ""
    value = payload.get(key)
    return value if isinstance(value, str) else ""


def _as_bool(payload: Any, key: str) -> bool:
    """Only a real JSON boolean counts; truthy coercion would flip `archived`."""
    if not isinstance(payload, dict):
        return False
    value = payload.get(key)
    return value if isinstance(value, bool) else False
