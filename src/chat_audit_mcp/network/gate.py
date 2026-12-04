"""Network gate: default-deny outbound access with explicit consent.

The gate is closed by default. Outbound requests are only possible after
consent, and consent has two distinct scopes:

* **Launch-time consent (process-scoped).** The CLI ``--allow-network`` flag
  (which calls :func:`open_gate`) or the environment variable
  ``CHAT_AUDIT_NETWORK_GATE=open``. A human operator set these before/at
  process start, so they legitimately cover every outbound request the
  process makes.
* **Call-scoped consent.** :func:`call_scoped_grant` opens the gate for the
  duration of a single ``with`` block and then restores the previous state —
  including on exceptions. This is what per-call consent (e.g. an MCP tool
  invoked with ``allow_network=true``) must use: consent for one call never
  opens the gate for the next call.

While closed, every outbound attempt fails with a structured
:class:`GateClosedError` — nothing reaches the network.

Consent provenance (how the gate was opened) is recorded so the audit log
can answer "who allowed this, and how".
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import threading

GATE_ENV = "CHAT_AUDIT_NETWORK_GATE"

_CONSENT_PROCESS = "process"
_CONSENT_CALL = "call"

# Launch-time consent is process-wide; call-scoped consent is per-thread.
# Keeping call grants in thread-local storage means one worker's grant can
# never leak into another's gate_state(), and a non-LIFO/nested exit restores
# that thread's own prior state.
_consent_by: str | None = None
_consent_scope: str | None = None
_thread_local = threading.local()


def _call_stack() -> list[tuple[str | None, str | None]]:
    stack = getattr(_thread_local, "call_stack", None)
    if stack is None:
        stack = []
        _thread_local.call_stack = stack
    return stack


@dataclasses.dataclass(frozen=True)
class GateState:
    """Snapshot of the gate, with the consent provenance."""

    open: bool
    consent_by: str | None
    reason: str


class GateClosedError(RuntimeError):
    """Raised when an outbound attempt hits the closed gate."""

    def __init__(self, message: str):
        super().__init__(message)
        self.code = "NETWORK_GATE_CLOSED"


def open_gate(*, consent_by: str) -> GateState:
    """Open the gate **for this process** with explicit operator consent.

    This is launch-time consent: a human operator decided before/at process
    start that this process may talk to the network (CLI flag, env var). It
    stays open until :func:`close_gate`. Per-call consent must NOT use this —
    use :func:`call_scoped_grant` instead, or consent for one call silently
    opens the gate for every later call.

    ``consent_by`` should name the CLI flag or mechanism the operator used,
    e.g. ``"cli:--allow-network"``.
    """
    global _consent_by, _consent_scope
    _consent_by = consent_by
    _consent_scope = _CONSENT_PROCESS
    return GateState(True, consent_by, "explicit operator consent (process-scoped)")


@contextlib.contextmanager
def call_scoped_grant(*, consent_by: str):
    """Open the gate for exactly one proxy call, then restore the prior state.

    A call-scoped grant is revoked when the ``with`` block exits — including
    on exceptions, so a failed outbound call never leaves the gate open. The
    previous gate state is restored, so an already-open launch-time grant is
    untouched and a closed gate stays closed afterwards.

    Use this whenever consent is per-call (e.g. an MCP tool call carrying
    ``allow_network=true``); use :func:`open_gate` only for launch-time
    operator consent.
    """
    stack = _call_stack()
    stack.append((consent_by, _CONSENT_CALL))
    try:
        yield GateState(True, consent_by, "call-scoped consent (one proxy call)")
    finally:
        # Restore this thread's prior state rather than a global one, so a
        # concurrent worker's grant cannot be clobbered by our exit.
        stack.pop()


def close_gate() -> None:
    """Close the gate again (mainly for symmetry and for tests)."""
    global _consent_by, _consent_scope
    _consent_by = None
    _consent_scope = None
    _call_stack().clear()


def gate_state() -> GateState:
    """Current gate state, honoring explicit consent over the environment."""
    stack = _call_stack()
    if stack:
        # Innermost active grant for this thread wins.
        consent_by, _scope = stack[-1]
        return GateState(
            True, consent_by, "call-scoped consent (one proxy call)"
        )
    if _consent_by is not None:
        return GateState(
            True, _consent_by, "explicit operator consent (process-scoped)"
        )
    value = os.environ.get(GATE_ENV, "").strip().lower()
    if value in {"1", "true", "yes", "open"}:
        return GateState(True, f"env:{GATE_ENV}", "environment variable (process-scoped)")
    return GateState(False, None, "default-deny; operator must open the gate")


def assert_gate_open() -> None:
    """Raise :class:`GateClosedError` unless the gate is open."""
    state = gate_state()
    if not state.open:
        raise GateClosedError(
            "outbound network request blocked: the network gate is closed. "
            "Open it with --allow-network (CLI) or set "
            "CHAT_AUDIT_NETWORK_GATE=open to grant explicit consent for "
            "outbound requests."
        )
