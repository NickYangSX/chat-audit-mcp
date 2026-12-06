# Test record — 0.3.0 out-of-band approval fail-closed (proof required)

- Date: 2026-12-06
- Environment: Python 3.15 (global), Windows
- Command: `python C:\Users\35742\Desktop\verify_proof_required.py`
- Result: **confirmed `PROOF_REQUIRED`** — zero network.

## What was verified

With `CHAT_AUDIT_APPROVAL_PUBKEY` configured, `resolve_decision(decision_id,
"approve")` **without** a proof must refuse with `PROOF_REQUIRED` and never
fall back to Agent self-approval.

## Setup

- Generated an Ed25519 keypair in-process (`approval.generate_keypair`), wrote
  the public key to a temp file, set `CHAT_AUDIT_APPROVAL_PUBKEY` to it.
- Mock M8ven client returned an F-grade payload (score 20, grade F, verdict
  red, findings fail=3) so `trust_check.to_verdict` blocks.

## evaluate() — first call

```
status                    : awaiting_human
verdict                   : block
decision_id               : d_463db2e22c0708eee6311af6
decision_token            : None
approval_method           : out_of_band_signature
approval_requires_proof   : True
consent_provenance        : out_of_band_signature
consent_verifiable_by_gate: False
```

`decision_token` is `None` (no credential before approval), and
`approval_requires_proof` is `True` — the gate advertises that the approve
step must carry an Ed25519 proof.

## resolve_decision(decision_id, "approve") — proof omitted

Raised `GateError` (fail-closed is an exception, not a returned dict):

```
code   : PROOF_REQUIRED
message: 已配置 CHAT_AUDIT_APPROVAL_PUBKEY，approve 必须携带 chat-audit-confirm
         生成的 proof；缺 proof 一律拒绝（不会静默退回 Agent 自批）。
```

## Notes

- The rejection happens in `approval.SignatureVerifier.verify` (`if not proof:
  raise ApprovalError("PROOF_REQUIRED", ...)`), surfaced as `GateError` by
  `trust_gate._verify_approval`, which audits `trust_proof_rejected` and leaves
  the decision in `pending` — it never transitions to `approved` and never
  issues a token.
- Zero network: the mock client never performs a socket call; the gate's
  `call_scoped_grant` wraps the mock score call and revokes on exit.
