# AMBIGUITY_LOG — spec ambiguities found by blind implementers

Every implementer who works only from the public docs (isolated LLM runs
now; external human implementers when Gate B happens) hits points where the
docs do not decide something. Each such point is logged here verbatim in
substance, with a disposition and, when landed, the fixing commit hash.

Entry format: `RT-<run>-<n>` (run `1` = the 2026-12-27 LLM blind run,
[`run1/REPORT.md`](run1/REPORT.md) §3), document + section, the ambiguity,
the implementer's decision, and the disposition.

Status legend: **open** (undecided) · **doc-fix proposed** (concrete edit
drafted, awaiting approval) · **fixed in `<hash>`** (prose clarification
landed in `packages/evidence-mcp/docs/`, no schema/version change) ·
**adapter-owned** (the contract deliberately leaves this to the adapter).

**Run-1 disposition (2026-12-27):** RT-1-1 through RT-1-7 were fixed in
`6b562f1` (prose-only clarifications in `contract.md` and `conformance.md`).
RT-1-8 and RT-1-9 remain **adapter-owned** by design.

| ID | Doc / section | Ambiguity | Implementer chose | Status |
|----|---------------|-----------|-------------------|--------|
| RT-1-1 | `contract.md` gate facts; schema `record_errors` ("relevant record errors") | "Relevant" is undefined. Is a corrupt line outside the window relevant? Is an unparseable line (timestamp unknowable) in scope? | Count any line whose timestamp cannot be recovered — cannot prove it out of scope | **fixed in `6b562f1`**: `contract.md` defines relevance as counting errors whose scope cannot be determined; `None` reserved for an unobtainable count |
| RT-1-2 | `contract.md` coverage proof rule | What *does* prove coverage for a filter over a fully-read file? Full EOF scan + refs? Something stronger? The worked example hints "whole file read" suffices | Full EOF scan, zero unparseable lines, ≥1 in-scope record ⇒ proven; any unrecoverable line ⇒ `None` | **fixed in `6b562f1`**: states the floor (refs must let a source-access verifier reconstruct the scope sweep; EOF/bounds alone insufficient when gaps remain) without binding domain-specific proof rules |
| RT-1-3 | `contract.md` gate facts; `conformance.md` G04 | When is `scope_coverage_proven=False` (as opposed to `None`) the honest value? G04 conflates both at verdict level | `None` = cannot determine; `False` = positively determined not covered (never emitted here) | **fixed in `6b562f1`**: defines `False` (positively determined not covered) vs `None` (cannot determine), and notes both fail the gate; no example of a legitimate `False` was added |
| RT-1-4 | schema `cap_has_more`; `contract.md` polarity | "No cap was applied" vs "cap applied, omitted nothing" — both `False`? Or should a cap-less adapter return `None`? | `False` — no cap existed, so no cap omitted anything | **fixed in `6b562f1`**: distinguishes an adapter that applies no cap (affirmative `False`) from a source API that cannot disclose cap state (must be `None`, never coerced); complements red-team RT02 |
| RT-1-5 | `contract.md` minimal example (lines 41–42) vs schema | The example passes `request.start/end` into `declared_start/end`, but the schema defines them as *source-declared* bounds — copying the request copies what was asked, not what the source declares | `None` (a raw JSONL declares nothing); flagged the example as actively misleading | **fixed in `6b562f1`**: removed both lines from the example and added a note explaining why `declared_*` is omitted |
| RT-1-6 | `contract.md` coverage proof rule | May `basis_refs` be non-empty when `scope_coverage_proven` is not `True`? Semantics undocumented (suite accepts it) | Always emit refs describing the scan, even when the verdict is unknown | **fixed in `6b562f1`**: states refs may accompany `False`/`None` claims — they name inspected evidence, not the verdict |
| RT-1-7 | `conformance.md` §4–§5 | Does passing the suite require a `COMPLETE` verdict, or only contract-conformant behavior? (Docs don't say the adapter track is structural) | Implemented honestly (PARTIAL verdict) and trusted 32/32 | **fixed in `6b562f1`**: `conformance.md` §5 now states `A01`–`A05` check contract behavior only; an honest PARTIAL adapter passes; structural conformance is not a completeness proof |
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
