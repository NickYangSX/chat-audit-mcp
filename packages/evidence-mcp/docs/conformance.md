# Conformance Standard (Stage 3.3) — Adapter Acceptance Criteria

**Suite version:** `0.1.0` · **Status:** frozen for stage 3.4 reference adapters

This is the public acceptance standard for an `evidence_mcp` adapter. Its goal
is stated precisely:

> A developer who has never seen chat-audit-mcp can read only the Evidence MCP
> public docs, implement an adapter against the public API, and pass this suite
> without modifying Evidence MCP source or importing any chat-audit-mcp module.

The suite lives in `evidence_mcp.conformance` — a dependency-free library module.
It does **not** import pytest; the caller owns the test runner.

```python
from evidence_mcp.conformance import check_adapter_contract, run_standard_suite

def test_my_adapter():
    report = check_adapter_contract(MyAdapter(), my_request)
    assert report.ok, report.summary()
```

## 1. Two tracks that must not be confused

The single most important rule in this standard: **structural validity is not
semantic proof.** The suite separates them into distinct tracks, and a green
gate verdict never implies a verified coverage claim.

| Track | Question it answers | Code path | Import |
| --- | --- | --- | --- |
| **Gate verdict** | Do the five gate facts map to the correct completeness category? | `EvidenceBundle.assess()` → `assess_completeness()` | `TRACK_GATE` |
| **Terminal** | Is a fetch failure / permission denial reported as such and never complete? | `assess_completeness(terminal_status=...)` | `TRACK_TERMINAL` |
| **Coverage semantics** | Is a coverage claim *backed* or merely *declared*? | bundle construction guard + `adapt_completeness()` `can_verify` | `TRACK_COVERAGE` |
| **Metamorphic** | Do verdicts move only in contract-allowed directions? | `dataclasses.replace` on gate facts | `TRACK_METAMORPHIC` |
| **Adapter** | Does a third-party adapter satisfy the public contract? | `check_adapter_contract()` | `TRACK_ADAPTER` |

**Boundary note.** `EvidenceBundle` intentionally has no `verified_range`,
`pagination_exhausted_for_verification`, `parse_errors_for_verification`, or
`terminal_status` field. Consequently `bundle.assess()` does **not** and cannot
check:

- whether `verified_range` falls inside the requested query range —
  enforced only in `adapt_completeness()` (`erc/adapter.py:143-146`);
- whether pagination exhaustion / parse-error count permit *verification*
  (as opposed to a completeness verdict) — enforced only in `can_verify`
  (`erc/adapter.py:132-142`);
- terminal FAILED / DENIED states — reported through `assess_completeness(
  terminal_status=...)`, not by faking gate facts.

The suite tests these on their real paths. It never asserts that a structural
check performed them.

## 2. The 11-scenario matrix

The reviewer's 11 scenarios are mapped onto the paths that actually enforce
them. Every scenario has a stable case id.

| # | Case id | Scenario | Track | Expected |
| --- | --- | --- | --- | --- |
| 1 | `G01` | all five gates pass | gate | `COMPLETE` |
| 2 | `G02` | EOF / source scan not exhausted | gate | `SOURCE_SCAN_INCOMPLETE`, partial |
| 3 | `G03` | in-scope parse errors present | gate | `RECORD_ERRORS`, partial |
| 4 | `G04` | requested scope not proven | gate | `SCOPE_COVERAGE_UNPROVEN`, partial |
| 5 | `G05` | pagination still has a next page | gate | `RESULT_PAGE_NOT_EXHAUSTED`, partial |
| 6 | `G06` | confirmed result-cap omission | gate | `RESULT_LIMIT_REACHED`, basis `result_limit_reached` |
| 7 | `G07` | result-cap state unknown | gate | `RESULT_LIMIT_REACHED`, basis `result_limit_unknown` |
| 8 | `G08` | equal first/last bounds only, no continuity proof | coverage | coverage **not** verified; not complete |
| 9 | `G09` | cap reached but no extra matches | gate | `COMPLETE` (no automatic omission assumption) |
| 10 | `G10` | file read failure | terminal | `FAILED`, never complete |
| 11 | `G11` | permission denied | terminal | `DENIED`, never complete |

Coverage-specific checks (the reviewer's "must-verify" items):

| Case id | Check | Enforcement path |
| --- | --- | --- |
| `C01_NO_BASIS_REFS` | `scope_coverage_proven=True` with empty `basis_refs` is rejected | bundle construction |
| `C02_RANGE_OUTSIDE_QUERY` | `verified_range` outside `query_range` → `DECLARED_ONLY` + `VERIFIED_RANGE_OUTSIDE_QUERY_RANGE` | `adapt_completeness` |
| `C03_PAGINATION_UNKNOWN` | unknown pagination-for-verification → `DECLARED_ONLY` | `adapt_completeness` |
| `C04_PARSE_ERRORS` | parse errors present → `DECLARED_ONLY` | `adapt_completeness` |

Note that `C02`–`C04` isolate one variable at a time: the other `can_verify`
inputs are set to passing values. Otherwise `PAGINATION_EXHAUSTION_UNKNOWN` /
`PARSE_ERROR_COUNT_UNKNOWN` short-circuit the check and the specific reason
would never be produced. This is itself a property worth preserving.

## 3. The three hard promises (metamorphic rules)

| Promise | Rule | Case ids |
| --- | --- | --- |
| Unknown is never False | every gate fact set to `None` must fail the gate; cap-unknown keeps its own basis | `M01_*` |
| Less evidence never strengthens | degrading a passing gate to unknown must drop `complete_for_requested_scope` and never raise strength | `M02_*` |
| Irrelevant evidence never worsens | adding descriptive timestamp bounds must leave the category unchanged | `M03_IRRELEVANT_BOUNDS` |

Strength is defined by `_strength`: terminal states = 0, `complete` = 1,
otherwise 0. It is an internal helper, not part of the public verdict.

## 4. PASS / FAIL / INDETERMINATE

| Condition | Verdict |
| --- | --- |
| All five gates pass and coverage is actually verified | **COMPLETE** — may support an evidence-bounded claim |
| Any gate fails or is unknown | **PARTIAL / INDETERMINATE** — never claim complete |
| Fetch failed or access denied | **FAILED / DENIED** — terminal; separate from partial |
| Coverage backed only by equal bounds or prose | **DECLARED_ONLY** — descriptive detail, not proof |

The standard deliberately has no "pass with warnings" state. An unknown fact
cannot be rounded down to a passing value to make a report look clean.

## 5. Adapter contract checks

`check_adapter_contract(adapter, request)` validates, and fails a bad adapter on:

- `A01_PROTOCOL_SHAPE` — satisfies the runtime-checkable `EvidenceAdapter` protocol;
- `A02_COLLECT_RETURNS_BUNDLE` — `collect_evidence()` returns an `EvidenceBundle`, and exceptions are reported as failures rather than crashing the suite;
- `A03_SERIALIZATION_ROUNDTRIP` — `to_dict`/`from_dict` round-trips;
- `A04_UNKNOWN_PRESERVED` — `None` gate facts serialize to JSON `null`, never `false`/`0`;
- `A05_ASSESS_VALID` — `bundle.assess()` returns a valid `IntegrityAssessment`.

Negative tests in `tests/test_conformance.py` prove the suite rejects a missing
method, a raising adapter, and a wrong return type — it is not a rubber stamp.

**Passing the adapter track is not a completeness proof.** `A01`–`A05` check
contract behavior (shape, serialization, unknown preservation, validity of
`assess()`); they do not require the adapter's bundle to yield a `COMPLETE`
verdict. An honest adapter reporting `PARTIAL` passes the suite. Structural
conformance says nothing about whether the reported gate facts are true of the
source — see §1 and §7.

**What a green suite licenses you to say.** In a full run (suite 0.1.0), 27 of
the 32 checks exercise the library's own logic with library-built synthetic
bundles and 5 (`A01`–`A05`) check the adapter's structure. None of them
verifies that the gate values you reported are true of your source. When you
report a pass, state it as: "passed the structural conformance suite (32/32,
suite 0.1.0); gate-mapping honesty is self-attested by the accompanying
report." Do not report it as source verification, a completeness proof, or an
audit.

**The check count is not always 32.** On failure paths the suite skips checks
it cannot run: an adapter that raises, or returns a wrong type, never yields a
valid bundle, so `A03`–`A05` are skipped and the summary reads `FAIL 28/29`
rather than `x/32`. Read the denominator as "checks that could run", not as a
fixed suite size.

## 6. Reference implementations

Three adapters in the main `chat-audit-mcp` package implement this standard and
pass it verbatim: `ChatExportAdapter` (thin mapping of the existing chat pipeline
facts), `EventJsonlAdapter` (synthetic structured log), and `EmailCsvAdapter`
(synthetic CSV email export). They live in the source-specific package, import
only the public `evidence_mcp` API, and are implementation examples — not part
of the portable core. See `docs/test-records/stage3-adapters-and-integration-0.1.0.md`.

## 7. What this standard does not do

- It adds no runtime dependency and does not extend the MCP server.
- It does not weaken the contract to accommodate any existing implementation.
- It does not treat a structural pass as a semantic coverage proof.
- It does not prove the source data itself is truthful; a receipt attests to
  judgment/record consistency, not to the underlying export.
- It does not yet cover cross-domain value (RAG / agent tool output) — stage 4.
  The standard applies to *controlled* sources an adapter can sweep (exports,
  logs, databases with a bounded scope), not to open-world retrieval whose
  scope cannot be bounded; a zero-hit RAG result is not an in-scope example of
  this contract.

## 8. Full entry point

```python
from evidence_mcp.conformance import run_standard_suite

report = run_standard_suite(my_adapter, my_request)
assert report.ok, report.summary()   # includes gate + terminal + coverage +
                                     # metamorphic + adapter tracks
```

`run_standard_suite()` without arguments runs all standard tracks except the
adapter track; pass an adapter to include it.
