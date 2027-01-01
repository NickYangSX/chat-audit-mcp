# Test records — index

Every record here documents one verification event: what was run, on which
environment, what the result was, and what it locked in. Records are dated and
never rewritten after the fact; a later run gets a new file.

Raw runner output (when saved) lives under [`raw/`](raw/).

| Date | Version | Theme | Result | Record |
| --- | --- | --- | --- | --- |
| 2027-01-01 | evidence-mcp 0.1.3 (rules 0.1.1) | Additive one-step wire-dict entry points `judge_from_dict` / `receipt_from_dict` in `erc/models.py`: compose the existing strict `from_dict` parsers with the existing pure functions, fill no defaults, preserve `None`, deliberately kept out of `erc.__all__`; plus the non-normative PARTIAL note in `contract.md`. Judgment outcomes, rules/judge versions, and wire URNs unchanged | **215 passed, 99 subtests** (package) · new file **18 passed, 44 subtests** · full repo **747 passed, 170 subtests**, no regression · `diff` vs `evidence-mcp-v0.1.2` = 539 insertions / 0 deletions | [evidence-mcp-one-step-entry-0.1.3.md](evidence-mcp-one-step-entry-0.1.3.md) |
| 2026-12-29 | evidence-mcp 0.1.0 (rules 0.1.1) / chat-audit-mcp 0.5.3 | P0 refinements from internal review: dedicated `no_witness_in_complete_scope` reason code (rules/judge version 0.1.1, schema enum 8→9), additive `deficiencies` field listing ALL unsatisfied gates in fixed order (schema optional, legacy 5-key payloads valid), explicit `verified`-means-rule-level-not-source-audit prose; judgment outcomes unchanged | **629 passed, 126 subtests** (12 new) · schema: new/complete/legacy all valid · 48-combination gate enumeration unchanged | [evidence-mcp-p0-refinements-0.1.1-rules.md](evidence-mcp-p0-refinements-0.1.1-rules.md) |
| 2026-12-14 | evidence-mcp 0.1.0 / chat-audit-mcp 0.5.0 | Gate A follow-up: require declared range to cover the whole request before asserting scope coverage; missing range stays unknown; out-of-range zero-hit verdict remains INDETERMINATE | **15 Gate A · 35 validation · 358 main · 102 subpackage passed** | [stage4-gate-a-range-fix.md](stage4-gate-a-range-fix.md) |
| 2026-12-14 | evidence-mcp 0.1.0 / chat-audit-mcp 0.5.0 | Stage 4 Gate B preparation: independent-implementer task package (specs only, no answers) + Pydantic consumer simulation (AST-zero evidence_mcp dependency, wire parse cross-checked against public schema); NOT a substitute for real external implementer | **20 passed** (32 with Gate A) · three-state preserved · schema/Pydantic agree except one pinned fail-closed edge (integral float); bug review fixed lax type coercion + uniqueItems; open Gate A finding: scope gate ignores declared_range · subpackage 163 no regression | [stage4-gate-b-preparation.md](stage4-gate-b-preparation.md) |
| 2026-12-14 | evidence-mcp 0.1.0 / chat-audit-mcp 0.5.0 | Stage 4 Gate A gap closure: source-manifest doc-level lag (None/False/True), ingestion-error semantics (assessment-level guard beats beautified ERC input), Ruff as dev tool | **12 passed** · conformance 32/32 · INDETERMINATE preserved · subpackage 163 no regression | [stage4-gate-a-gap-closure.md](stage4-gate-a-gap-closure.md) |
| 2026-12-14 | evidence-mcp 0.1.0 / chat-audit-mcp 0.5.0 | Stage 4 Gate A: RAG retrieval completeness on SQLite FTS5 (third-party-style adapter, public API only); Top-K truncation not complete; zero-hit ≠ ABSENT via real ERC judgment; Hypothesis unknown-not-upgraded | **9 passed** · conformance PASS 32/32 · INDETERMINATE vs SATISFIED branches · zero chat-audit leakage | [stage4-gate-a-rag-fts5.md](stage4-gate-a-rag-fts5.md) |
| 2026-12-11 | evidence-mcp 0.1.0 (uncommitted) | Stage 3.4–3.5: three reference adapters (chat / synthetic JSONL / synthetic email CSV) pass the public conformance suite; determinism + replay properties; dependency direction and wheel install smoke | **163 subpackage + 372 main passed** · wheel PASS 32/32, zero chat-audit leakage | [stage3-adapters-and-integration-0.1.0.md](stage3-adapters-and-integration-0.1.0.md) |
| 2026-12-11 | 0.4.1 (uncommitted) | evidence-mcp decoupling: subpackage-only wheel, tests/CI/docs split, main package declares dependency, maintenance-mode notice | **99 subpackage + 358 main passed** · wheel OK | [evidence-mcp-standalone-decoupling-0.4.2.md](evidence-mcp-standalone-decoupling-0.4.2.md) |
| 2026-12-07 | 0.4.1 (uncommitted) | Configurable pre-parse size guard for Telegram/QQ whole-document JSON; boundary, configuration, discovery/query errors, and QQ JSONL/NDJSON exemption | **402 passed in 17.463s** on Python 3.15.2 | [source-file-size-limit-0.4.1.md](source-file-size-limit-0.4.1.md) |
| 2026-12-07 | 0.4.0 baseline | Telegram large-export parsing benchmark: 1k–200k synthetic messages, peak memory 6.8–7.0x file size, linear; memory split 37% json.load tree / 63% full output list | **6 benchmark runs OK** · no parser code changed | [telegram-large-export-baseline.md](telegram-large-export-baseline.md) |
| 2026-12-07 | 0.4.0 baseline | Real-data end-to-end slice: parser → fixed snapshot → Declaration/Evidence → judgment → receipt; traceability of coverage/query bases and source-claim-not-promoted-to-verified | **6 new tests OK** + slice exit 0; ERC layer 95 OK (full suite pending owner, expected 396) | [erc-real-data-slice-0.4.0.md](erc-real-data-slice-0.4.0.md) |
| 2026-12-07 | evidence-mcp 0.1.0 | Build wheel + sdist, clean-venv install, verify `evidence_mcp.erc` public imports (56 symbols) and both runnable examples; PyPI name still unpublished (404) | **wheel build + install OK** · imports OK · minimal & vertical slice examples exit 0 | [evidence-mcp-wheel-install-erc.md](evidence-mcp-wheel-install-erc.md) |
| 2026-12-07 | 0.4.0 | Version bump + release: CI green on ERC commit first, then bump 0.3.2→0.4.0 (new public API face, not a patch), tag v0.4.0, push; main + tag + publish workflows all green, wheel/sdist on PyPI | **3 CI runs success** · PyPI 0.4.0 uploaded | [version-bump-0.4.0-release.md](version-bump-0.4.0-release.md) |
| 2026-12-07 | 0.3.2 + uncommitted ERC | Full suite after ERC P0 vertical slice: user-local run confirms 386 + 4 end-to-end tests, no regression across released 295 + all 95 ERC tests | **390 passed in 18.606s** | [erc-p0-full-suite-390-0.3.2.md](erc-p0-full-suite-390-0.3.2.md) |
| 2026-12-07 | 0.3.2 + uncommitted ERC | ERC P0 vertical slice (§7.7): runnable end-to-end demo + 4 acceptance tests locking §5 asymmetry, verify/replay on both branches, unknown-input preservation, tampered-snapshot fail-closed; §4.2 aligned with implementation | **95 ERC tests OK** + demo exit 0 (full suite confirmed later: 390) | [erc-p0-vertical-slice-0.3.2.md](erc-p0-vertical-slice-0.3.2.md) |
| 2026-12-06 | 0.3.2 + uncommitted ERC | Full suite after second review fixes: user-local run closes the pending-owner item (295 released + 58 + 24 + 9) | **386 passed in 19.478s** | [erc-p0-full-suite-386-0.3.2.md](erc-p0-full-suite-386-0.3.2.md) |
| 2026-12-06 | 0.3.2 + uncommitted ERC | Second review fixes: unknown parse-error count / pagination no longer upgraded to verified, receipt `overall` internal-consistency check, ReasonCode contract | **91 ERC tests OK** (full suite confirmed later: 386) | [erc-p0-review-fixes-0.3.2.md](erc-p0-review-fixes-0.3.2.md) |
| 2026-12-06 | 0.3.2 + uncommitted ERC | Full suite after ERC P0 second half: user-local run confirms no regression across released 295 + 58 first-half + 24 second-half ERC tests | **377 passed in 17.336s** | [erc-p0-full-suite-377-0.3.2.md](erc-p0-full-suite-377-0.3.2.md) |
| 2026-12-06 | 0.3.2 + uncommitted ERC | ERC P0 second half: three-digest receipt, verify/replay split, conservative five-gate adapter, layered 12-vector tests, static schema | **82 ERC tests OK** (full suite pending owner; later run: 377) | [erc-p0-second-half-0.3.2.md](erc-p0-second-half-0.3.2.md) |
| 2026-12-06 | 0.3.2 + uncommitted ERC | ERC P0 first half: strict models + proposition compiler / evidence screen / judge; field-equality fix, span downgrade, non-VERIFIED range rule | **353 passed in 16.810s** (295 released baseline + 58 ERC) | [erc-p0-first-half-0.3.2.md](erc-p0-first-half-0.3.2.md) |
| 2026-12-06 | 0.3.0 | Code review: 10 A-line/policy bugs fixed (audit+breaker for fetchers, SKIPPED≠missing, stale/active contradictions, 404→NO_DATA, 403 quota detection, egress silent truncation) + 12 new regression tests | **294 passed in 17.143s** | [2026-12-05-code-review-bugs.md](2026-12-05-code-review-bugs.md) · [raw](raw/0.2.1-review-fixes-and-a-line-unittest.txt) |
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
# evidence-mcp 0.1.0 and chat-audit-mcp 0.5.2 are published on PyPI:
python -m pip install -e ./packages/evidence-mcp
python -m pip install -e ".[dev]"
python -m pytest tests -q
# subpackage suite, from its own directory:
cd packages/evidence-mcp && python -m pytest tests -q
```

**Test harness口径 (gauge).** Since 0.5.0 all four CI workflows run
`python -m pytest tests -q`, and `pytest>=8.0` is declared in the `dev` extra.
Records up to 2026-12-11 were measured with `python -m unittest discover tests`
and report plain test counts; Stage 3 (2026-12-11) and Stage 4 (2026-12-14)
records use pytest and may report "N passed + M subtests". The two gauges are
not directly comparable, so always read the command alongside the count.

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
