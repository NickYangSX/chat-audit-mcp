# Portable evidence contract

Version: 0.1.0 — frozen in stage 3.2.

This is the public surface a third-party adapter needs. It depends only on
`evidence_mcp`; no import from `chat_audit_mcp` is required, and no source
format is assumed. The wire schema is
[`evidence-bundle.schema.json`](evidence-bundle.schema.json).

## The five objects

| Object | Question it answers |
| --- | --- |
| `EvidenceRequest` | What was asked for? |
| `EvidenceBundle` | What evidence was actually obtained? |
| `IntegrityAssessment` | Which completeness gates did that evidence pass? |
| ERC `Judgment` | What does the evidence permit us to assert? |
| ERC `Receipt` | How is the judgment verified and replayed? |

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

| Field | Pass condition | `None` means |
| --- | --- | --- |
| `source_exhausted` | `True` | unknown, not "not exhausted" |
| `record_errors` | `0` | count unknown, not zero |
| `scope_coverage_proven` | `True` (+ non-empty `basis_refs`) | unknown |
| `results_exhausted` | `True` | unknown |
| `cap_has_more` | `False` | cap state unknown (fails the gate) |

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
