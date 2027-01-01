# AMBIGUITY_LOG — spec ambiguities found by blind implementers

Every implementer who works only from the public docs (isolated LLM runs
now; external human implementers when Gate B happens) hits points where the
docs do not decide something. Each such point is logged here verbatim in
substance, with a disposition and, when landed, the fixing commit hash.

Entry format: `RT-<run>-<n>` (run `1` = the 2026-12-27 LLM blind run,
[`run1/REPORT.md`](run1/REPORT.md) §3; run `2` = the 2026-12-29 Gate B
external human run,
[`../gate-b/run1/FEEDBACK.md`](../gate-b/run1/FEEDBACK.md); run `3` = the
2026-12-30 cross-language community cross-check by the same external
implementer, [`../crosslang/`](../crosslang/README.md)), document +
section, the ambiguity, the implementer's decision, and the disposition.

Status legend: **open** (undecided) · **doc-fix proposed** (concrete edit
drafted, awaiting approval) · **applied in working tree** (edit written,
awaiting its commit) · **fixed in `<hash>`** (prose clarification
landed in `packages/evidence-mcp/docs/`, no schema/version change) ·
**adapter-owned** (the contract deliberately leaves this to the adapter).

**Run-1 disposition (2026-12-27):** RT-1-1 through RT-1-7 were fixed in
`6b562f1` (prose-only clarifications in `contract.md` and `conformance.md`).
RT-1-8 and RT-1-9 remain **adapter-owned** by design.

**Run-2 disposition (2026-12-29, Gate B first external pass):** findings
F1–F9 from the Gate B report ([`../gate-b/RUNS.md`](../gate-b/RUNS.md))
are logged as RT-2-1…RT-2-9. Three extend residuals of the run-1 fixes
(RT-2-1 → RT-1-2's unbound floor; RT-2-2 → RT-1-3's missing
legitimate-`False` example; RT-2-3 → RT-1-4's no-cap rule). All edits are
prose-only. RT-2-5, RT-2-6, RT-2-8 and the repo side of RT-2-9 landed in
`59fbe7a`; the `contract.md` edits (RT-2-1…RT-2-4) landed in `1da6165`
with the rules 0.1.1 P0 refinement commit. RT-2-7 is a library-behavior
question, not a doc gap: it stays **open** with a characterization test
(`63dbda1`) and GitHub issue #15 rather than being silently changed during
the protocol freeze. The handout gist was regenerated after `1da6165`, so
the RT-2-9 gist-side edit is now live as well.

**Run-3 disposition (2026-12-30, cross-language community cross-check):** the
same external implementer re-ran the wire rules in 8 languages from a
language-neutral spec of their own ([`../crosslang/`](../crosslang/README.md),
archived from `286197767/chat-audit-mcp@validation/crosslang-v012`). Assessment
kernel 1976/1976 and adapter assessment 96/96 agree; residual bundle
differences stay confined to `a-06` / `a-07`. This is a **community
cross-check, not official test vectors**: it is not a second human independent
implementer (seven non-Python implementations are LLM-written and were not
line-by-line audited), and it does not cover `evidence_mcp.erc/`. Its open
points are logged as RT-3-1…RT-3-5; **none changes library behavior or the
frozen docs during the protocol freeze** — every one is either already
documented or deferred as a wire-level decision. The one follow-up that did
land is RT-3-5's **non-normative note** in `6577b1d` (`contract.md`
§Terminal status), which records the observed `PARTIAL` behavior without
making it normative; the normative decision stays deferred. Maintainer-side
reproduction (does not count as an additional run): the Python baseline re-run
against the current `packages/evidence-mcp/src` reproduced all 259 archived
results byte-for-byte.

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
| RT-2-1 (F1) | `contract.md` coverage proof rule (residual of RT-1-2) | The floor says refs must let a verifier reconstruct the sweep, but never decides what *suffices* for periodic-sequence sources: does seq continuity + fixed sampling interval + EOF constitute a proof? How to reconstruct the requested window when numbering does not start at 0? | Treated gapless seq + fixed 10s interval + zero parse errors + EOF as sufficient; recorded seq ranges and gap ranges in `basis_refs` | **fixed in `1da6165`** (`contract.md`): accepted proof pattern for periodic-sequence sources; the floor itself stays unbound |
| RT-2-2 (F2) | `contract.md` gate facts; RT-1-3's `False`-vs-`None` split | Unlocatable corrupt rows must be counted in `record_errors`, but do they also force `scope_coverage_proven=False`? | `False` — the row may fall inside the window, so coverage is determined unprovable | **fixed in `1da6165`** (`contract.md`): an unplaceable record forbids `True`; `False` only on positive determination (e.g. a detected in-window gap), `None` otherwise — a refinement of the implementer's blanket `False`, and the legitimate-`False` example RT-1-3's fix said was missing |
| RT-2-3 (F3) | `contract.md` `cap_has_more` polarity (residual of RT-1-4); handout CLARIFICATIONS #3 | Request carries `max_messages`, matches stay below it after a full read — may `cap_has_more` be `False`, or must it be `None`? CLARIFICATIONS #3 answers this but self-describes as non-normative, subordinate to the frozen doc | `False` after reading the entire file (no truncation confirmed) | **fixed in `1da6165`** (`contract.md`, mirror of RT-1-4's no-cap rule): a cap that never bound permits `False`; handout CLARIFICATIONS #3 ([`../gate-b/handout/CLARIFICATIONS.md`](../gate-b/handout/CLARIFICATIONS.md)) is marked superseded in the regenerated gist |
| RT-2-4 (F4) | `contract.md` `basis_refs` (RT-1-6 fixed the may-accompany rule) | No grammar for ref ids: may line ranges, seq ranges, gap ranges, and per-line error refs be mixed in one bundle? | Mixed `snapshot-1:line-1:line-N`, `:seq-a..b`, `:gap-seq-a..b`, `:line-N:parse-error` freely | **adapter-owned** (naming detail; non-empty + unique remains the only normative rule); informative examples paragraph **fixed in `1da6165`** (`contract.md`) |
| RT-2-5 (F5) | `README` public API surface | `default_request()` and `ConformanceReport.failures` are attributes, not methods — not stated in the public docs (only CLARIFICATIONS #8) | Used them as attributes after consulting CLARIFICATIONS | **fixed in `59fbe7a`** (README "Conformance helpers"). Note the implementer's F5 was half inaccurate: `default_request()` is a function, only `report.failures` is a property — handout CLARIFICATIONS #8 was already correct. The gist mirror `EBC_PUBLIC_DOCS.md` ([`../gate-b/handout/EBC_PUBLIC_DOCS.md`](../gate-b/handout/EBC_PUBLIC_DOCS.md)) was regenerated after `1da6165` |
| RT-2-6 (F6) | `conformance.md` §5 (extends RT-1-7's fix) | What a 32/32 pass entitles the author to claim externally: 27 checks are library self-tests, 5 are structural, 0 validate gate-mapping honesty | Self-limited the conclusion wording to "passed the structural conformance suite (32/32); gate-mapping honesty self-attested by the accompanying report" | **fixed in `59fbe7a`** (`conformance.md` §5 wording recipe, adopted from the implementer's own phrasing) |
| RT-2-7 (F7) | `completeness.py` deficiency vocabulary (behavior, not doc) | With `source_exhausted=False` and `record_errors=None` (unknown), `assess()` reports basis `record_errors` — the same label as a confirmed error count; gate priority undocumented | Reported the observed behavior verbatim and flagged it | **open**: root cause is vocabulary asymmetry — `result_limit_unknown` exists (completeness.py L35/L158–159) but no unknown-basis for the other four gates, so "unknown" and "confirmed" collapse into one label. Characterization test landed in `63dbda1` (`packages/evidence-mcp/tests/test_f7_characterization.py`); filed as GitHub issue #15 with the draft at [`../gate-b/F7_ISSUE_DRAFT.md`](../gate-b/F7_ISSUE_DRAFT.md); semantic fix deferred (observable behavior, protocol freeze) |
| RT-2-8 (F8) | `conformance.md` suite mechanics | On failure paths (adapter raises / wrong return type) A03–A05 are skipped, so the denominator shrinks 32→29; docs only describe the 32/32 pass shape | Observed `FAIL 28/29` and reported it | **fixed in `59fbe7a`** (`conformance.md` §5 denominator note; the 28/29 failure shape was verified against the suite before writing) |
| RT-2-9 (F9) | handout `00_START_HERE_zh.md` vs frozen doc §4.6 | The start guide markets RAG zero-hit as the flagship scenario while the frozen doc says RAG / agent-tool output is not yet covered | Asked for an explicit controlled-source vs open-world-retrieval boundary | **fixed in `59fbe7a`** (`conformance.md` §7 boundary sentence) plus the gist-side `00_START_HERE_zh.md` replacement text, live after the post-`1da6165` gist regeneration. Run-1 snapshot of the pre-fix wording archived at [`../gate-b/handout/00_START_HERE_zh.md`](../gate-b/handout/00_START_HERE_zh.md) |
| RT-3-1 | `contract.md` §Terminal status; `SPEC.md` §3 status fields | Terminal `is_truncated`: the contributor's first-draft wire spec wrote `true`, while the library returns `false` for `failed` / `denied` | Seven independent implementations followed the draft and diverged from the reference library; after correcting the spec all 8 aligned | **open — no repo erratum needed**: `false` is intentional and already documented (`contract.md` §Terminal status; `SPEC.md` §3 "Status fields"; CHANGELOG 0.1.2 "Terminal status (documentation only)"). Logged because the same slip shows in the claim that `deficiencies` is the *only* wire change of 0.1.2 — the 0.1.1 terminal `is_truncated` true→false is wire-visible too (already acknowledged in the contributor's §3.1) |
| RT-3-2 | `contract.md` gate facts (residual of RT-2-2) | Source failure with a gapless in-window frame set (`# CAPTURE_ERROR`, vector `a-06`): is `scope_coverage_proven` `false` (positively determined not covered) or `null` (cannot determine)? | Split across implementations; assessment unaffected because `source_exhausted != true` hits first | **open** — wire-level bundle semantics on a non-terminal path; not changed during the protocol freeze |
| RT-3-3 | `contract.md` §Terminal status | On a terminal path the four remaining gate facts have no defined `false` vs `null` value; three fill styles appeared across 8 languages (file missing / `denied`, vector `a-07`) | Mixed `true` / `false` / `null`; suggested "null everywhere except `source_exhausted=false`" or a fixed template | **open** — `contract.md` deliberately says those gates "were never assessed" instead of fixing a template; a fixed template is a wire-level semantic change, deferred past the freeze |
| RT-3-4 | `docs/evidence-mcp.schema.json` (`deficiencies`); contributor `SPEC.md` §2.5 | Is `IntegrityAssessment.deficiencies` required or optional? The contributor's Wire v0.2 spec declares it a **required** output field; the repo schema declares it optional "for backward compatibility with 0.1.0 producers" and `completeness.py` documents it as additive | Required in the spec | **open** — repo position stays **optional** (CHANGELOG 0.1.2: additive, legacy 5-key payloads remain valid). Promoting it to required would be a breaking change for 0.1.0 producers; not done during the freeze |
| RT-3-5 | `contract.md` §Terminal status; `completeness.py` terminal branch | Which `terminal_status` values are allowed? The library accepts `FAILED` / `DENIED` **and** `PARTIAL` (dedicated branch, `is_truncated=true`), and `src/chat_audit_mcp/server.py` passes `PARTIAL` on a production failure path; `contract.md` documents only `FAILED \| DENIED`; the contributor's spec rejects everything else | `failed` / `denied` only | **open** — the doc is narrower than the library and narrower than a path production uses, so a spec-conformant reimplementation would reject it. A **non-normative note** recording the observed `PARTIAL` behavior landed in `6577b1d` (`contract.md` §Terminal status); library behavior is unchanged and making `PARTIAL` normative stays deferred past the freeze |

## How this log is maintained

- Entries are appended per blind run; existing entries are never rewritten
  (corrections get a new row referencing the old ID).
- A disposition becomes real only when the corresponding doc edit lands in
  `packages/evidence-mcp/docs/`; the entry then moves to **fixed** with the
  commit hash.
- Gate B (external human implementer) reports feed the same table with
  their own run ids.
