"""M8ven client — the first feature that goes through the network barrier.

Every request path, in order:

1. policy guard pre-flight   — gate + rate limiter + circuit breaker, all
                               enforced before any socket work;
2. egress fetch              — hard-coded allowlist templates, redirect hops
                               re-checked against the allowlisted hosts;
3. result classification     — HTTP status -> success / provider failure;
4. breaker feedback          — provider failures and 429s trip the breaker;
5. structured untrusted wrap — every parsed payload carries provenance and
                               the fixed anti-instruction note;
6. JSON audit log            — one structured stderr line per decision.

The API key is never written to the audit log, never printed, and never
included in error messages.
"""

from __future__ import annotations

import json
import time
from typing import Any

from chat_audit_mcp.network import audit, egress, policy, untrusted
from chat_audit_mcp.network.gate import GateClosedError, gate_state


class M8venError(RuntimeError):
    """Structured error from the M8ven gate; ``code`` is machine-readable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class M8venClient:
    """Minimal M8ven Tool Trust API client behind the network barrier."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        guard: policy.PolicyGuard | None = None,
        logger: audit.AuditLogger | None = None,
    ):
        self.api_key = api_key
        self.guard = guard or policy.default_guard()
        self.logger = logger or audit.default_logger()

    # -- public API ----------------------------------------------------

    def score(self, repo_url: str) -> untrusted.UntrustedData:
        return self._get("m8ven.score", url=repo_url)

    def history(self, repo_url: str, days: int = 30) -> untrusted.UntrustedData:
        return self._get("m8ven.history", url=repo_url, days=str(days))

    def badge(self, repo: str) -> untrusted.UntrustedData:
        return self._get("m8ven.badge", repo=repo)

    def verify(self, repo_url: str, signature: str) -> untrusted.UntrustedData:
        return self._get("m8ven.verify", url=repo_url, signature=signature)

    # -- internals -----------------------------------------------------

    def _headers(self) -> dict[str, str]:
        if self.api_key:
            return {"Authorization": f"Bearer {self.api_key}"}
        return {}

    def _log(
        self,
        endpoint_key: str,
        url: str,
        result: str,
        *,
        http_status: int | None,
        bytes_received: int,
        duration_ms: int,
        detail: str,
    ) -> None:
        self.logger.log(
            audit.AuditEvent(
                action=endpoint_key,
                endpoint_key=endpoint_key,
                target=audit.redact_url(url),
                consent_by=gate_state().consent_by,
                result=result,
                http_status=http_status,
                bytes_received=bytes_received,
                duration_ms=duration_ms,
                detail=detail,
            )
        )

    def _get(self, endpoint_key: str, **params: str) -> untrusted.UntrustedData:
        now = time.monotonic()

        decision = self.guard.allow(now)
        url = egress.build_url(endpoint_key, **params)
        if not decision.allowed:
            self._log(
                endpoint_key, url, decision.reason,
                http_status=None, bytes_received=0, duration_ms=0,
                detail=decision.detail,
            )
            if decision.reason == "gate_closed":
                raise GateClosedError(decision.detail)
            if decision.reason == "rate_limited":
                raise policy.RateLimitExceeded(
                    decision.detail, decision.retry_after_seconds
                )
            raise policy.CircuitOpenError(
                decision.detail, decision.retry_after_seconds
            )

        started = time.monotonic()
        try:
            result = egress.fetch_url(
                endpoint_key, extra_headers=self._headers(), **params
            )
        except GateClosedError:
            self._log(
                endpoint_key, url, "gate_closed",
                http_status=None, bytes_received=0, duration_ms=0,
                detail="gate closed during request",
            )
            raise
        except egress.EgressBlockedError as exc:
            self._log(
                endpoint_key, url, "egress_blocked",
                http_status=None, bytes_received=0, duration_ms=0,
                detail=str(exc),
            )
            raise M8venError(exc.code, str(exc)) from exc
        except egress.OutboundError as exc:
            self.guard.breaker.record_failure(time.monotonic())
            self._log(
                endpoint_key, url, "outbound_error",
                http_status=None, bytes_received=0, duration_ms=0,
                detail=str(exc),
            )
            raise M8venError(exc.code, str(exc)) from exc

        duration_ms = int((time.monotonic() - started) * 1000)
        body = result.body
        self._log(
            endpoint_key, url, "http_status",
            http_status=result.status, bytes_received=len(body),
            duration_ms=duration_ms,
            detail=f"final_url={audit.redact_url(result.url)}",
        )

        if result.status == 200:
            try:
                payload: Any = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self.guard.breaker.record_failure(time.monotonic())
                raise M8venError(
                    "BAD_RESPONSE",
                    f"endpoint returned non-JSON payload: {exc}",
                ) from exc
            self.guard.breaker.record_success()
            return untrusted.wrap_untrusted(
                payload,
                source=endpoint_key,
                source_url=result.url,
                retrieved_at_utc=audit.utc_now_iso(),
            )

        if result.status in (401, 403):
            # Credential problems are not provider-health failures; they must
            # not trip the circuit breaker.
            raise M8venError(
                "AUTH_REQUIRED" if result.status == 401 else "FORBIDDEN",
                "API key rejected or insufficient depth; check the key.",
            )
        if result.status == 404:
            raise M8venError(
                "NOT_FOUND",
                "no M8ven listing found for this repository yet.",
            )
        if result.status == 429:
            self.guard.breaker.record_failure(time.monotonic())
            raise M8venError(
                "RATE_LIMITED_BY_PROVIDER",
                "M8ven rate-limited this request; wait and retry.",
            )
        if result.status >= 500:
            self.guard.breaker.record_failure(time.monotonic())
            raise M8venError(
                "PROVIDER_ERROR",
                f"M8ven returned HTTP {result.status}.",
            )
        raise M8venError("HTTP_ERROR", f"unexpected HTTP {result.status}.")
