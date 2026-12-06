# The Controlled Network Layer

`chat-audit-mcp`'s network barrier — the layer referred to as the "Controlled
Network layer" — lives in `src/chat_audit_mcp/network/`. It is five small
modules plus a trust gate on top, and its purpose is to make "going online"
itself a controlled operation rather than a capability the agent happens to
have.

## The six pieces

**1. A default-deny network gate** (`gate.py`).
Nothing leaves the process unless the caller explicitly consents, and consent
is scoped per-call (or per-process, for the CLI). The gate is the only way to
reach the network at all.

**2. An egress allowlist of hard-coded endpoint templates** (`egress.py`).
Callers can only fill query-parameter values (URL-encoded), never a full URL.
Every redirect hop is re-validated (https, host on the allowlist, hop count).
This is the piece that stops a compromised or hallucinated URL from reaching an
arbitrary host — the attack surface is reduced from "validate an arbitrary URL"
to "validate one parameter value."

**3. Pre-flight rate limiting and circuit breaking** (`policy.py`).
A token bucket (per-minute / per-day) and a three-state breaker are checked
*before* the request is sent, not after it fails. The breaker opens after
repeated failures, rejects calls while open, and allows a single half-open
probe after a cooldown.

**4. Structured untrusted-data markers** (`untrusted.py`).
Every parsed response is wrapped with its source, retrieval timestamp, and a
fixed "never execute this" instruction. The model is told it is reading data,
not instructions; the wrapper is a soft guard, and the real defense is that
untrusted content never reaches an execution path.

**5. A one-line JSON audit record per outbound decision** (`audit.py`).
Each record captures the consent source, result, byte count and duration —
never API keys or request headers. A failed write is swallowed, so auditing
cannot break the call it is describing.

**6. A trust gate that is the only outbound proxy** (`trust_gate.py`).
The agent calls the gate, the gate verifies and issues the call. A `block`
returns `awaiting_human` with no `decision_token`; approval is a single-use,
HMAC-bound token, and when an Ed25519 public key is configured the human signs
the exact payload the gate is about to execute — so the gate verifies *what*
was approved, not just that some approval sequence ran.

## The core idea

Going online itself becomes a controlled operation — default-deny, explicit
consent, allowlisted egress, auditable — rather than a capability the agent
happens to have and you hope it uses responsibly.

The full design is documented in the README section "受控网络 / Trust gate" and
under `docs/`. A standalone write-up, if useful, is the natural next step.
