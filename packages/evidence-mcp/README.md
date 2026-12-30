# evidence-mcp

[![PyPI](https://img.shields.io/pypi/v/evidence-mcp)](https://pypi.org/project/evidence-mcp/) [![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/) [![License: MIT](https://img.shields.io/badge/license-MIT-green)](../../LICENSE)

A small, source-neutral Python library for evidence-bounded claims in AI agents.
It rests on one practical premise: **a false "absent" usually costs more than an
extra false alarm** — missing a real objection or compliance violation is worse
than doing one extra lookup. So the library preserves `None` (unknown) instead
of turning "not found" into "does not exist".

It has two layers:

- **Lower layer (five gates / `assess_completeness`) — expected vs received.**
  Like receiving a parcel: a manifest says what should have arrived, and the
  count says what did. An adapter declares the requested scope and coverage
  boundary (expected), then reports what it actually observed, together with
  checkable trace references (`basis_refs`, snapshot IDs, offsets, declared
  ranges) that a verifier with source access can re-check. "I read everything"
  by itself is never a coverage proof.
- **Upper layer (`evidence_mcp.erc`) — what the evidence permits you to claim.**
  It compiles `EXISTS` / `ABSENT` into mechanical obligations, judges them
  deterministically, and emits replayable receipts. `EXISTS` needs one valid
  witness; `ABSENT` additionally requires verified coverage, an exhausted
  query, and no counterexample. This upper layer is what distinguishes the
  library from an ordinary data-completeness checker.

For adapters that can produce a checkable expected boundary — chat, email,
meeting, invoice, log, crawl, and document sources.

Install this as its own distribution from the monorepo root:

```bash
python -m pip install ./packages/evidence-mcp
```

The package is published on PyPI as `evidence-mcp` (version 0.1.2):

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

## Conformance helpers

`evidence_mcp.conformance` is public API. `default_request()` is a function —
call it — returning a ready `EvidenceRequest` over 2026-01-01 to 2026-02-01
for runs where you have no request of your own. `run_standard_suite(adapter,
request)` is the single acceptance entry point (all tracks; the adapter track
is included when an adapter is passed), and `check_adapter_contract(adapter,
request)` runs the adapter track only (5 checks). A `ConformanceReport`
exposes `report.ok` and `report.failures` as **properties** — access them
without parentheses, `failures()` raises `TypeError` — while
`report.summary()` is a method.

## ERC: Evidence Requirement Contract

Alongside the five gates, the package ships `evidence_mcp.erc` — a
deterministic, dependency-free sufficiency protocol. It turns "is the evidence
enough?" from an implicit model judgment into a machine-checkable verdict with
inputs, rules, reasons and receipts. It answers `satisfied / partially_satisfied
/ unsatisfied / indeterminate`; when coverage is unproven it returns
`indeterminate` instead of inventing an answer. This layer answers "what may
the caller actually assert?", not merely "was the fetch complete?" — the
latter is an input, not the whole judgment.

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

### When not to use this library

- **When a false "absent" is cheap.** The five gates and strict `ABSENT`
  obligations exist to suppress costly misses; for quick rough scans, they are
  not worth the complexity.
- **When the source has no expected boundary to reconcile against** (web search,
  arbitrary loose files). There is no manifest of what should have arrived, so
  coverage cannot be proven and `None` is the honest answer, never `COMPLETE`.
- **When you need source authenticity, tamper-freedom, human approval, or an
  authorization token.** Receipts prove internal consistency and replayability
  only; `satisfied` is not a release gate.
- **When you need trends, bounded counts, compound propositions, or regex.**
  P0 supports only `EXISTS` / `ABSENT` with `exact_field` matching.
