# EBC portable contract - public documents

This file contains verbatim copies of the four public documents referenced by the Gate B independent-implementer task. No source code, no reference adapter, no answer key.

---

## 1. Portable evidence contract

# Portable evidence contract

Version: 0.1.0 — frozen in stage 3.2.

This is the public surface a third-party adapter needs. It depends only on  
`evidence_mcp`; no import from `chat_audit_mcp` is required, and no source  
format is assumed. The wire schema is  
[`evidence-bundle.schema.json`](evidence-bundle.schema.json).

## The five objects

| Object                | Question it answers                              |
| --------------------- | ------------------------------------------------ |
| `EvidenceRequest`     | What was asked for?                              |
| `EvidenceBundle`      | What evidence was actually obtained?             |
| `IntegrityAssessment` | Which completeness gates did that evidence pass? |
| ERC `Judgment`        | What does the evidence permit us to assert?      |
| ERC `Receipt`         | How is the judgment verified and replayed?       |

Each layer is independent. A request never carries an adapter's conclusion;  
a bundle never carries the request's verdict; an assessment never asserts a  
proposition.

## Minimal third-party adapter

```python
from datetime import datetime, timezone
from evidence_mcp import EvidenceAdapter, EvidenceBundle, EvidenceRequest

class MyLogAdapter:
    def collect_evidence(self, request: EvidenceRequest) -> EvidenceBundle:
        # Read your own source. Unknown stays None; never fill in False or 0
        # just to satisfy a type.
        return EvidenceBundle(
            source_exhausted=True,
            record_errors=0,
            scope_coverage_proven=True,
            results_exhausted=True,
            cap_has_more=False,
            basis_refs=("snapshot-1:line-0:line-999",),
            declared_start=request.start,
            declared_end=request.end,
        )

adapter: EvidenceAdapter = MyLogAdapter()   # structural check, no subclassing
bundle = adapter.collect_evidence(
    EvidenceRequest(
        start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end=datetime(2026, 2, 1, tzinfo=timezone.utc),
    )
)
```

`EvidenceAdapter` is a `typing.Protocol`. `isinstance` only confirms the  
method exists; it does not check signatures or return types. Use the shared  
conformance suite for behavioral verification (stage 3.3).

## Gate facts and polarity

| Field                   | Pass condition                    | `None` means                       |
| ----------------------- | --------------------------------- | ---------------------------------- |
| `source_exhausted`      | `True`                            | unknown, not "not exhausted"       |
| `record_errors`         | `0`                               | count unknown, not zero            |
| `scope_coverage_proven` | `True` (+ non-empty `basis_refs`) | unknown                            |
| `results_exhausted`     | `True`                            | unknown                            |
| `cap_has_more`          | `False`                           | cap state unknown (fails the gate) |

`results_exhausted` and `cap_has_more` are not the same thing: pagination can  
be exhausted while a cap still omitted rows. `bundle.assess()` maps these  
facts through the unchanged `assess_completeness()` five-gate decision,  
downgrading `None` to the failing value while keeping the tri-state cap basis  
distinct.

A streaming adapter has no `matched_count` or `page_end` and does not need  
them — those remain internal to the chat adapter.

## Coverage proof rule

`declared_start/end` and `observed_first/last` are **descriptive detail**, not  
proof: equal bounds do not exclude a gap in the middle. An adapter claiming  
`scope_coverage_proven=True` must supply non-empty `basis_refs` (snapshot ids,  
offsets, ranges, record ids); construction rejects the claim otherwise. This  
matches `adapt_completeness()`, which only produces `verified` coverage from  
checkable inputs.

## Serialization

Explicit, not `dataclasses.asdict`:

- `None` → JSON `null` (unknown), distinct from a missing optional field.
- Timestamps → UTC RFC 3339 with `Z`, half-open interval `[start, end)`.
- `tuple` → JSON array; `from_dict` returns tuples, preserving deep immutability.
- The schema marks each field required / nullable / optional. Five gate facts  
  are required-and-nullable so a caller cannot omit its responsibility to  
  evaluate them.

## Adapter-owned evidence

`parser_id`, `cache_mode`, `warnings`, raw scan counts, and any QQ/Telegram/  
JSONL-specific metadata stay in the adapter's own structure beside the bundle.  
The portable bundle carries only cross-source gate evidence.

---

## 2. Conformance Standard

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

| Track                  | Question it answers                                                         | Code path                                                       | Import              |
| ---------------------- | --------------------------------------------------------------------------- | --------------------------------------------------------------- | ------------------- |
| **Gate verdict**       | Do the five gate facts map to the correct completeness category?            | `EvidenceBundle.assess()` → `assess_completeness()`             | `TRACK_GATE`        |
| **Terminal**           | Is a fetch failure / permission denial reported as such and never complete? | `assess_completeness(terminal_status=...)`                      | `TRACK_TERMINAL`    |
| **Coverage semantics** | Is a coverage claim *backed* or merely *declared*?                          | bundle construction guard + `adapt_completeness()` `can_verify` | `TRACK_COVERAGE`    |
| **Metamorphic**        | Do verdicts move only in contract-allowed directions?                       | `dataclasses.replace` on gate facts                             | `TRACK_METAMORPHIC` |
| **Adapter**            | Does a third-party adapter satisfy the public contract?                     | `check_adapter_contract()`                                      | `TRACK_ADAPTER`     |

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

| #  | Case id | Scenario                                          | Track    | Expected                                             |
| -- | ------- | ------------------------------------------------- | -------- | ---------------------------------------------------- |
| 1  | `G01`   | all five gates pass                               | gate     | `COMPLETE`                                           |
| 2  | `G02`   | EOF / source scan not exhausted                   | gate     | `SOURCE_SCAN_INCOMPLETE`, partial                    |
| 3  | `G03`   | in-scope parse errors present                     | gate     | `RECORD_ERRORS`, partial                             |
| 4  | `G04`   | requested scope not proven                        | gate     | `SCOPE_COVERAGE_UNPROVEN`, partial                   |
| 5  | `G05`   | pagination still has a next page                  | gate     | `RESULT_PAGE_NOT_EXHAUSTED`, partial                 |
| 6  | `G06`   | confirmed result-cap omission                     | gate     | `RESULT_LIMIT_REACHED`, basis `result_limit_reached` |
| 7  | `G07`   | result-cap state unknown                          | gate     | `RESULT_LIMIT_REACHED`, basis `result_limit_unknown` |
| 8  | `G08`   | equal first/last bounds only, no continuity proof | coverage | coverage **not** verified; not complete              |
| 9  | `G09`   | cap reached but no extra matches                  | gate     | `COMPLETE` (no automatic omission assumption)        |
| 10 | `G10`   | file read failure                                 | terminal | `FAILED`, never complete                             |
| 11 | `G11`   | permission denied                                 | terminal | `DENIED`, never complete                             |

Coverage-specific checks (the reviewer's "must-verify" items):

| Case id                   | Check                                                                                           | Enforcement path     |
| ------------------------- | ----------------------------------------------------------------------------------------------- | -------------------- |
| `C01_NO_BASIS_REFS`       | `scope_coverage_proven=True` with empty `basis_refs` is rejected                                | bundle construction  |
| `C02_RANGE_OUTSIDE_QUERY` | `verified_range` outside `query_range` → `DECLARED_ONLY` + `VERIFIED_RANGE_OUTSIDE_QUERY_RANGE` | `adapt_completeness` |
| `C03_PAGINATION_UNKNOWN`  | unknown pagination-for-verification → `DECLARED_ONLY`                                           | `adapt_completeness` |
| `C04_PARSE_ERRORS`        | parse errors present → `DECLARED_ONLY`                                                          | `adapt_completeness` |

Note that `C02`–`C04` isolate one variable at a time: the other `can_verify`  
inputs are set to passing values. Otherwise `PAGINATION_EXHAUSTION_UNKNOWN` /  
`PARSE_ERROR_COUNT_UNKNOWN` short-circuit the check and the specific reason  
would never be produced. This is itself a property worth preserving.

## 3. The three hard promises (metamorphic rules)

| Promise                           | Rule                                                                                                  | Case ids                |
| --------------------------------- | ----------------------------------------------------------------------------------------------------- | ----------------------- |
| Unknown is never False            | every gate fact set to `None` must fail the gate; cap-unknown keeps its own basis                     | `M01_*`                 |
| Less evidence never strengthens   | degrading a passing gate to unknown must drop `complete_for_requested_scope` and never raise strength | `M02_*`                 |
| Irrelevant evidence never worsens | adding descriptive timestamp bounds must leave the category unchanged                                 | `M03_IRRELEVANT_BOUNDS` |

Strength is defined by `_strength`: terminal states = 0, `complete` = 1,  
otherwise 0. It is an internal helper, not part of the public verdict.


## 4. PASS / FAIL / INDETERMINATE

| Condition                                             | Verdict                                               |
| ----------------------------------------------------- | ----------------------------------------------------- |
| All five gates pass and coverage is actually verified | **COMPLETE** — may support an evidence-bounded claim  |
| Any gate fails or is unknown                          | **PARTIAL / INDETERMINATE** — never claim complete    |
| Fetch failed or access denied                         | **FAILED / DENIED** — terminal; separate from partial |
| Coverage backed only by equal bounds or prose         | **DECLARED_ONLY** — descriptive detail, not proof     |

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

## 8. Full entry point

```python
from evidence_mcp.conformance import run_standard_suite

report = run_standard_suite(my_adapter, my_request)
assert report.ok, report.summary()   # includes gate + terminal + coverage +
                                     # metamorphic + adapter tracks
```

`run_standard_suite()` without arguments runs all standard tracks except the  
adapter track; pass an adapter to include it.

---

## 3. Wire schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:evidence-mcp:evidence-bundle:0.1.0",
  "title": "evidence-mcp portable evidence request and bundle",
  "description": "Wire contract for third-party adapters. Three field states are distinguished: required-and-non-null, required-but-nullable (unknown evidence), and optional (present only when the adapter has the detail). A null gate fact is never read as false or zero.",
  "type": "object",
  "additionalProperties": false,
  "required": ["request", "bundle"],
  "properties": {
    "request": { "$ref": "#/$defs/evidenceRequest" },
    "bundle": { "$ref": "#/$defs/evidenceBundle" }
  },
  "$defs": {
    "utcInstant": {
      "type": "string",
      "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]+)?Z$"
    },
    "evidenceRequest": {
      "type": "object",
      "additionalProperties": false,
      "required": ["start", "end"],
      "properties": {
        "start": {
          "$ref": "#/$defs/utcInstant",
          "description": "Half-open interval start [start, end). Required, non-null."
        },
        "end": {
          "$ref": "#/$defs/utcInstant",
          "description": "Half-open interval end [start, end). Required, non-null, must be after start."
        },
        "query_filters": {
          "type": "array",
          "description": "Optional. Opaque request filters; adapter-owned semantics.",
          "items": true
        },
        "max_messages": {
          "description": "Optional, nullable. Request cap; null means no cap was requested.",
          "type": ["integer", "null"],
          "minimum": 1
        },
        "page_size": {
          "description": "Optional, nullable. Requested page size.",
          "type": ["integer", "null"],
          "minimum": 1
        },
        "offset": {
          "description": "Optional. Requested record offset; defaults to 0.",
          "type": "integer",
          "minimum": 0,
          "default": 0
        }
      }
    },
    "evidenceBundle": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "source_exhausted",
        "record_errors",
        "scope_coverage_proven",
        "results_exhausted",
        "cap_has_more"
      ],
      "properties": {
        "source_exhausted": {
          "description": "Required, nullable. True only after the source was consumed to its defined end; null means unknown.",
          "type": ["boolean", "null"]
        },
        "record_errors": {
          "description": "Required, nullable. Count of relevant record errors; null means the count is unknown, not zero.",
          "type": ["integer", "null"],
          "minimum": 0
        },
        "scope_coverage_proven": {
          "description": "Required, nullable. Adapter verdict that the requested scope is covered; true requires non-empty basis_refs. Null means unknown.",
          "type": ["boolean", "null"]
        },
        "results_exhausted": {
          "description": "Required, nullable. True means pagination is done (gate pass); null means unknown.",
          "type": ["boolean", "null"]
        },
        "cap_has_more": {
          "description": "Required, nullable. True means a confirmed omission by the result cap; false means proven no omission; null means cap state unknown.",
          "type": ["boolean", "null"]
        },
        "basis_refs": {
          "description": "Optional. Checkable references backing a coverage claim. Required in effect when scope_coverage_proven is true.",
          "type": "array",
          "items": { "type": "string", "minLength": 1 },
          "uniqueItems": true,
          "default": []
        },
        "declared_start": {
          "description": "Optional, nullable. Source-declared coverage bound; descriptive detail, not proof.",
          "type": ["string", "null"],
          "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]+)?Z$"
        },
        "declared_end": {
          "description": "Optional, nullable. Source-declared coverage bound; descriptive detail, not proof.",
          "type": ["string", "null"],
          "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]+)?Z$"
        },
        "observed_first": {
          "description": "Optional, nullable. Observed first record time; boundary evidence only.",
          "type": ["string", "null"],
          "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]+)?Z$"
        },
        "observed_last": {
          "description": "Optional, nullable. Observed last record time; boundary evidence only.",
          "type": ["string", "null"],
          "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\\.[0-9]+)?Z$"
        }
      },
      "allOf": [
        {
          "if": {
            "properties": { "scope_coverage_proven": { "const": true } },
            "required": ["scope_coverage_proven"]
          },
          "then": {
            "properties": { "basis_refs": { "minItems": 1 } },
            "required": ["basis_refs"]
          }
        }
      ]
    }
  }
}

```

---

## 4. Package README

# evidence-mcp

Small, source-neutral Python library for expressing whether an MCP result is  
complete for the scope an Agent requested. It is suitable for chat, email,  
meeting, invoice, log, crawl, and document adapters.

Install this as its own distribution from the monorepo root:

```bash
python -m pip install ./packages/evidence-mcp
```

The package is published on PyPI as `evidence-mcp` (version 0.1.0):

```bash
python -m pip install evidence-mcp
```

For development from a checkout, install the local path instead:

```bash
python -m pip install ./packages/evidence-mcp
```

Building and installing the wheel from a clean environment is verified — see  
[`docs/test-records/evidence-mcp-wheel-install-erc.md`](../../docs/test-records/evidence-mcp-wheel-install-erc.md).

The library has no runtime dependencies and performs no I/O. The caller  
provides evidence for five gates: source exhaustion, record errors, requested  
scope coverage, result pagination, and result caps. Unknown evidence must be  
treated as incomplete. See the repository's  
[`SPEC.md`](docs/SPEC.md) for the design contract (evidence-bounded claims,  
the two layers, and the EXISTS/ABSENT asymmetry), the  
[`evidence-mcp-protocol.md`](docs/evidence-mcp-protocol.md) for the interface,  
and [`evidence-mcp.schema.json`](docs/evidence-mcp.schema.json) for the wire  
format. Third-party adapters should start from the portable  
[`contract.md`](docs/contract.md) (`EvidenceRequest` / `EvidenceBundle` /  
`EvidenceAdapter`) and its  
[`evidence-bundle.schema.json`](docs/evidence-bundle.schema.json), then prove  
conformance against the public [`conformance.md`](docs/conformance.md) standard  
(`evidence_mcp.conformance`: 11-scenario matrix, metamorphic rules, adapter  
checks). Worked examples that pass this standard live in the main package as  
`chat_audit_mcp.evidence_adapters` (chat / synthetic JSONL / synthetic email).


## Minimal use

```python
from evidence_mcp import BasisLabels, assess_completeness

assessment = assess_completeness(
    source_exhausted=True,
    record_errors=0,
    scope_coverage_proven=True,
    results_exhausted=True,
    result_limit_reached=False,
    basis_labels=BasisLabels(
        complete="parsed_from_file_end",
        scope_coverage_unproven="file_time_coverage_partial",
    ),
)
print(assessment.to_dict())
```

The library decides only the portable integrity classification. It does not  
provide authorization, source provenance, auditing, persistence, or guarantees  
about upstream source history.

## ERC: Evidence Requirement Contract

Alongside the five gates, the package ships `evidence_mcp.erc` — a  
deterministic, dependency-free sufficiency protocol. It turns "is the evidence  
enough?" from an implicit model judgment into a machine-checkable verdict with  
inputs, rules, reasons and receipts. It answers `satisfied / partially_satisfied
/ unsatisfied / indeterminate`; when coverage is unproven it returns  
`indeterminate` instead of inventing an answer.

The public API is exported from `evidence_mcp.erc`: the strict models  
(`EvidenceRequirement`, `EvidenceDeclaration`, `EvidenceObject`,  
`JudgmentReceipt`, ...), the compiler (`compile_requirement`), the screening  
and judgment stages (`validate_evidence`, `run_judgment`), the conservative  
five-gate adapter (`adapt_completeness`) and the receipt layer  
(`build_receipt`, `verify_receipt`, `replay_judgment`). See the full contract in  
[`erc-p0-plan.md`](../../docs/erc-p0-plan.md) and the static  
[`erc.schema.json`](docs/erc.schema.json).

### Minimal judgment

The shortest runnable example lives in  
[`examples/erc_minimal.py`](examples/erc_minimal.py). One requirement, one  
declaration, one matching witness:

```python
from evidence_mcp.erc import (
    EvidenceDeclaration,
    EvidenceObject,
    EvidenceRequirement,
    run_judgment,
)

requirement = EvidenceRequirement.from_dict({
    "proposition": {
        "type": "EXISTS",
        "match": {"kind": "exact_field", "field": "text", "value": "hello"},
        "range": {"start": "2026-01-01T00:00:00Z", "end": "2026-02-01T00:00:00Z"},
    }
})
declaration = EvidenceDeclaration.from_dict({ ... })  # verified basis; see example file
witness = EvidenceObject.from_dict({ ... })           # matching, verified witness

overall, obligations = run_judgment(requirement, declaration, (witness,), "snap-1")
assert overall.value == "satisfied"
```

Run it from a source checkout or an installed wheel:

```bash
python packages/evidence-mcp/examples/erc_minimal.py     # source checkout
# output: overall: satisfied / EXISTENCE_WITNESS pass witness_found
```

For the full five-gate → adapter → judgment → receipt → verify → replay chain  
on one shared incomplete data set, run  
[`examples/erc_vertical_slice.py`](examples/erc_vertical_slice.py). On that data  
`EXISTS` is `satisfied` while `ABSENT` stays `indeterminate` — a partial source  
never proves "absent".

### Verify a wheel install

Build and install the distribution in a clean environment, then check the  
public import surface:

```bash
python -m build packages/evidence-mcp                    # produces dist/*.whl
python -m venv /tmp/erc-venv && /tmp/erc-venv/bin/pip install dist/evidence_mcp-*.whl
/tmp/erc-venv/bin/python -c "from evidence_mcp.erc import EvidenceRequirement, run_judgment; print('import ok')"
/tmp/erc-venv/bin/python packages/evidence-mcp/examples/erc_minimal.py   # overall: satisfied
```

### Honest boundaries

`evidence_mcp.erc` is a protocol-level judgment, not a trust authority:

- `quote_verified` and `claim_verified` mean the quote locates and the claim  
  traces to a fixed snapshot — **not** that the proposition is true.
- `input_digest` identifies "did the input change"; it is **not** a signature  
  or proof of source authenticity.
- A valid receipt proves internal consistency and controlled replayability;  
  it does **not** prove the source is genuine, the data untampered, or that a  
  human approved any step.
- P0 supports only `EXISTS` / `ABSENT` with `exact_field` matching. `TREND`,  
  compound propositions, regex, LLM-based final verdicts and cross-language  
  canonical JSON are P1 and not implemented.
  
 