"""Network barrier: the five-piece guard around every outbound request.

Pieces, in enforcement order:

1. gate      — default-deny; outbound needs explicit operator consent.
2. egress    — fixed URL templates; only query-parameter values are caller
               data, and every redirect hop is re-checked against the
               allowlisted hosts.
3. policy    — rate limiting and circuit breaking, enforced before any
               socket work.
4. untrusted — every parsed external payload is wrapped with an explicit
               "untrusted data" marker and a fixed anti-instruction note.
5. audit     — one structured JSON line per outbound decision on stderr.

The barrier is a guard rail, not a promise: TLS plus these checks cannot
defend against everything (e.g. DNS rebinding is out of scope for pure
HTTP-layer code — document this honestly and suggest a host firewall).
"""

from chat_audit_mcp.network.audit import AuditEvent, AuditLogger, default_logger
from chat_audit_mcp.network.egress import (
    ALLOWED_ACTIONS,
    EgressBlockedError,
    HttpResult,
    OutboundError,
    OutboundRequest,
    build_outbound_request,
    build_url,
    execute_outbound,
    fetch_url,
    resolve_outbound,
)
from chat_audit_mcp.network.gate import (
    GateClosedError,
    assert_gate_open,
    call_scoped_grant,
    close_gate,
    gate_state,
    open_gate,
)
from chat_audit_mcp.network.policy import (
    CircuitBreaker,
    CircuitOpenError,
    PolicyDecision,
    PolicyGuard,
    RateLimiter,
    RateLimitExceeded,
    default_guard,
)
from chat_audit_mcp.network.untrusted import (
    UNTRUSTED_INSTRUCTION,
    UntrustedData,
    wrap_untrusted,
)

__all__ = [
    "ALLOWED_ACTIONS",
    "AuditEvent",
    "AuditLogger",
    "CircuitBreaker",
    "CircuitOpenError",
    "EgressBlockedError",
    "GateClosedError",
    "HttpResult",
    "OutboundError",
    "OutboundRequest",
    "PolicyDecision",
    "PolicyGuard",
    "RateLimiter",
    "RateLimitExceeded",
    "UNTRUSTED_INSTRUCTION",
    "UntrustedData",
    "assert_gate_open",
    "build_outbound_request",
    "build_url",
    "call_scoped_grant",
    "close_gate",
    "default_guard",
    "default_logger",
    "execute_outbound",
    "fetch_url",
    "gate_state",
    "open_gate",
    "resolve_outbound",
    "wrap_untrusted",
]
