"""OSV.dev source fetcher for dependency vulnerabilities (reviewer line A).

Same discipline as :mod:`github_fetcher`: intent abstraction, untrusted
wrapping, and total source-error containment. OSV is a read-only POST whose
body is built from a format-constrained package target; no chat content can
enter it.
"""

from __future__ import annotations

import json
import time
from typing import Any

from ..network import audit, egress, policy, untrusted
from ..network.gate import gate_state
from .evidence import Fact, FactType, SourceFetchStatus

_SOURCE = "api.osv.dev"


def _utc_now() -> str:
    return audit.utc_now_iso()


def _error_fact(status: SourceFetchStatus, reason: str) -> Fact:
    return Fact(
        fact_type=FactType.CVE_LIST,
        source=_SOURCE,
        fetch_status=status,
        value=None,
        retrieved_at_utc=_utc_now(),
        error=reason,
    )


class OSVFetcher:
    """Query OSV for known vulnerabilities of one package target."""

    def __init__(
        self,
        *,
        guard: policy.PolicyGuard | None = None,
        logger: audit.AuditLogger | None = None,
        fetcher: Any = None,
    ):
        self.guard = guard or policy.default_guard()
        self.logger = logger or audit.default_logger()
        self._fetch = fetcher or egress.execute_outbound

    def _log(
        self,
        target: str,
        result: str,
        *,
        http_status: int | None,
        bytes_received: int,
        duration_ms: int,
        detail: str,
    ) -> None:
        # One structured audit line per outbound decision, mirroring
        # M8venClient. The target is format-validated
        # (ecosystem:name[:version]), so it carries no query string.
        self.logger.log(
            audit.AuditEvent(
                action="osv_vulnerabilities",
                endpoint_key="osv_vulnerabilities",
                target=target,
                consent_by=gate_state().consent_by,
                result=result,
                http_status=http_status,
                bytes_received=bytes_received,
                duration_ms=duration_ms,
                detail=detail,
            )
        )

    def vulnerabilities(self, target: str) -> Fact:
        """Return a CVE-list fact. ``target`` = ``ecosystem:name[:version]``.

        Mirrors :class:`M8venClient`: every outcome is audited, and
        provider-health failures (transport error / 5xx / 429 / bad payload)
        feed the circuit breaker; credential denials do not.
        """
        # Build the request BEFORE consuming quota: a target that fails format
        # validation must not burn a rate-limit slot.
        try:
            req = egress.build_outbound_request("osv_vulnerabilities", target)
        except egress.EgressBlockedError as exc:
            self._log(target, "egress_blocked",
                      http_status=None, bytes_received=0, duration_ms=0,
                      detail=str(exc))
            return _error_fact(SourceFetchStatus.FAILED, str(exc))

        decision = self.guard.allow(time.monotonic())
        if not decision.allowed:
            self._log(target, decision.reason,
                      http_status=None, bytes_received=0, duration_ms=0,
                      detail=decision.detail)
            if decision.reason == "gate_closed":
                return _error_fact(SourceFetchStatus.DENIED, "network gate closed")
            return _error_fact(SourceFetchStatus.RATE_LIMITED, decision.detail)

        started = time.monotonic()
        try:
            result = self._fetch(req)
        except Exception as exc:
            self.guard.breaker.record_failure(time.monotonic())
            self._log(target, "outbound_error",
                      http_status=None, bytes_received=0,
                      duration_ms=int((time.monotonic() - started) * 1000),
                      detail=f"{type(exc).__name__}: {exc}")
            return _error_fact(
                SourceFetchStatus.FAILED, f"{type(exc).__name__}: {exc}"
            )

        duration_ms = int((time.monotonic() - started) * 1000)
        status_code: int = result.status
        body: bytes = result.body

        def _finish(
            status: SourceFetchStatus, reason: str,
            *, audit_result: str, trip_breaker: bool,
        ) -> Fact:
            if trip_breaker:
                self.guard.breaker.record_failure(time.monotonic())
            self._log(target, audit_result,
                      http_status=status_code, bytes_received=len(body),
                      duration_ms=duration_ms, detail=reason)
            return _error_fact(status, reason)

        if status_code == 429:
            return _finish(SourceFetchStatus.RATE_LIMITED, "provider rate-limited",
                           audit_result="rate_limited", trip_breaker=True)
        if status_code in (401, 403):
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
        self._log(target, "ok",
                  http_status=status_code, bytes_received=len(body),
                  duration_ms=duration_ms, detail="ok")

        # Keep only objective, bounded values. OSV advisory text is untrusted
        # prose: extract IDs and severity, never copy description/summary text.
        vulns: list[dict[str, Any]] = []
        raw_vulns = payload.get("vulns") if isinstance(payload, dict) else None
        if isinstance(raw_vulns, list):
            for entry in raw_vulns[:100]:
                if not isinstance(entry, dict):
                    continue
                vulns.append({
                    "id": entry.get("id") if isinstance(entry.get("id"), str) else "",
                    "aliases": [a for a in entry.get("aliases", []) if isinstance(a, str)][:20]
                              if isinstance(entry.get("aliases"), list) else [],
                    "severity": _extract_severity(entry.get("severity")),
                })
        safe = {"count": len(vulns), "vulns": vulns}
        wrapped = untrusted.wrap_untrusted(
            safe, source="osv.query", source_url="https://api.osv.dev/v1/query",
            retrieved_at_utc=_utc_now(),
        ).as_dict()
        return Fact(
            fact_type=FactType.CVE_LIST,
            source=_SOURCE,
            fetch_status=SourceFetchStatus.OK,
            value=wrapped,
            retrieved_at_utc=_utc_now(),
        )


def _extract_severity(raw: Any) -> list[str]:
    """Pull bounded severity strings only; ignore free-form advisory text."""
    out: list[str] = []
    if isinstance(raw, list):
        for item in raw[:10]:
            if isinstance(item, dict):
                score = item.get("score")
                if isinstance(score, str) and score.strip():
                    out.append(score.strip()[:80])
    return out
