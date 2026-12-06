# Test records — index

Every record here documents one verification event: what was run, on which
environment, what the result was, and what it locked in. Records are dated and
never rewritten after the fact; a later run gets a new file.

Raw runner output (when saved) lives under [`raw/`](raw/).

| Date | Version | Theme | Result | Record |
| --- | --- | --- | --- | --- |
| 2026-12-06 | 0.2.1 | Code review: 10 A-line/policy bugs fixed (audit+breaker for fetchers, SKIPPED≠missing, stale/active contradictions, 404→NO_DATA, 403 quota detection, egress silent truncation) + 12 new regression tests | **294 passed in 17.143s** | [2026-12-05-code-review-bugs.md](2026-12-05-code-review-bugs.md) · [raw](raw/0.2.1-review-fixes-and-a-line-unittest.txt) |
| 2026-12-04 | 0.1.7 | Out-of-band approval (I11): Ed25519 proof chain (`keygen`/`confirm` CLIs), three checks (signature + hash binding + readable-summary equality), nonce in `_used_nonces`, fail-closed on a configured key, audit keeps only a fingerprint | **253 passed** | [out-of-band-approval-0.1.7.md](out-of-band-approval-0.1.7.md) · [raw](raw/0.1.7-out-of-band-approval-unittest.txt) |
| 2026-12-04 | 0.1.7 | Directory readiness: honest "zero-egress" split (parsing vs opt-in `trust_gate`), soft start (config errors move from import to call, `unconfigured`/`SOURCE_UNCONFIGURED`), annotations disclose the outbound side effect, `PRIVACY.md`, `[project.urls]`, stdio handshake tests | **229 passed** | [directory-readiness-0.1.7.md](directory-readiness-0.1.7.md) · [raw](raw/0.1.7-directory-readiness-unittest.txt) |
| 2026-12-03 | 0.1.7 | Review fixes: POST redirect refused (no silent body loss), name/version length+charset bounds, ecosystem whitelist asserted finite, test harness口径 unified to unittest discover | **220 passed** | [review-fixes-0.1.7.md](review-fixes-0.1.7.md) · [raw](raw/0.1.7-review-fixes-unittest.txt) |
| 2026-12-03 | 0.1.7 | Contract §12 proof boundary + B foundation: GitHub/OSV egress templates + `OutboundRequest` intent-abstraction layer (chat content structurally absent from request input) | **212 passed** | [egress-intent-0.1.7.md](egress-intent-0.1.7.md) · [raw](raw/0.1.7-egress-intent-unittest.txt) |
| 2026-12-03 | 0.1.7 | Gate consent scope fix (I10): `allow_network=true` is call-scoped, never process-scoped; version single-sourced in `__init__.py` (bump pending owner) | **181 passed** | [gate-scope-0.1.7.md](gate-scope-0.1.7.md) · [raw](raw/0.1.7-gate-scope-unittest.txt) |
| 2026-12-03 | 0.1.7 | Approval semantics fix + consent provenance: resume replays the approved verdict (I8), `consent_verifiable_by_gate=false` (I9), degraded fallback audited, reserved-param rejection | **176 passed** | [trust-gate-0.1.7.md](trust-gate-0.1.7.md) · [raw](raw/0.1.7-unittest.txt) |
| 2026-12-03 | 0.1.6 | Trust gate on the MCP surface: `decision_token`, gate-as-proxy, `trust_label`, honesty negative suite (I1–I7) | **162 passed** | [trust-gate-0.1.6.md](trust-gate-0.1.6.md) · [raw](raw/0.1.6-unittest.txt) |
| 2026-12-03 | 0.1.5 | Network barrier five-piece + `chat-audit-trust` CLI verdict rules | 71 passed (focused), **128 passed** (full) | [trust-gate-0.1.5.md](trust-gate-0.1.5.md) |
| 2026-12-02 | 0.1.2 | Tool annotations and name-based discovery | passed | [tool-annotations.md](tool-annotations.md) |
| 2026-11-30 | 0.1.1 | Adapter conformance and JSONL byte-offset index | passed | [adapter-and-jsonl-index.md](adapter-and-jsonl-index.md) |
| 2026-11-30 | 0.1.1 | Adapter specification and conformance validators | passed | [adapter-conformance.md](adapter-conformance.md) |
| 2026-11-30 | 0.1.1 | Parser normalization and exports | passed | [parser-normalization.md](parser-normalization.md) |
| 2026-11-30 | — | Issue #4 reproduction and fix | passed | [issue-4.md](issue-4.md) |
| 2026-11-29 | — | Issue #8 reproduction and fix | passed | [issue-8.md](issue-8.md) |

## How to reproduce the current state

```bash
python -m pip install "mcp>=2.0,<3.0" "tzdata>=2024.1" "cryptography>=42"
python -m unittest discover tests
```

**Test harness口径 (gauge).** The official entry point is
`python -m unittest discover tests`; `pyproject.toml` declares no pytest
dependency. `*-pytest-*.pyc` files under `tests/__pycache__` are bytecode
caches left by an external pytest run and are **not** part of the baseline.
Every "N passed" in these records is the unittest-discover result; it is not
comparable to pytest's "N passed + M subtests".

## What these records do and do not prove

- They prove the assertions in the suite held at that commit on that
  environment. They are not a claim that the product is safe.
- The trust-gate records distinguish **hard guarantees** (elicitation path,
  where the human brief never passes through an LLM) from **soft constraints**
  (the degraded relay, labelled `verbatim_present=false`). Do not read the
  green result as "the degraded path is verbatim".
- **No trust-gate record claims a human approved anything at runtime.** On the
  degraded path `resolve_decision` is Agent-callable, so every result carries
  `consent_verifiable_by_gate: false`. A green suite means the flow and the
  labels are correct, never that a real person pressed a button.
- `network = 0` for the chat-parsing path is a code-path declaration. Independent
  proof requires running it under an OS firewall or sandbox and capturing
  traffic.
- `PLUGIN_NETWORK_REQUESTS = 0` counts the **chat-parsing path only**.
  `trust_gate` has an opt-in outbound path; each of its requests is gated,
  allowlisted, call-scoped and audited separately. Reading the counter as "this
  plugin never makes a request" would be the exact over-claim this project
  exists to catch.
