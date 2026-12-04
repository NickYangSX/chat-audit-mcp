# Out-of-band approval: make `consent_verifiable_by_gate` mean something

**Date:** 2026-12-04 · **Version:** 0.1.7 (not bumped — the owner decides) ·
**Result:** 253 passed (229 baseline + 24 new), no regression.

## Why this pass exists

Everything up to 0.1.7 was honest about a hole: `resolve_decision` is an MCP
tool, and only an Agent can call an MCP tool. So the "hard gate" could degrade
into the Agent approving its own block, and `consent_verifiable_by_gate` was
`false` everywhere — an honest label on an unclosed hole.

This pass closes it, without letting the label over-claim afterwards.

The design constraint that drove every decision: **HMAC cannot work here.** The
gate holds the HMAC key, so it could forge any human approval. Only asymmetric
signing moves the secret to the human side while leaving the gate able to
verify. Ed25519, because signatures are short and deterministic.

## What changed

| File | Change |
|---|---|
| `src/chat_audit_mcp/approval.py` (new) | Canonical payload, `ConfirmationRequest`, key handling, Ed25519 sign/verify, two verifiers, `assert_bound_to_stored` |
| `src/chat_audit_mcp/approval_cli.py` (new) | `chat-audit-keygen`, `chat-audit-confirm` |
| `src/chat_audit_mcp/trust_gate.py` | `approver` field; `_verify_approval`; `resolve_decision(..., proof=None)`; `confirmation_request` in `awaiting_human`; audit fields |
| `src/chat_audit_mcp/server.py` | `resolve_decision` exposes `proof`, description states the condition |
| `pyproject.toml` | `cryptography>=42` as a runtime dependency; two console scripts || `docs/trust-gate-contract.md` | I11, §5.3 row, six error codes, §11 rewritten, §12.5 enablement and bounds |
| `docs/tool-schemas.json` | `proof` input; `confirmation_request`; provenance enums no longer `const` |
| `README.md`, `CHANGELOG.md`, `PRIVACY.md` | How to enable it; what it does and does not prove |

### Dependency note: `cryptography` was already there

It is tempting to call this "the project's first heavy C-extension dependency".
It is not: `mcp` already imports `cryptography` at
`mcp/server/request_state.py` (`InvalidTag`, `AESGCM`, `SHA256`, `HKDF`). So the
wheel was already required transitively; declaring it directly only makes the
fact explicit and pins a floor (`>=42`). No new install burden, no new platform
surface — and a server cannot start without it anyway, which is why the lazy
import in `approval.py` is defensive rather than load-bearing.

### The five nails from the review, mapped to code

1. **No blind-signing hashes.** `approval_cli._render` prints operation, target,
   verdict, grade, score, findings, every risk item, the summary, the decision
   id and the expiry. `render_summary` is shared, so the CLI recomputes the
   prose from the data and refuses a payload whose summary was swapped
   (`REQUEST_INCONSISTENT`) — before the human is even asked.
2. **Three checks, not one.**
   - `SignatureVerifier.verify` → Ed25519 over `request.canonical()`.
   - `assert_bound_to_stored` → `decision_id`, `params_hash`,
     `verdict_hash`, `nonce` must all match the gate's stored decision.
   - Same function → `submitted.summary == render_summary(stored...)` and a
     field-by-field `as_dict()` equality, so the semantics the human read are
     the semantics the gate will execute.
3. **Nonce in `_used_nonces`.** Registered only after every check passes.
   Duplicate use → `PROOF_REPLAY`. (Ed25519 is deterministic: two signatures
   over the same payload are byte-identical, so "the signature looks different"
   is not a replay defence.)
4. **Fail-closed once a key is configured.** `PROOF_REQUIRED` when absent,
   `PROOF_INVALID` when unreadable or wrong key. There is no code path from
   "proof failed" to "approve anyway".
5. **Passphrase is a precondition, not advice.** Private key is PKCS8-encrypted,
   written with `os.open(..., 0o600)` so it is never briefly world-readable,
   and lives in `~/.chat-audit` by default — outside the repo, and the docs say
   not to put it where the Agent can read it.

### Ordering that matters

`_verify_approval` runs **before** any state change. A rejected proof leaves the
decision `pending`, so the human can still sign correctly and complete it.
The reverse order would let a failed verification burn the decision.

## Coverage matrix

| Property | Test |
|---|---|
| No key → Agent-callable, still `false` | `test_no_pubkey_keeps_agent_callable_and_unverifiable` |
| Env key selects the signature verifier | `test_env_pubkey_selects_signature_verifier` |
| Configured but unreadable key fails closed | `test_unreadable_configured_key_fails_closed` |
| Proof without a configured key is not "evidence" | `test_proof_without_configured_key_is_rejected` |
| Valid proof → `true` + `key_holder_signature` | `test_valid_proof_is_accepted_and_claims_key_holder_scope` |
| Missing proof refused, decision stays pending | `test_missing_proof_is_refused_and_leaves_decision_pending` |
| Tampered readable field | `test_tampered_readable_field_is_rejected` |
| **Readable summary ≠ data, validly re-signed** | `test_tampered_summary_is_rejected_even_with_valid_signature` |
| Proof lifted from another decision | `test_proof_lifted_from_another_decision_is_rejected` |
| Signature from a different key | `test_signature_from_wrong_key_is_rejected` |
| Malformed proof shapes | `test_malformed_proof_is_rejected` (4 subTests) |
| Expiry (verifier level, incl. the honest ordering caveat) | `test_expired_request_is_rejected_by_the_verifier` |
| Nonce replay | `test_replayed_nonce_is_refused` |
| Token replay after consumption | `test_token_cannot_be_replayed_after_consumption` |
| Deny needs no proof, issues no token | `test_deny_needs_no_proof_and_issues_no_token` |
| Audit keeps fingerprint, never the proof | `test_audit_records_fingerprint_never_the_proof` |
| Keygen: encrypted key, env hint, weak passphrase refused | `test_keygen_writes_encrypted_private_key_and_prints_env_hint`, `test_keygen_refuses_short_passphrase` |
| CLI: renders, signs, stdout is JSON only, gate accepts it | `test_confirm_renders_then_signs_and_keeps_stdout_json_only` |
| CLI refuses an inconsistent summary and emits nothing | `test_confirm_refuses_inconsistent_summary` |
| Deny is not made harder than approve | `test_confirm_deny_needs_no_signature` |
| `GATE_VERSION` follows the package; scope never says "human" | `ContractSurfaceTests` |
| Contract/tool surface matches behaviour | manual: `docs/tool-schemas.json` now carries `proof` + `confirmation_request` |

## What this proves, and what it does not

**Proves** (on this commit, this interpreter):

- With a configured public key, an approval without a valid proof cannot issue
  a token, and no code path falls back to Agent self-approval.
- A proof is bound to one decision and one verdict; lifting it elsewhere fails.
- A payload whose prose disagrees with its numbers is refused even when the
  signature over that payload is valid.
- The audit trail cannot reconstruct a proof from what it stores.
- The private key on disk is not usable without the passphrase.

**Does not prove:**

- That the key holder is a particular person, was uncoerced, or was on a clean
  machine. This is the boundary recorded in `ideal-alignment-assessment.md` and
  contract §12; the code says `key_holder_signature`, never `human`.
- That a deployment actually sets `CHAT_AUDIT_APPROVAL_PUBKEY`. **If it is not
  set, the old weakness is still there** — the capability existing in the code
  changes nothing until someone configures it.
- Anything about the human's terminal. `chat-audit-confirm --yes` exists for
  scripting and disables the read-then-confirm step; using it in production
  voids the "you signed what you saw" property, and the contract says so.
- Expiry through the gate. The decision TTL fires before the proof TTL on the
  same clock, so `PROOF_EXPIRED` is asserted at the verifier level; the test
  states this rather than pretending the gate path is reachable.

## Reproduction

```bash
python -m pip install "mcp>=2.0,<3.0" "tzdata>=2024.1" "cryptography>=42"
python -m unittest discover tests
# expected: 253 passed (Python 3.13, ~24 s)
python -m unittest tests.test_out_of_band_approval -v
# expected: 24 tests, OK (~0.4 s)
```

Raw output: [`raw/0.1.7-out-of-band-approval-unittest.txt`](raw/0.1.7-out-of-band-approval-unittest.txt).
