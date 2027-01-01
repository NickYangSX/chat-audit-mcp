# Portable evidence contract

Version: 0.1.0 — frozen in stage 3.2.
Clarifications (2026-12-27): prose only; normative rules, the wire schema and
the version are unchanged.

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
        )

adapter: EvidenceAdapter = MyLogAdapter()   # structural check, no subclassing
bundle = adapter.collect_evidence(
    EvidenceRequest(
        start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end=datetime(2026, 2, 1, tzinfo=timezone.utc),
    )
)
```

`declared_start/end` are deliberately omitted: a raw log does not declare
coverage bounds, and copying `request.start/end` into them would describe what
was asked, not what the source declared.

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

Three polarity cases that need an explicit rule:

- **`record_errors` relevance.** Count in-scope record errors. When a corrupt
  record's scope cannot be determined (for example, its timestamp is
  unrecoverable), count it rather than silently assuming it lies outside the
  requested window; the conservative direction is to report the error, never
  to round it to zero. `None` is for a count the adapter genuinely could not
  obtain, not for a count of zero.
- **`scope_coverage_proven=False` vs `None`.** `False` means the adapter
  positively determined that the requested scope is not covered; `None` means
  it could not determine whether the scope is covered. Both fail the gate
  (`bundle.assess()` downgrades both to the failing value), and only `True`
  with non-empty `basis_refs` can pass it.
  A record whose place in the timeline cannot be determined — the same case
  that forces it into `record_errors` — also prevents a coverage proof: it
  may belong to the requested window, so `scope_coverage_proven=True` must
  never be reported alongside it. Which failing value applies follows the
  split above: a detected in-window gap is a positive determination (`False`);
  an unplaceable record in a source whose continuity cannot be checked is
  "cannot determine" (`None`). Either way the gate fails, and the reason
  belongs in `basis_refs` or the adapter's own scan detail.
- **`cap_has_more=False` vs `None`.** `False` requires proof that no omission
  was caused by a result cap. An adapter that applies no cap of its own can
  affirmatively rule out cap omission; if the source API cannot disclose
  whether a cap was applied, return `None` — do not coerce an unprovable cap
  state to `False`. This is the same unknown-is-not-false rule as the other
  gates, applied to the cap.
  A requested cap that never bound does not make `False` unavailable: when
  the request carried `max_messages` and the adapter read the source to the
  end with fewer matches than that cap, no row was omitted *because of* the
  cap, so `False` is the honest value. `None` is for a cap state the adapter
  could not determine — not for a cap it applied and observed not to bind.

## Coverage proof rule

`declared_start/end` and `observed_first/last` are **descriptive detail**, not
proof: equal bounds do not exclude a gap in the middle. An adapter claiming
`scope_coverage_proven=True` must supply non-empty `basis_refs` (snapshot ids,
offsets, ranges, record ids); construction rejects the claim otherwise. This
matches `adapt_completeness()`, which only produces `verified` coverage from
checkable inputs.

What constitutes proof is source-specific and adapter-owned, but the floor is
the same everywhere: the `basis_refs` must let a verifier with source access
reconstruct how the requested scope was swept. Reaching EOF, or observing that
first/last records equal the requested bounds, is not by itself proof when
gaps or unparseable records remain. Refs name the checkable evidence; they are
not a substitute for it.

Some proof patterns are clearly sufficient and worth naming. For a periodic,
sequentially numbered source (serial frames, sampled telemetry, paged sequence
ids), a sweep is provable when all of the following hold and are visible in
`basis_refs`: the source was read to EOF; the numbering is contiguous over the
swept range with every detected gap named (for example `gap-seq-120..149`);
no record in the swept range failed to parse; and no record remains whose
place in the timeline cannot be determined. The requested window is
reconstructed from the numbering itself, so the sequence need not start at 0 —
what matters is that the swept sequence range maps onto the requested interval
under the declared sampling period, and that any gap inside that interval is
named rather than smoothed over. A gap inside the window makes the claim
`False`, never `True`.

One boundary worth stating explicitly: `verified` coverage means the
checkable inputs (pagination exhausted, zero parse errors, non-empty
`basis_refs`, a verified range inside the query range) hold under the rules.
It is rule-level verification, not an independent audit of the source — the
judge never reads what `basis_refs` point at. Independently confirming the
source itself (for example, reconciling an external manifest against what was
actually observed) is a separate step that lives outside this contract.

`basis_refs` may also be supplied when `scope_coverage_proven` is `False` or
`None`: they describe the evidence that was inspected, not the verdict that
was reached.

Ref grammar is adapter-owned: the contract requires only that `basis_refs` be
non-empty and unique. For orientation, one external implementation mixed
`snapshot-1:line-1:line-334` (the scanned line range), `snapshot-1:seq-0..119`
(a contiguous sequence range), `snapshot-1:gap-seq-120..149` (a detected gap)
and `snapshot-1:line-155:parse-error` (one failing record) in a single bundle.
Mixing locator kinds is allowed; these are examples, not a required format.

## Terminal status (short-circuit)

`EvidenceBundle` has no `terminal_status` field: its five gate facts are
required-and-nullable so every adapter must decide what it observed about each
gate. A read failure or permission denial must **not** be expressed by
fabricating gate facts (for example `source_exhausted=False` or
`scope_coverage_proven=False`); it goes through
`assess_completeness(..., terminal_status=FetchStatus.FAILED | DENIED)` instead
(with the four required gate arguments still supplied, as in
`conformance.py`'s `terminal_matrix()`).

Terminal status short-circuits before any gate is evaluated. Consequently:

- `scope_coverage_proven` and the other four gate facts have no defined
  `False` vs `None` value on a terminal path — those gates were never assessed.
- `is_truncated` is `false` and `complete_for_requested_scope` is `false`,
  because no usable result was produced (see `SPEC.md` §3).
- `completeness_category` and `completeness_basis` are `failed` or `denied`;
  `deficiencies` lists only that terminal failure, never five gate failures.
- The conformance suite's `terminal_matrix()` (G10/G11) checks that a terminal
  state is never reported complete. These checks run on
  `assess_completeness(..., terminal_status=...)`, not on `EvidenceBundle`.

A terminal `failed` / `denied` assessment is neither a claim that the source is
empty nor that the request was served; it is distinct from transport or call
completion.

**Non-normative note — library behavior outside this contract.** This contract
defines terminal states `failed` and `denied` only. The library additionally
accepts `terminal_status=FetchStatus.PARTIAL`; that path is **not** part of
this contract, and whether it should become normative is undecided. For
reference, with default `BasisLabels` it currently returns `is_truncated=true`
and `complete_for_requested_scope=false`, and derives the outcome from
`result_limit_reached`:

- `None` — category `result_limit_reached`, basis `result_limit_unknown`,
  `deficiencies` `["result_limit_unknown"]`.
- `True` — category `result_limit_reached`, basis `result_limit_reached`,
  `deficiencies` `["result_limit_reached"]`.
- `False` — category `source_scan_incomplete`, basis `source_scan_incomplete`,
  `deficiencies` `["source_scan_incomplete"]`.

`chat-audit-mcp` reaches it on one production path (`MAX_MESSAGES_REACHED`).
Implementers of this contract may reject it; nothing here changes the
`failed` / `denied` rules above.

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
