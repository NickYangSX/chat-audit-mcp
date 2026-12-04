# Test record — 0.1.6 trust gate on the MCP surface

- Date: 2026-12-03
- Environment: Python 3.13.14 (WorkBuddy runtime), Windows 11 (Git Bash),
  `mcp==2.3.0`, `tzdata` installed. Test runner: stdlib `unittest`
  (`pytest` not required).
- Command: `python -m unittest discover tests`
- Result: **162 passed** (2.696s) — 128 pre-existing tests, no regressions.
- Raw output: [`raw/0.1.6-unittest.txt`](raw/0.1.6-unittest.txt)

## What changed in this version

`chat-audit-trust` was a CLI: it printed pass/warn/block and exited. An Agent
could ignore it entirely. 0.1.6 puts the same verdict on the MCP surface as a
**gate that is also the only outbound proxy**, per
[`docs/trust-gate-contract.md`](../trust-gate-contract.md):

- `trust_gate(operation, target, allow_network, decision_token)` — evaluates and,
  only if allowed, forwards. A `block` returns `status="awaiting_human"` with
  `decision_token=null`.
- `resolve_decision(decision_id, action)` — the only path that issues a token.
- `trust_label` on every forwarded result; `require_warning_prefix=true` for any
  non-pass source, and the `summarize_chat_range` prompt now enforces it.
- `decision_token`: HMAC-signed, bound to `(decision_id, operation,
  params_hash)`, single-use, TTL-limited, fail-closed.

## Coverage matrix (mapped to contract invariants)

| Suite | Tests | Invariant / behaviour locked in |
| --- | --- | --- |
| `test_trust_gate.NoCredentialBeforeApprovalTests` | 3 | **I1** block returns `awaiting_human`, token is `null`, the payload that triggered the block is not handed back, an unapproved decision cannot be verified |
| `test_trust_gate.TokenBindingTests` | 8 | **I2/I7** token resumes only its own `(decision, operation, params)`; another target, a tampered signature, a tampered `params_hash`, replay, expiry, a deleted decision, and a denied decision all fail closed |
| `test_trust_gate.FailClosedTests` | 3 | **I7** empty/garbage tokens produce `TOKEN_MISSING`/`TOKEN_MISMATCH`; human timeout; unknown decision |
| `test_trust_gate.ProxyAndCredentialIsolationTests` | 5 | **I3** closed gate forwards nothing (client not called); explicit consent forwards once with the normalised URL; unsupported operations are `GATE_BYPASS_ATTEMPT`; the API key appears in neither results nor audit; audit stores a token fingerprint, never the token |
| `test_trust_gate.HumanBriefHonestyTests` | 5 | **I4/I5** degraded relay carries `verbatim_present=false` + `relay_disclaimer`; elicitation path carries `verbatim_present=true`, `mono="elicitation"`, and never returns a token; denial stops the forward; risk items reflect the actual findings |
| `test_trust_gate.TrustLabelTests` | 4 | **I6** pass does not require a prefix; warn does and names the reason; an approved block is marked `human_approved`; the summarize prompt encodes the rule |
| `test_trust_gate.WarnPolicyTests` | 3 | warn passes by default; `CHAT_AUDIT_TRUST_WARN=block` escalates it to a human stop; an invalid value fails at construction |
| `test_trust_gate.ServerSurfaceTests` | 3 | the gate is reachable as MCP tools; a `GateError` becomes a branchable result instead of an exception; `resolve_decision` works through the MCP surface |
| `test_tool_annotations` | 4 (was 3) | all four tools declare all four hints; the two mutating tools never claim read-only or idempotent |

## Bugs found by this run (and fixed before recording)

1. **Verdict always degraded to block.** `TrustGate.evaluate` passed the whole
   `UntrustedData` envelope to `to_verdict` instead of its `.payload`, so every
   payload looked non-dict and every verdict became `block`. Caught by the
   pass/warn label tests. Fixed with `_as_payload()`. This is exactly the
   failure mode a "trust" product must not ship: everything blocked looks
   "safe" while the gate is actually blind.
2. **Elicitation path raised `AttributeError`.** The branch called a
   `_approve()` that was never implemented. Caught by the elicitation
   hard-guarantee test. Replaced with `_approve_internal()`, which issues the
   token inside the gate and marks the decision consumed so it can never be
   replayed.
3. **Two test-design bugs of my own.** The empty-string token case was passed
   as `token or None`, so it silently exercised the first-call path instead of
   verification; and `assertNotIn("decision_token", json.dumps(result))` was
   wrong because the key exists with a `null` value. Both corrected — a test
   that cannot fail is worse than no test.

## Environment notes (not code defects)

- The interpreter first used had neither `mcp` nor `tzdata` installed, although
  `pyproject.toml` declares both. That produced 3 module import errors and one
  `report_cli` failure (CSV timestamps in `Asia/Shanghai` could not be resolved,
  so all rows were counted as parse errors). After
  `pip install "mcp>=2.0,<3.0" "tzdata>=2024.1"` the pre-existing suite returned
  to 128 passed.
- No real network traffic in any test. The M8ven client is a fake; the process
  network gate is force-closed in `setUp` and every test that needs a forward
  passes `allow_network=true` explicitly.

## Known limits of this record

- `elicitation_handler` is an injection point. The stdio host used here does not
  supply one, so the default runtime path is the **degraded relay**
  (`verbatim_present=false`). I4 is proven only for the injected-handler path;
  it is not a claim about the current host.
- On the degraded path `resolve_decision` is an MCP call, so the gate cannot
  cryptographically prove a human (rather than the Agent) invoked it. The token
  cannot be forged, but the *trigger* is a soft constraint. The hard guarantee
  requires elicitation.
- `report_render.py` still prints `chat-audit-mcp 0.1.4` in the HTML footer;
  it is unrelated to this change and left untouched.
