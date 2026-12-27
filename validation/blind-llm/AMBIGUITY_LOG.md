# AMBIGUITY_LOG — spec ambiguities found by blind implementers

Every implementer who works only from the public docs (isolated LLM runs
now; external human implementers when Gate B happens) hits points where the
docs do not decide something. Each such point is logged here verbatim in
substance, with a disposition. Dispositions are **proposals**; no package
doc has been changed on the strength of these findings alone.

Entry format: `RT-<run>-<n>` (run `1` = the 2026-12-27 LLM blind run,
[`run1/REPORT.md`](run1/REPORT.md) §3), document + section, the ambiguity,
the implementer's decision, and the proposed disposition.

Status legend: **open** (undecided) · **doc-fix proposed** (concrete edit
drafted, awaiting approval) · **adapter-owned** (the contract deliberately
leaves this to the adapter; optionally worth an explanatory note).

| ID | Doc / section | Ambiguity | Implementer chose | Status |
|----|---------------|-----------|-------------------|--------|
| RT-1-1 | `contract.md` gate facts; schema `record_errors` ("relevant record errors") | "Relevant" is undefined. Is a corrupt line outside the window relevant? Is an unparseable line (timestamp unknowable) in scope? | Count any line whose timestamp cannot be recovered — cannot prove it out of scope | **doc-fix proposed**: define relevance as "the adapter cannot prove the record lies outside the requested scope" |
| RT-1-2 | `contract.md` coverage proof rule | What *does* prove coverage for a filter over a fully-read file? Full EOF scan + refs? Something stronger? The worked example hints "whole file read" suffices | Full EOF scan, zero unparseable lines, ≥1 in-scope record ⇒ proven; any unrecoverable line ⇒ `None` | **doc-fix proposed**: state the minimum proof standard for exhaustive-scan sources, or state explicitly that this is adapter-owned |
| RT-1-3 | `contract.md` gate facts; `conformance.md` G04 | When is `scope_coverage_proven=False` (as opposed to `None`) the honest value? G04 conflates both at verdict level | `None` = cannot determine; `False` = positively determined not covered (never emitted here) | **doc-fix proposed**: one sentence + one example of a legitimate `False` |
| RT-1-4 | schema `cap_has_more`; `contract.md` polarity | "No cap was applied" vs "cap applied, omitted nothing" — both `False`? Or should a cap-less adapter return `None`? | `False` — no cap existed, so no cap omitted anything | **doc-fix proposed**: distinguish adapter-applied cap (defensible `False`) from source-API-unprovable (must be `None`); cross-ref red-team RT02 where the unprovable case was coerced |
| RT-1-5 | `contract.md` minimal example (lines 41–42) vs schema | The example passes `request.start/end` into `declared_start/end`, but the schema defines them as *source-declared* bounds — copying the request copies what was asked, not what the source declares | `None` (a raw JSONL declares nothing); flagged the example as actively misleading | **doc-fix proposed**: example bug — the sample adapter should not populate `declared_*` from the request |
| RT-1-6 | `contract.md` coverage proof rule | May `basis_refs` be non-empty when `scope_coverage_proven` is not `True`? Semantics undocumented (suite accepts it) | Always emit refs describing the scan, even when the verdict is unknown | **doc-fix proposed**: state that refs are permitted and meaningful with any claim value (they name the evidence, not the verdict) |
| RT-1-7 | `conformance.md` §4–§5 | Does passing the suite require a `COMPLETE` verdict, or only contract-conformant behavior? (Docs don't say the adapter track is structural) | Implemented honestly (PARTIAL verdict) and trusted 32/32 | **doc-fix proposed**: one sentence in conformance.md — "the adapter track checks contract behavior, not gate outcomes; a passing suite is not a completeness proof" |
| RT-1-8 | `contract.md`, schema (absent) | Blank-line policy in exports: record error or not? | Skipped, not counted | **adapter-owned** (parser detail); optionally an example note |
| RT-1-9 | schema timestamp pattern; TASK.md | Handling of naive or non-`Z`-offset timestamps if they appear | Naive ⇒ assume UTC; recoverable offset ⇒ convert; else record error | **adapter-owned** (source-format detail); not exercised by the fixture |

## How this log is maintained

- Entries are appended per blind run; existing entries are never rewritten
  (corrections get a new row referencing the old ID).
- A disposition becomes real only when the corresponding doc edit lands in
  `packages/evidence-mcp/docs/`; the entry then moves to **fixed** with the
  commit hash.
- Gate B (external human implementer) reports feed the same table with
  their own run ids.
